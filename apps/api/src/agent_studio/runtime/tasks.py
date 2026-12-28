import asyncio
import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
)

from agent_studio.mcp.runtime import MCPRuntime
from agent_studio.runtime.executor import execute_turn
from agent_studio.runtime.service import finish_turn

logger = logging.getLogger(__name__)


class TurnTaskManager:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        mcp: MCPRuntime | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._mcp = mcp
        self._tasks: dict[UUID, asyncio.Task[None]] = {}

    # 去重后在调度前记下起点，执行器读到草稿时再据此计算截止时间。
    def submit(
        self,
        *,
        agent_id: UUID,
        turn_id: UUID,
    ) -> None:
        if turn_id in self._tasks:
            return

        started_at = asyncio.get_running_loop().time()

        task = asyncio.create_task(
            execute_turn(
                self._session_factory,
                agent_id=agent_id,
                turn_id=turn_id,
                started_at=started_at,
                mcp=self._mcp,
            ),
            name=f"turn-{turn_id}",
        )
        self._tasks[turn_id] = task
        task.add_done_callback(
            lambda finished: self._on_done(turn_id, finished)
        )

    def _on_done(self, turn_id: UUID, task: asyncio.Task[None]) -> None:
        # 1. 确认字典中的任务仍是当前任务，再移除
        if self._tasks.get(turn_id) is task:
            self._tasks.pop(turn_id, None)

        # 2. 已取消任务不读取 exception()
        if task.cancelled():
            return

        # 3. 获取任务异常
        exception = task.exception()
        # 4. 记录未处理异常
        if exception is not None:
            logger.error(
                "Background turn task failed",
                exc_info=(type(exception), exception, exception.__traceback__),
                extra={"turn_id": str(turn_id)},
            )

    def cancel(self, turn_id: UUID) -> bool:
        # 查找任务
        task = self._tasks.get(turn_id)
        # 不存在或已完成时无法取消
        if task is None or task.done():
            return False

        # 发出取消请求，由 _on_done() 清理任务记录
        return task.cancel()

    async def shutdown(self) -> None:
        # 完成回调会移除任务，先保留本进程正在管理的轮次 ID。
        tasks = self._tasks.copy()
        if not tasks:
            return
        for task in tasks.values():
            task.cancel()
        await asyncio.gather(*tasks.values(), return_exceptions=True)

        # 尚未开始的协程也可能被取消，执行器内部无法覆盖这种情况。
        for turn_id, task in tasks.items():
            if not task.cancelled():
                continue
            try:
                async with self._session_factory() as session:
                    await finish_turn(
                        session,
                        turn_id,
                        status="interrupted",
                        error_code="SERVER_SHUTDOWN",
                    )
            except Exception:
                logger.exception("关闭服务时未能记录 Turn 中断，turn_id=%s", turn_id)
