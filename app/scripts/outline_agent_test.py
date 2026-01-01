import asyncio
import os

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.store.postgres import AsyncPostgresStore, PostgresStore
from psycopg_pool import AsyncConnectionPool

from app.agent import build_outline_agent
from app.models import UserContext
from app.settings import set_default_env


async def _run() -> None:
    db_uri = os.getenv("DATABASE_URI")
    if not db_uri:
        raise ValueError("DATABASE_URI is not set")
    async with AsyncConnectionPool(conninfo=db_uri) as pool:
        checkpointer = AsyncPostgresSaver(pool)
        store = AsyncPostgresStore(pool)

        system_prompt = (
            "你是一名教案设计专家，请根据用户需求生成教学大纲（outline），内容详略得当。"
            "使用 edit_outline_metadata 对大纲的标题和元数据进行编辑。"
            "使用 edit_outline_content 直接输出文档最终 blocks 列表。"
            "仅允许一次 existing_blocks 占位符。"
            "使用 read_outline 获取 outline 的当前内容。"
            """
            Save the materials of teaching to /memories/teaching/, separately saved according to the knowledge point:
            For example, when the knowledge point is "Trigonometric function", save:
            - /memories/teaching/trigonometric_function/handout.txt - Teaching handout
            - /memories/teaching/trigonometric_function/homework.txt - Related homework exercises
            When teaching other knowledge points, you can refer to these files and use the learned knowledge points and homework to make students think in connection

            Here are other materials not related to a specific knowledge point, such as:
            - /memories/teaching/outline_style.txt - User preferred outline style
            """
        )

        agent = build_outline_agent(
            checkpointer=checkpointer,
            store=store,
            system_prompt=system_prompt,
            context_schema=UserContext,
        )

        config = {
            "configurable": {
                "thread_id": "test_thread_123456",
                "assistant_id": "user_ca7d3fd4-ebe0",
            }
        }
        print("--- 第一次对话 ---")
        input_1 = {
            "messages": [
                {
                    "role": "user",
                    "content": "我需要为初中生讲解三角函数，并为我编辑我的 outline",
                }
            ]
        }
        async for chunk in agent.astream(
            input_1,
            config=config,
            context=UserContext(
                user_id="ca7d3fd4-ebe0-47ae-8a4f-6d453b88b931",
                outline_id="74a4de32-7d86-4fed-811c-aefd62fee7f0",
            ),
            stream_mode="messages",
        ):
            print(chunk[0].content, end="", flush=True)


def main() -> None:
    set_default_env()
    db_uri = os.getenv("DATABASE_URI")
    if not db_uri:
        raise ValueError("DATABASE_URI is not set")
    with (
        PostgresStore.from_conn_string(db_uri) as store,
        PostgresSaver.from_conn_string(db_uri) as checkpointer,
    ):
        store.setup()
        checkpointer.setup()
    asyncio.run(_run())


if __name__ == "__main__":
    main()
