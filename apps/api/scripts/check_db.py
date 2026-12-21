import asyncio

from sqlalchemy import text

from agent_studio.database import (
    build_engine,
    build_session_factory,
)


async def main() -> None:
    # 1. 创建 Engine
    engine = build_engine()

    # 2. 创建 Session 工厂
    session_factory = build_session_factory(engine)

    try:
        # 3. 创建异步 Session
        async with session_factory() as session:
            # 4. 构造 SQL
            sql = text("SELECT current_database(), current_user, version()")

            # 5. 执行 SQL
            result = await session.execute(sql)

            # 6. 提取查询结果
            database, user, version = result.one()

            # 7. 打印结果
            print(f"当前数据库: {database}")
            print(f"当前用户: {user}")
            print(f"数据库版本: {version}")
    finally:
        # 8. 释放连接池
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
