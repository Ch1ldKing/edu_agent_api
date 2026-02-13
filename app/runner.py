import os

import uvicorn
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.store.postgres import AsyncPostgresStore
from psycopg_pool import AsyncConnectionPool

from app.agent import build_outline_agent
from app.core.config import get_config, init_config
from app.middleware.jwt import SupabaseJWTMiddleware
from app.models import UserContext
from app.routers.auth import router as auth_router
from app.routers.outline import router as outline_router
from app.settings import set_default_env

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_config()
    set_default_env()
    config = get_config()
    # Use 'with' instead of 'async with'
    async with AsyncConnectionPool(conninfo=config.database_uri) as pool:
        checkpointer = AsyncPostgresSaver(pool)
        store = AsyncPostgresStore(pool)
        # The store setup is an async method
        # store.setup() 
        
        # Create and cache the agent
        app.state.agent = build_outline_agent(store=store, checkpointer=checkpointer)
        app.state.edit_agent = build_outline_agent(
            store=store,
            checkpointer=checkpointer,
            system_prompt=(
                "你是一名教案设计专家，请根据用户的修改需求对已有教学大纲（outline）进行调整。"
                "使用 edit_outline_metadata 对大纲的标题和元数据进行编辑。"
                "使用 edit_outline_content 直接输出文档最终 blocks 列表。"
                "在 edit_outline_content 前必须使用 read_outline 读取当前内容，确保不会覆盖未读取的内容。"
                "仅允许一次 existing_blocks 占位符。"
                "使用 read_outline 获取 outline 的当前内容。"
            ),
            context_schema=UserContext,
        )
        yield

app = FastAPI(title="Edu Agent API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(SupabaseJWTMiddleware)
app.include_router(auth_router)
app.include_router(outline_router)


def main() -> None:
    init_config()
    set_default_env()
    config = get_config()
    host = config.host
    port = config.port
    uvicorn.run("app.runner:app", host=host, port=port, reload=False)
