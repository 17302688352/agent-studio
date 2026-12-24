import asyncio

from pydantic import BaseModel, ConfigDict, Field


class ExecutionLimits(BaseModel):
    """一次 Agent 执行所使用的限制配置。"""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        allow_inf_nan=False,
    )

    max_iterations: int = Field(default=5, ge=1)
    context_rounds: int = Field(default=6, ge=1)
    agent_timeout_seconds: float = Field(default=60.0, gt=0)
    tool_timeout_seconds: float = Field(default=10.0, gt=0)
    tool_concurrency: int = Field(default=2, ge=1)
    tool_retries: int = Field(default=1, ge=0)


class IterationLimitError(Exception):
    """Agent 已耗尽允许的模型决策次数。"""

    code = "MAX_ITERATIONS_EXCEEDED"


class AgentTimeoutError(Exception):
    """Agent 已耗尽总执行时间。"""

    code = "AGENT_TIMEOUT"


class TurnStoppedError(Exception):
    """Turn 已经结束，停止后续执行。"""


class RunBudget:
    """当前根 Turn 共享的执行预算。"""

    # 从接收任务时的单调时钟读数起算，让排队时间也占用总预算。
    def __init__(
        self,
        limits: ExecutionLimits,
        *,
        started_at: float,
    ) -> None:
        self.limits = limits
        self.started_at = started_at
        self.deadline = started_at + limits.agent_timeout_seconds
        self.used_iterations = 0
        # 一个根 Turn 共享一组许可，重试和子执行不能另开配额。
        self.tool_slots = asyncio.Semaphore(limits.tool_concurrency)

    # 只读同一个截止点，重复查询不会给任务续时。
    def remaining_seconds(self) -> float:
        """获取当前剩余执行时间。"""
        now = asyncio.get_running_loop().time()
        return max(self.deadline - now, 0.0)

    # 这里只看次数，申请时还要检查时间是否耗尽。
    @property
    def has_decisions(self) -> bool:
        """判断是否还有模型决策次数。"""
        return self.used_iterations < self.limits.max_iterations

    # 在同一事件循环内同步检查并扣减，避免协程在两步之间切换。
    def take_decision(self) -> int:
        """申请一次模型决策机会，返回决策编号。"""
        if self.remaining_seconds() <= 0:
            raise AgentTimeoutError()
        if not self.has_decisions:
            raise IterationLimitError()

        self.used_iterations += 1
        return self.used_iterations

    # 每次尝试单独计时，不能晚于根 Turn 的截止点。
    def tool_deadline(self) -> float:
        """计算本次工具尝试的截止时间。"""
        now = asyncio.get_running_loop().time()
        if now >= self.deadline:
            raise AgentTimeoutError()

        tool_deadline = now + self.limits.tool_timeout_seconds
        return min(self.deadline, tool_deadline)
