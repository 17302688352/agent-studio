from dataclasses import dataclass

from openai.types.chat.chat_completion_chunk import (
    ChoiceDeltaToolCall,
)

from agent_studio.exceptions import (
    ModelInvalidResponseError,
)


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class ToolCallBuffer:
    id: str = ""
    name: str = ""
    arguments: str = ""


class ToolCallAssembler:
    def __init__(self) -> None:
        self._buffers: dict[int, ToolCallBuffer] = {}

    # 同一次模型决策中，按 index 分开拼接各个调用的名称和参数。
    def add(
        self,
        delta: ChoiceDeltaToolCall,
    ) -> None:
        buffer = self._buffers.setdefault(
            delta.index,
            ToolCallBuffer(),
        )

        # 后续分片可能省略 ID。同一位置出现两个不同 ID 时不能混用参数。
        if delta.id:
            if buffer.id and buffer.id != delta.id:
                raise ModelInvalidResponseError("同一工具调用的 ID 不一致")
            buffer.id = delta.id

        if delta.function is None:
            return

        if delta.function.name is not None:
            buffer.name += delta.function.name

        if delta.function.arguments is not None:
            buffer.arguments += delta.function.arguments

    # 用于核对结束原因与实际收到的分片是否一致。
    def has_calls(self) -> bool:
        return bool(self._buffers)

    # 按调用顺序还原请求，校验回填所需的身份信息，参数校验留给注册表。
    def build(self) -> list[ToolCall]:
        calls: list[ToolCall] = []
        seen_ids: set[str] = set()

        for index in sorted(self._buffers):
            buffer = self._buffers[index]
            if not buffer.id.strip() or not buffer.name.strip() or buffer.id in seen_ids:
                raise ModelInvalidResponseError(
                    "模型返回了无效的工具调用"
                )

            seen_ids.add(buffer.id)
            calls.append(
                ToolCall(
                    id=buffer.id,
                    name=buffer.name,
                    arguments=buffer.arguments,
                )
            )

        return calls
