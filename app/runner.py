import os

from fastapi import FastAPI, Request
import uvicorn
from contextlib import asynccontextmanager
from app.settings import set_default_env
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.store.postgres import AsyncPostgresStore
from app.agent import build_outline_agent
from app.models import UserContext
from fastapi.responses import StreamingResponse
from app.mappers.outline_mapper import create_outline_async
from pydantic import BaseModel
from psycopg import OperationalError
from psycopg_pool import AsyncConnectionPool

class CreateOutlineRequest(BaseModel):
    user_message: str
    thread_id: str
    user_id: str

class EditOutlineRequest(BaseModel):
    user_message: str
    thread_id: str
    user_id: str
    outline_id: str

@asynccontextmanager
async def lifespan(app: FastAPI):
    set_default_env()
    # Use 'with' instead of 'async with'
    async with AsyncConnectionPool(conninfo=os.getenv("DATABASE_URI")) as pool:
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
                """
                Save the materials of teaching to /memories/teaching/, separately saved according to the knowledge point:
                For example, when the knowledge point is "Trigonometric function", save:
                - /memories/teaching/trigonometric_function/handout.txt - Teaching handout
                - /memories/teaching/trigonometric_function/homework.txt - Related homework exercises
                When teaching other knowledge points, you can refer to these files and use the learned knowledge points and homework to make students think in connection

                Here are other materials not related to a specific knowledge point, such as:
                - /memories/teaching/outline_style.txt - User preferred outline style
                """
            ),
            context_schema=UserContext,
        )
        yield

app = FastAPI(title="Edu Agent API", lifespan=lifespan)

import json
@app.post("/create_outline")
async def chat_create_outline(request: Request, payload: CreateOutlineRequest):
    agent = request.app.state.agent
    
    config = {
        "configurable": {
            "thread_id": payload.thread_id,
            "assistant_id": payload.user_id,  # Using user_id as assistant_id for LangChain
        }
    }
    
    input_data = {
        "messages": [
            {
                "role": "user",
                "content": payload.user_message,
            }
        ]
    }
    outline = await create_outline_async(payload.user_id)
    outline_id = outline.id
    async def event_generator():
        yield f"data: {json.dumps({'type': 'outline_id', 'outline_id': outline_id})}\n\n"
        for attempt in range(2):
            try:
                async for chunk, metadata in agent.astream(
                    input_data,
                    config=config,
                    context=UserContext(user_id=payload.user_id, outline_id=outline_id),
                    stream_mode="messages",
                ):
                    # 1. 获取内容（两者都有 .content）
                    content = chunk.content

                    # 2. 安全获取工具调用（Chunk 用 tool_call_chunks，完整 Message 用 tool_calls）
                    tool_chunks = getattr(chunk, "tool_call_chunks", [])
                    tool_calls = getattr(chunk, "tool_calls", [])

                    if content:
                        yield f"data: {json.dumps({'type': 'content', 'content': content})}\n\n"
                        
                    if tool_chunks or tool_calls:
                        payload_chunk = {
                            "type": "tool_call",
                            # 统一返回格式，优先使用 chunks
                            "content": tool_chunks if tool_chunks else tool_calls,
                        }
                        yield f"data: {json.dumps(payload_chunk)}\n\n"
                break
            except OperationalError as exc:
                if "SSL error: unexpected eof while reading" in str(exc) and attempt == 0:
                    continue
                raise
    return StreamingResponse(event_generator(), media_type="text/event-stream")

@app.post("/edit_outline_chat")
async def chat_edit_outline(request: Request, payload: EditOutlineRequest):
    agent = request.app.state.edit_agent

    config = {
        "configurable": {
            "thread_id": payload.thread_id,
            "assistant_id": payload.user_id,
        }
    }

    input_data = {
        "messages": [
            {
                "role": "user",
                "content": payload.user_message,
            }
        ]
    }
    async def event_generator():
        for attempt in range(2):
            try:
                async for chunk, metadata in agent.astream(
                    input_data,
                    config=config,
                    context=UserContext(user_id=payload.user_id, outline_id=payload.outline_id),
                    stream_mode="messages",
                ):
                    # 1. 获取内容（两者都有 .content）
                    content = chunk.content

                    # 2. 安全获取工具调用（Chunk 用 tool_call_chunks，完整 Message 用 tool_calls）
                    tool_chunks = getattr(chunk, "tool_call_chunks", [])
                    tool_calls = getattr(chunk, "tool_calls", [])

                    if content:
                        yield f"data: {json.dumps({'type': 'content', 'content': content})}\n\n"
                        
                    if tool_chunks or tool_calls:
                        payload_chunk = {
                            "type": "tool_call",
                            # 统一返回格式，优先使用 chunks
                            "content": tool_chunks if tool_chunks else tool_calls,
                        }
                        yield f"data: {json.dumps(payload_chunk)}\n\n"
                break
            except OperationalError as exc:
                if "SSL error: unexpected eof while reading" in str(exc) and attempt == 0:
                    continue
                raise
    return StreamingResponse(event_generator(), media_type="text/event-stream")

@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


def main() -> None:
    set_default_env()
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("app.runner:app", host=host, port=port, reload=True)
