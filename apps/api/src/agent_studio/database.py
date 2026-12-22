import os

from sqlalchemy import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    pass

def build_database_url(database: str = "agent_studio") -> URL:
    # 1. 获取数据库密码
    password = os.environ["POSTGRES_PASSWORD"]
    # 2. 构建并返回 URL
    return URL.create(
        drivername="postgresql+asyncpg",
        username="studio_admin",
        password=password,
        host="127.0.0.1",
        port=55433,
        database=database,
    )


def build_engine(database: str = "agent_studio") -> AsyncEngine:
    # 调用 build_database_url() 并创建 Engine
    url = build_database_url(database)
    return create_async_engine(url, echo=True)


def build_session_factory(
    engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    # 创建并返回会话工厂
    return async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
    )