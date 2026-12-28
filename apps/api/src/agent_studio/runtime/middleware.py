from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from hashlib import sha256

from agent_studio.tools.registry import MCPOrigin

type Next[R] = Callable[[], Awaitable[R]]

type Middleware[C, R] = Callable[
    [C, Next[R]],
    Awaitable[R],
]


# 每次工具调用独享一份元数据，参数和执行资源留在末端函数的闭包中。
@dataclass(frozen=True)
class ToolContext:
    call_id: str
    tool_name: str
    iteration: int
    origin: MCPOrigin | None = None

    # 调试只展示模型调用 ID 的短摘要，原始值仅用于给模型回填工具结果。
    @property
    def call_ref(self) -> str:
        return sha256(self.call_id.encode("utf-8")).hexdigest()[:12]


type ToolResult = dict[str, object]
type ToolMiddleware = Middleware[ToolContext, ToolResult]


# 每层中间件可以直接返回结果，或调用一次 next_call 进入下一层。
async def run_chain[C, R](
    context: C,
    middlewares: Sequence[Middleware[C, R]],
    handler: Next[R],
) -> R:
    # 每次递归只负责一层，返回值和异常沿调用栈逆序传回。
    async def dispatch(index: int) -> R:
        if index == len(middlewares):
            return await handler()

        middleware = middlewares[index]
        called = False

        # 在首次 await 前标记放行，同层即使并发调用也只能进入下游一次。
        async def next_call() -> R:
            nonlocal called

            if called:
                raise RuntimeError("同一层 Middleware 不能重复调用 next_call")
            called = True
            return await dispatch(index + 1)

        return await middleware(context, next_call)

    return await dispatch(0)
