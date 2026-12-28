from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parents[2]


type ToolName = Literal[
    "get_npm_latest",
    "get_github_release",
]


class ArkSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ARK_",
        env_file=API_DIR / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        hide_input_in_errors=True,
    )

    api_key: SecretStr
    model_id: str
    timeout_seconds: float = Field(default=30.0, gt=0)
    embedding_model_id: str | None = None


# D07 只给显式指定的调试 Agent 开放工具，不影响其他会话。
class RuntimeSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="STUDIO_",
        env_file=API_DIR / ".env.runtime",
        env_file_encoding="utf-8",
    )

    tool_agent_id: str | None = None

    # 未配置时兼容原有两个工具，显式传入 [] 则关闭全部工具。
    allowed_tools: frozenset[ToolName] = frozenset({
        "get_npm_latest",
        "get_github_release",
    })

    # 仅针对平台内置 stdio 服务。按 Agent 显式授予原名，空配置不开子进程。
    mcp_grants: dict[UUID, frozenset[str]] = Field(default_factory=dict)
    # 旧技能的业务名到本服务工具名的映射。映射本身不授予执行权。
    mcp_skill_aliases: dict[ToolName, str] = Field(default_factory=dict)


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DB_",
        env_file=API_DIR / ".env.db",
        env_file_encoding="utf-8",
        hide_input_in_errors=True,
    )

    host: str = "127.0.0.1"
    port: int = 55433
    username: str = "studio_app"
    password: SecretStr
    database: str = "agent_studio"
