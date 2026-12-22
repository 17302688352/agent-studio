import os

from sqlalchemy import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from sqlalchemy.orm import DeclarativeBase

from collections.abc import AsyncIterator
from fastapi import Request

from agent_studio.config import DatabaseSettings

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


def build_app_engine() -> AsyncEngine:
    # 1. 实例化 DatabaseSettings
    settings = DatabaseSettings()

    # 2. 使用 URL.create 构建连接地址
    url = URL.create(
        drivername="postgresql+asyncpg",
        username=settings.username,
        password=settings.password.get_secret_value(),
        host=settings.host,
        port=settings.port,
        database=settings.database,
    )

    # 3. 创建并返回 AsyncEngine
    return create_async_engine(url, echo=False)


async def get_session(
    request: Request,
) -> AsyncIterator[AsyncSession]:
    session_factory = request.app.state.session_factory

    async with session_factory() as session:
        yield session