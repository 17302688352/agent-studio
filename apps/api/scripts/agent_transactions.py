import asyncio

from sqlalchemy.exc import IntegrityError

from agent_studio.agents.models import Agent
from agent_studio.database import (
    build_engine,
    build_session_factory,
)


async def main() -> None:
    engine = build_engine("agent_studio_migrations")
    session_factory = build_session_factory(engine)

    try:
        # 实验一：验证提交与事务隔离
        print("\n========== 实验一：事务提交 ==========\n")
        async with session_factory() as session:
            agent_a = Agent(
                name="前端技术助手",
                description="负责 Vue、TypeScript 和前端工程化问题",
            )

            # 1. 将 agent_a 添加到 Session
            session.add(agent_a)

            # 2. 打印 flush 前的 agent_a.id
            print("flush 前 ID:", agent_a.id)

            # 3. 执行 flush
            await session.flush()

            # 4. 保存 agent_a.id 到变量 agent_a_id
            agent_a_id = agent_a.id

            # 5. 打印 id、revision 和 created_at
            print("flush 后 ID:", agent_a.id)
            print("revision:", agent_a.revision)
            print("created_at:", agent_a.created_at)

            # 提交前，用另一个独立 Session 查询
            async with session_factory() as reader:
                result = await reader.get(Agent, agent_a_id)
                print("提交前其他会话查询:", result)

            # 提交第一个 Session
            await session.commit()

        # 退出第一个 Session 后，重新创建独立会话按相同 ID 查询
        async with session_factory() as reader:
            committed = await reader.get(Agent, agent_a_id)
            print(
                "提交后其他会话查询:",
                committed.name if committed is not None else None,
            )

        # 实验二：验证事务回滚与原子性
        print("\n========== 实验二：事务回滚 ==========\n")
        async with session_factory() as session:
            agent_b = Agent(
                name="Python 技术助手",
                description="负责 FastAPI、SQLAlchemy 与异步后端问题",
            )
            session.add(agent_b)
            await session.flush()
            agent_b_id = agent_b.id
            print("Agent B 已 flush，尚未提交，ID:", agent_b_id)

            # 只在写入 C 时预期主键冲突。B 本身的写入错误应直接暴露。
            session.add(Agent(id=agent_a_id, name="重复主键的助手"))
            try:
                await session.flush()
            except IntegrityError as exc:
                await session.rollback()
                if exc.orig.sqlstate != "23505":
                    raise
                print("发生异常:", type(exc).__name__)
                print("数据库错误码:", exc.orig.sqlstate)
                print("事务已回滚")
            else:
                raise RuntimeError("未触发预期的主键冲突，请检查实验数据")

        # 实验三：验证最终数据库状态
        print("\n========== 实验三：最终结果 ==========\n")
        async with session_factory() as session:
            final_a = await session.get(Agent, agent_a_id)
            final_b = await session.get(Agent, agent_b_id)

            print("Agent A:", "存在" if final_a is not None else "不存在")
            print("Agent B:", "存在" if final_b is not None else "不存在")

    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
