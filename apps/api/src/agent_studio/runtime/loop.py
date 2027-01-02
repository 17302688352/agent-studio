import asyncio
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
from agent_studio.mcp.client import current_tool_rpc
from agent_studio.mcp.runtime import DEPENDENCY_SERVER_ID
from agent_studio.runtime.harness import (
    AgentTimeoutError,
    IterationLimitError,
    RunBudget,
    TurnStoppedError,
)
from agent_studio.runtime.middleware import (
    ToolContext,
    ToolMiddleware,
    ToolResult,
    run_chain,
)
from agent_studio.runtime.schemas import RunStep
from agent_studio.skills.runtime import SkillActivation, SkillActivationReason
from agent_studio.tools import public_tool_name
from agent_studio.tools.calls import ToolCall
from agent_studio.tools.registry import ToolExecutionError, ToolRegistry, tool_error

type StepSink = Callable[[RunStep], Awaitable[None]]


# 只摘取允许展示的字段，不把技能正文、资源路径或原始响应存入调试事件。
def tool_outcome(
    step: RunStep,
    result: ToolResult,
    duration_ms: int,
    *,
    activation_reason: SkillActivationReason | None = None,
) -> RunStep:
    data = result.get("data")
    if result.get("ok") and isinstance(data, dict):
        # MCP 结果可来自第三方，仅展示受控摘要，禁止把原始响应或任意链接写入历史。
        if step.mcp_server_id is not None:
            fields = {}
            summary = "MCP 工具执行成功"
            if step.mcp_tool == "get_merge_request" and isinstance(data.get("patches"), list):
                head = data.get("diffHeadSha")
                pages = data.get("pages")
                if isinstance(head, str) and len(head) >= 8 and all(c in "0123456789abcdef" for c in head) and type(pages) is int:
                    status = "完整" if data.get("complete") is True else "部分"
                    summary = f"{head[:8]} · {pages} 页 · 已读 {len(data['patches'])} 个文件 · {status}"
            if (step.mcp_transport == "stdio" or step.mcp_server_id == DEPENDENCY_SERVER_ID) and step.mcp_tool in (
                "get_npm_latest", "get_github_release",
            ):
                for key in ("package", "version"):
                    value = data.get(key)
                    if isinstance(value, str) and len(value) <= 64:
                        fields[key] = value
                source = data.get("source")
                if isinstance(source, str) and source.startswith((
                    "https://registry.npmjs.org/", "https://github.com/",
                    "https://raw.githubusercontent.com/",
                )):
                    fields["source"] = source
            return step.model_copy(update=dict(
                state="success", duration_ms=duration_ms, summary=summary, **fields,
            ))
        if step.name == "read_skill":
            name = data.get("name")
            if data.get("already_loaded") is True:
                summary = "技能已激活，无需重复读取"
            else:
                summary = "已激活技能"
                if activation_reason == "preload":
                    summary = "已预加载技能"
                elif activation_reason == "explicit":
                    summary = "用户指定技能"
                if isinstance(name, str) and name:
                    summary = f"{summary} {name}"
        elif step.name == "select_review_sources":
            names = data["sources"].values()
            summary = "候选 · " + "、".join(names) if names else "本次跳过知识库检索"
        elif step.name == "read_skill_resource":
            summary = (
                "引用资源已加载"
                if data.get("already_loaded") is True
                else "已读取技能引用资源"
            )
        else:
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


