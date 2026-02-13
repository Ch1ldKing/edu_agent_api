import json
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from psycopg import OperationalError

from app.core.auth import get_user_id_from_claims
from app.mappers.outline_mapper import (
    create_outline_async,
    get_outline_by_id,
    get_outline_snapshot_by_version,
    list_outline_by_user,
    list_outline_snapshots,
)
from app.models import UserContext, block_to_dict


router = APIRouter(tags=["outline"])


class CreateOutlineRequest(BaseModel):
    user_message: str
    thread_id: str


class EditOutlineRequest(BaseModel):
    user_message: str
    thread_id: str
    outline_id: str


class GetOutlineRequest(BaseModel):
    outline_id: str
    version: Optional[int] = None


class ListOutlineVersionsRequest(BaseModel):
    outline_id: str


def _require_user_id(request: Request) -> Optional[str]:
    claims = getattr(request.state, "user", None) or {}
    user_id = get_user_id_from_claims(claims)
    return user_id


def _escape_chunk_value(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return value


def _format_sse_event(payload, is_last: bool) -> str:
    payload["last_chunk"] = is_last
    return f"data: {json.dumps(payload)}\n\n"


@router.post("/create_outline")
async def chat_create_outline(request: Request, payload: CreateOutlineRequest):
    user_id = _require_user_id(request)
    if not user_id:
        return {"error": "user_id 缺失"}
    agent = request.app.state.agent

    config = {
        "configurable": {
            "thread_id": payload.thread_id,
            "assistant_id": user_id,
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
    outline = await create_outline_async(user_id)
    outline_id = outline.id

    async def event_generator():
        yield f"data: {json.dumps({'type': 'outline_id', 'outline_id': outline_id})}\n\n"
        for attempt in range(2):
            pending_event = None
            try:
                async for chunk, metadata in agent.astream(
                    input_data,
                    config=config,
                    context=UserContext(user_id=user_id, outline_id=outline_id),
                    stream_mode="messages",
                ):
                    content = chunk.content
                    tool_chunks = getattr(chunk, "tool_call_chunks", [])
                    tool_calls = getattr(chunk, "tool_calls", [])

                    if content:
                        event = {
                            "type": "content",
                            "content": _escape_chunk_value(content),
                        }
                        if pending_event is not None:
                            yield _format_sse_event(pending_event, False)
                        pending_event = event

                    if tool_chunks or tool_calls:
                        payload_chunk = {
                            "type": "tool_call",
                            "content": _escape_chunk_value(
                                tool_chunks if tool_chunks else tool_calls
                            ),
                        }
                        if pending_event is not None:
                            yield _format_sse_event(pending_event, False)
                        pending_event = payload_chunk
                if pending_event is not None:
                    yield _format_sse_event(pending_event, True)
                break
            except OperationalError as exc:
                if "SSL error: unexpected eof while reading" in str(exc) and attempt == 0:
                    continue
                raise

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/edit_outline_chat")
async def chat_edit_outline(request: Request, payload: EditOutlineRequest):
    user_id = _require_user_id(request)
    if not user_id:
        return {"error": "user_id 缺失"}
    agent = request.app.state.edit_agent

    config = {
        "configurable": {
            "thread_id": payload.thread_id,
            "assistant_id": user_id,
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
            pending_event = None
            try:
                async for chunk, metadata in agent.astream(
                    input_data,
                    config=config,
                    context=UserContext(user_id=user_id, outline_id=payload.outline_id),
                    stream_mode="messages",
                ):
                    content = chunk.content
                    tool_chunks = getattr(chunk, "tool_call_chunks", [])
                    tool_calls = getattr(chunk, "tool_calls", [])

                    if content:
                        event = {
                            "type": "content",
                            "content": _escape_chunk_value(content),
                        }
                        if pending_event is not None:
                            yield _format_sse_event(pending_event, False)
                        pending_event = event

                    if tool_chunks or tool_calls:
                        payload_chunk = {
                            "type": "tool_call",
                            "content": _escape_chunk_value(
                                tool_chunks if tool_chunks else tool_calls
                            ),
                        }
                        if pending_event is not None:
                            yield _format_sse_event(pending_event, False)
                        pending_event = payload_chunk
                if pending_event is not None:
                    yield _format_sse_event(pending_event, True)
                break
            except OperationalError as exc:
                if "SSL error: unexpected eof while reading" in str(exc) and attempt == 0:
                    continue
                raise

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/get_outline")
async def get_outline(request: Request, payload: GetOutlineRequest):
    user_id = _require_user_id(request)
    if not user_id:
        return {"error": "user_id 缺失"}
    outline = get_outline_by_id(payload.outline_id)
    if outline.user_id != user_id:
        return {"error": "没有权限读取该 outline"}
    if payload.version is not None:
        try:
            snapshot = get_outline_snapshot_by_version(payload.outline_id, payload.version)
        except ValueError as exc:
            return {"error": str(exc)}
        return {
            "outline_id": outline.id,
            "user_id": outline.user_id,
            "title": snapshot.title,
            "updated_at": snapshot.updated_at,
            "version": snapshot.version,
            "metadata": snapshot.metadata,
            "blocks": [block_to_dict(block) for block in snapshot.content],
        }
    return {
        "outline_id": outline.id,
        "user_id": outline.user_id,
        "title": outline.title,
        "updated_at": outline.updated_at,
        "version": outline.version,
        "metadata": outline.metadata,
        "blocks": [block_to_dict(block) for block in outline.content],
    }


@router.post("/list_outline_versions")
async def list_outline_versions(request: Request, payload: ListOutlineVersionsRequest):
    user_id = _require_user_id(request)
    if not user_id:
        return {"error": "user_id 缺失"}
    outline = get_outline_by_id(payload.outline_id)
    if outline.user_id != user_id:
        return {"error": "没有权限读取该 outline"}
    snapshots = list_outline_snapshots(payload.outline_id)
    return {
        "outline_id": outline.id,
        "versions": [
            {
                "snapshot_id": snapshot.id,
                "title": snapshot.title,
                "updated_at": snapshot.updated_at,
                "version": snapshot.version,
                "metadata": snapshot.metadata,
                "blocks": [block_to_dict(block) for block in snapshot.content],
            }
            for snapshot in snapshots
        ],
    }


@router.get("/list_outline_ids")
async def list_outline_ids(request: Request):
    user_id = _require_user_id(request)
    if not user_id:
        return {"error": "user_id 缺失"}
    outlines = list_outline_by_user(user_id)
    return {"outline_ids": [outline.id for outline in outlines]}


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}
