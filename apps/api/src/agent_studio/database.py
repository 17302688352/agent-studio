import os

from sqlalchemy import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

def build_engine() -> AsyncEngine:
    # 1. 获取数据库密码
    password = os.environ["POSTGRES_PASSWORD"]
    # 2. 构建 URL
    url = URL.create(
        drivername="postgresql+asyncpg",
        username="studio_admin",
        password=password,
        host="127.0.0.1",
        port=55433,
        database="agent_studio",
    )
    # 3. 创建并返回 AsyncEngine
    return create_async_engine(url, echo=True)


def build_session_factory(
    engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    # 创建并返回会话工厂
    return async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
    )