# 每个子任务独立进入中间件链，策略短路的结果也要回到执行时间线。
async def execute_single_tool(
    *,
    call: ToolCall,
    index: int,
    iteration: int,
    registry: ToolRegistry,
    budget: RunBudget,
    on_step: StepSink | None = None,
    tool_middlewares: Sequence[ToolMiddleware] = (),
    activation_reason: SkillActivationReason | None = None,
) -> ToolResult:

    origin = registry.origin(call.name)
    context = ToolContext(
        call_id=call.id,
        tool_name=call.name,
        iteration=iteration,
        origin=origin,
    )

    step = RunStep(
        key=f"tool-{iteration}-{index}", kind="tool", iteration=iteration,
        name=call.name if origin else public_tool_name(call.name), state="running",
        mcp_server_id=origin.server_id if origin else None,
        mcp_server_name=origin.server_name if origin else None,
        mcp_definition_id=origin.definition_id if origin else None,
        mcp_transport=origin.transport if origin else None,
        mcp_tool=origin.remote_name if origin else None,
        model_call_ref=context.call_ref if iteration > 0 and (origin or call.name in registry.names) else None,
    )

    if on_step:
        await on_step(step)

    # 展示整次逻辑调用的耗时，包括中间件、等待许可和重试退避。
    started = perf_counter()

    # 中间件放行后才申请工具许可，内部重试不会重复进入中间件链。
    async def execute() -> ToolResult:
        return await execute_tool_with_retry(
            registry,
            name=call.name,
            arguments=call.arguments,
            budget=budget,
        )

    # 先清空上次调用的序号。权限拒绝和本地参数错误都不应产生 RPC 标识。
    token = current_tool_rpc.set(None)
    try:
        result = await run_chain(
            context=context,
            middlewares=tool_middlewares,
            handler=execute,
        )
        if origin is not None:
            step = step.model_copy(update={"mcp_request_id": current_tool_rpc.get()})
    finally:
        current_tool_rpc.reset(token)

    if on_step:
        outcome = tool_outcome(
            step,
            result,
            round((perf_counter() - started) * 1000),
            activation_reason=activation_reason,
        )
        await on_step(outcome)

    return result


# 第 0 轮复用工具权限、审计和超时，只有后续请求模型才扣减决策次数。
async def activate_initial_skills(
    plans: Sequence[SkillActivation],
    *,
    registry: ToolRegistry,
    budget: RunBudget,
    tool_middlewares: Sequence[ToolMiddleware],
    on_step: StepSink | None = None,
) -> list[str]:
    instructions: list[str] = []

    for index, plan in enumerate(plans):
        entry = plan.entry
        call = ToolCall(
            id=f"initial-skill-{index}",
            name="read_skill",
            arguments=json.dumps(
                {"name": entry.name},
                ensure_ascii=False,
            ),
        )
        result = await execute_single_tool(
            call=call,
            index=index,
            iteration=0,
            registry=registry,
            budget=budget,
            on_step=on_step,
            tool_middlewares=tool_middlewares,
            activation_reason=plan.reason,
        )
        if result.get("ok") is not True:
            raise ToolExecutionError(
                "SKILL_ACTIVATION_FAILED", f"无法激活技能 {entry.name}"
            )

        data = result.get("data")
        if not isinstance(data, dict):
            raise ToolExecutionError(
                "SKILL_ACTIVATION_FAILED", f"技能 {entry.name} 的加载结果无效"
            )
        if data.get("already_loaded") is True:
            continue

        body = data.get("instructions")
        if not isinstance(body, str) or not body.strip():
            raise ToolExecutionError(
                "SKILL_ACTIVATION_FAILED", f"技能 {entry.name} 的正文无效"
            )

        instructions.append(f"## 技能：{entry.name}（版本 {entry.version}）\n\n{body}")

    return instructions


