import json
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from contextlib import aclosing
from time import perf_counter

from agent_studio.chat import (
    ReplyDelta,
    ReplyDone,
    ReplyEvent,
    TokenUsage,
    ToolCallsReady,
    build_messages,
    stream_decision,
)
from agent_studio.exceptions import ModelInvalidResponseError
from agent_studio.runtime.schemas import RunStep
from agent_studio.tools.registry import ToolRegistry

type StepSink = Callable[[RunStep], Awaitable[None]]


# 只摘取两个只读工具允许展示的字段，不把原始响应存入调试事件。
def tool_outcome(step: RunStep, result: dict[str, object], duration_ms: int) -> RunStep:
    data = result.get("data")
    if result.get("ok") and isinstance(data, dict):
        changes = data.get("changes")
        summary = "已查询最新版本"
        if isinstance(changes, list):
            summary = changes[0] if changes else "该版本未提取到变更条目"
        return step.model_copy(update=dict(
            state="success", duration_ms=duration_ms, package=data.get("package"),
            version=data.get("version"), source=data.get("source"), summary=summary,
        ))
    error = result.get("error")
    return step.model_copy(update=dict(
        state="error", duration_ms=duration_ms,
        summary=error.get("message") if isinstance(error, dict) else "工具执行失败",
        error_code=error.get("code") if isinstance(error, dict) else None,
    ))


# 原地扩展当前 Turn 的消息列表，让下一次模型决策能按调用 ID 找到结果。
async def append_tool_results(
    messages: list[dict[str, object]],
    *,
    decision: ToolCallsReady,
    registry: ToolRegistry,
    content: str | None = None,
    iteration: int = 1,
    on_step: StepSink | None = None,
) -> None:
    tool_calls = []

    for call in decision.calls:
        tool_calls.append(
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": call.arguments,
                },
            }
        )

    # 同一次决策的所有工具调用共用一条 assistant 消息。
    messages.append(
        {
            "role": "assistant",
            "content": content,
            "tool_calls": tool_calls,
        }
    )

    # 同名调用靠 ID 区分。成功和失败结果都只序列化一次。
    for index, call in enumerate(decision.calls):
        step = RunStep(
            key=f"tool-{iteration}-{index}", kind="tool", iteration=iteration,
            name=call.name, state="running",
        )
        if on_step:
            await on_step(step)
        started = perf_counter()
        result = await registry.execute(call.name, call.arguments)
        if on_step:
            await on_step(tool_outcome(step, result, round((perf_counter() - started) * 1000)))
        messages.append(
            {
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(result, ensure_ascii=False),
            }
        )


class IterationLimitError(Exception):
    """Agent 已耗尽允许的模型决策次数。"""

    code = "MAX_ITERATIONS_EXCEEDED"


# 每次决策只计一次用量。任意一轮缺失时，整轮总量保持未知。
def merge_usage(
    total: TokenUsage | None,
    current: TokenUsage | None,
) -> TokenUsage | None:
    if total is None or current is None:
        return None

    return TokenUsage(
        prompt_tokens=total.prompt_tokens + current.prompt_tokens,
        completion_tokens=total.completion_tokens + current.completion_tokens,
        total_tokens=total.total_tokens + current.total_tokens,
    )


# 每次请求模型占用一个决策名额，同批工具共享本次决策。
async def run_agent_loop(
    question: str,
    *,
    registry: ToolRegistry,
    model_id: str,
    system_prompt: str,
    max_tokens: int,
    history: Sequence[dict[str, str]] = (),
    max_iterations: int = 5,
    on_step: StepSink | None = None,
) -> AsyncGenerator[ReplyEvent, None]:

    # 1. 构建当前 Turn 的消息列表
    messages = build_messages(
        question,
        system_prompt=system_prompt,
        history=history,
    )

    # 2. 获取当前允许使用的工具定义
    tools = registry.definitions()

    # 3. 初始化累计 Token
    total_usage: TokenUsage | None = TokenUsage(
        prompt_tokens=0,
        completion_tokens=0,
        total_tokens=0,
    )

    # 4. 开始有界决策循环
    for iteration in range(1, max_iterations + 1):

        # 5. 每次决策使用独立的正文缓冲区
        deltas: list[ReplyDelta] = []
        decision: ReplyDone | ToolCallsReady | None = None

        step = RunStep(
            key=f"model-{iteration}", kind="model", iteration=iteration,
            name=model_id, state="running",
        )
        if on_step:
            await on_step(step)
        started = perf_counter()
        # 6. 发起一次模型决策
        events = stream_decision(
            messages,
            model_id=model_id,
            max_tokens=max_tokens,
            tools=tools,
        )

        # 7. 消费本次决策流
        async with aclosing(events):
            async for event in events:
                if isinstance(event, ReplyDelta):
                    deltas.append(event)
                    # 有步骤通道时实时交付，工具决策结束后由消费者清除前置正文。
                    if on_step:
                        yield event
                else:
                    decision = event

        # 8. 检查是否拿到了完整决策
        if decision is None:
            raise ModelInvalidResponseError("模型未返回完整决策")

        # 9. 累计本次 Token
        total_usage = merge_usage(total_usage, decision.usage)
        if on_step:
            state = "answer"
            if isinstance(decision, ToolCallsReady):
                state = "limit" if iteration >= max_iterations else "tools"
            await on_step(step.model_copy(update=dict(
                state=state, name=decision.model, usage=decision.usage,
                duration_ms=round((perf_counter() - started) * 1000),
            )))

        # 10. 模型已经给出最终回答
        if isinstance(decision, ReplyDone):
            if not on_step:
                for delta in deltas:
                    yield delta
            yield decision.model_copy(update={"usage": total_usage})
            return

        # 最后一次仍可直接回答，但不再执行无法交回模型的工具。
        if iteration >= max_iterations:
            raise IterationLimitError()

        # 12. 执行工具并回填消息
        await append_tool_results(
            messages,
            decision=decision,
            registry=registry,
            content="".join(delta.content for delta in deltas) or None,
            iteration=iteration,
            on_step=on_step,
        )

    raise IterationLimitError()