# 原地扩展当前 Turn 的消息列表，让下一次模型决策能按调用 ID 找到结果。
async def append_tool_results(
    messages: list[dict[str, object]],
    *,
    decision: ToolCallsReady,
    registry: ToolRegistry,
    budget: RunBudget,
    content: str | None = None,
    iteration: int = 1,
    on_step: StepSink | None = None,
    tool_middlewares: Sequence[ToolMiddleware] = (),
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

    # 同一批工具并发执行，TaskGroup 完成后再按原调用顺序回填。
    tasks: list[asyncio.Task[ToolResult]] = []
    try:
        async with asyncio.TaskGroup() as group:
            for index, call in enumerate(decision.calls):
                task = group.create_task(
                    execute_single_tool(
                        call=call,
                        index=index,
                        iteration=iteration,
                        registry=registry,
                        budget=budget,
                        on_step=on_step,
                        tool_middlewares=tool_middlewares,
                    )
                )
                tasks.append(task)
    # 任务组已取消并等待其余任务，向执行器还原整轮的停止原因。
    except* AgentTimeoutError as exc:
        raise AgentTimeoutError() from exc
    except* TurnStoppedError as exc:
        raise TurnStoppedError() from exc

    # 任务引用按创建顺序保存，即使逆序完成也能匹配原始调用 ID。
    for call, task in zip(decision.calls, tasks, strict=True):
        result = task.result()
        # 对端可能已经产生副作用。停止这一轮，避免模型收到错误后自行再次调用。
        error = result.get("error")
        if isinstance(error, dict) and error.get("code") == "TOOL_OUTCOME_UNKNOWN":
            raise ToolExecutionError("TOOL_OUTCOME_UNKNOWN", "请核实远端执行状态后再操作")
        messages.append(
            {
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(result, ensure_ascii=False),
            }
        )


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
    budget: RunBudget,
    on_step: StepSink | None = None,
    tool_middlewares: Sequence[ToolMiddleware] = (),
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

    # 每次请求前从同一份根预算扣减一次，工具调用不单独计次。
    while True:
        iteration = budget.take_decision()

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
                state = "limit" if not budget.has_decisions else "tools"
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

        # 最后一次可以直接回答，但不执行已无机会交回模型的工具。
        if not budget.has_decisions:
            raise IterationLimitError()

        await append_tool_results(
            messages,
            decision=decision,
            registry=registry,
            budget=budget,
            content="".join(delta.content for delta in deltas) or None,
            iteration=iteration,
            on_step=on_step,
            tool_middlewares=tool_middlewares,
        )


# 仅把本次尝试自己的超时转为工具结果，整轮到期和主动取消继续向外传播。
async def execute_tool_attempt(
    registry: ToolRegistry,
    *,
    name: str,
    arguments: str,
    budget: RunBudget,
) -> ToolResult:

    deadline = budget.tool_deadline()

    # 截止点重合时只保留执行器的定时器，避免错误归类。
    if deadline >= budget.deadline:
        return await registry.execute(name, arguments)

    timeout = asyncio.timeout_at(deadline)

    try:
        async with timeout:
            return await registry.execute(name, arguments)

    except TimeoutError:
        if not timeout.expired():
            raise

        origin = registry.origin(name)
        if origin and origin.transport == "http" and current_tool_rpc.get() is not None:
            return tool_error("TOOL_OUTCOME_UNKNOWN", "MCP 请求超时，执行结果未知，请先核实对端状态")
        return tool_error("TOOL_TIMEOUT", "工具执行超时")


# 每次尝试重新申请许可和计算工具截止时间，退避期间让其他调用先执行。
async def execute_tool_with_retry(
    registry: ToolRegistry,
    *,
    name: str,
    arguments: str,
    budget: RunBudget,
) -> ToolResult:

    retries = budget.limits.tool_retries
    attempt = 0
    delay = 0.25
    while True:
        async with budget.tool_slots:
            result = await execute_tool_attempt(
                registry,
                name=name,
                arguments=arguments,
                budget=budget,
            )

        remaining = budget.remaining_seconds()
        if remaining <= 0:
            raise AgentTimeoutError()
        if attempt >= retries or not registry.can_retry(name, result):
            return result

        # 还有时间回填错误，但已等不到下一次尝试。
        if remaining <= delay:
            return result

        await asyncio.sleep(delay)
        attempt += 1
        delay = min(delay * 2, 2.0)
