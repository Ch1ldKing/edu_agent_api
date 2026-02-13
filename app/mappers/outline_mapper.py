from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from psycopg.types.json import Json
from starlette.concurrency import run_in_threadpool

from app.core.db import get_conn
from app.models import Block, Outline, OutlineSnapshot, block_from_dict, block_to_dict

_TABLES_READY = False


def _as_uuid(value: str, field_name: str) -> UUID:
    try:
        return UUID(str(value))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid UUID") from exc


def _ensure_tables() -> None:
    global _TABLES_READY
    if _TABLES_READY:
        return
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS outlines (
                    id UUID PRIMARY KEY,
                    user_id UUID NOT NULL,
                    title TEXT NOT NULL,
                    content JSONB NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL,
                    version INT NOT NULL,
                    metadata JSONB NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS outline_snapshots (
                    id UUID PRIMARY KEY,
                    outline_id UUID NOT NULL REFERENCES outlines(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL,
                    content JSONB NOT NULL,
                    version INT NOT NULL,
                    metadata JSONB NOT NULL
                )
                """
            )
    _TABLES_READY = True


def _outline_from_row(row: Tuple[Any, ...]) -> Outline:
    content = row[3] or {"blocks": []}
    blocks_data = content.get("blocks", []) if isinstance(content, dict) else []
    return Outline(
        id=str(row[0]),
        user_id=str(row[1]),
        title=row[2],
        content=[block_from_dict(b) for b in blocks_data],
        updated_at=row[4].isoformat(),
        version=row[5],
        metadata=row[6] or {},
    )


def _outline_snapshot_from_row(row: Tuple[Any, ...]) -> OutlineSnapshot:
    content = row[4] or {"blocks": []}
    blocks_data = content.get("blocks", []) if isinstance(content, dict) else []
    return OutlineSnapshot(
        id=str(row[0]),
        outline_id=str(row[1]),
        title=row[2],
        updated_at=row[3].isoformat(),
        content=[block_from_dict(b) for b in blocks_data],
        version=row[5],
        metadata=row[6] or {},
    )


def create_outline(
    user_id: str, title: str = "", metadata: Optional[Dict[str, Any]] = None
) -> Outline:
    _ensure_tables()
    outline_id = uuid4()
    user_uuid = _as_uuid(user_id, "user_id")
    now = datetime.now(timezone.utc)
    meta = metadata or {}
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO outlines (id, user_id, title, content, updated_at, version, metadata)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    outline_id,
                    user_uuid,
                    title,
                    Json({"blocks": []}),
                    now,
                    1,
                    Json(meta),
                ),
            )
            cur.execute(
                """
                INSERT INTO outline_snapshots (id, outline_id, title, updated_at, content, version, metadata)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    uuid4(),
                    outline_id,
                    title,
                    now,
                    Json({"blocks": []}),
                    1,
                    Json(meta),
                ),
            )
    return Outline(
        id=str(outline_id),
        user_id=str(user_uuid),
        title=title,
        content=[],
        updated_at=now.isoformat(),
        version=1,
        metadata=meta,
    )


async def create_outline_async(
    user_id: str, title: str = "", metadata: Optional[Dict[str, Any]] = None
) -> Outline:
    return await run_in_threadpool(create_outline, user_id, title, metadata)


def get_outline_by_id(outline_id: str) -> Outline:
    _ensure_tables()
    outline_uuid = _as_uuid(outline_id, "outline_id")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, user_id, title, content, updated_at, version, metadata
                FROM outlines
                WHERE id = %s
                """,
                (outline_uuid,),
            )
            row = cur.fetchone()
    if not row:
        raise ValueError(f"outline_id={outline_id} not found")
    return _outline_from_row(row)


def list_outline_by_user(user_id: str) -> List[Outline]:
    _ensure_tables()
    user_uuid = _as_uuid(user_id, "user_id")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, user_id, title, content, updated_at, version, metadata
                FROM outlines
                WHERE user_id = %s
                ORDER BY updated_at DESC
                """,
                (user_uuid,),
            )
            rows = cur.fetchall()
    return [_outline_from_row(row) for row in rows]


def list_outline_snapshots(outline_id: str) -> List[OutlineSnapshot]:
    _ensure_tables()
    outline_uuid = _as_uuid(outline_id, "outline_id")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, outline_id, title, updated_at, content, version, metadata
                FROM outline_snapshots
                WHERE outline_id = %s
                ORDER BY version ASC
                """,
                (outline_uuid,),
            )
            rows = cur.fetchall()
    return [_outline_snapshot_from_row(row) for row in rows]


def get_outline_snapshot_by_version(outline_id: str, version: int) -> OutlineSnapshot:
    _ensure_tables()
    outline_uuid = _as_uuid(outline_id, "outline_id")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, outline_id, title, updated_at, content, version, metadata
                FROM outline_snapshots
                WHERE outline_id = %s AND version = %s
                """,
                (outline_uuid, version),
            )
            row = cur.fetchone()
    if not row:
        raise ValueError(f"outline_id={outline_id} version={version} not found")
    return _outline_snapshot_from_row(row)


def save_outline_snapshot(outline: Outline) -> OutlineSnapshot:
    """
    save_outline_snapshot 的 Docstring
    该函数用于触发保存，将当前 Outline 的内容保存为一个新的快照版本，并更新 Outline 的版本号。
    :param outline: 说明
    :type outline: Outline
    :return: 说明
    :rtype: OutlineSnapshot
    """
    _ensure_tables()
    now = datetime.now(timezone.utc)
    new_version = outline.version + 1
    snapshot_id = uuid4()
    outline_uuid = _as_uuid(outline.id, "outline_id")
    content_payload = {"blocks": [block_to_dict(b) for b in outline.content]}
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO outline_snapshots (id, outline_id, title, updated_at, content, version, metadata)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    snapshot_id,
                    outline_uuid,
                    outline.title,
                    now,
                    Json(content_payload),
                    new_version,
                    Json(outline.metadata or {}),
                ),
            )
            cur.execute(
                """
                UPDATE outlines
                SET title = %s, content = %s, updated_at = %s, version = %s, metadata = %s
                WHERE id = %s
                """,
                (
                    outline.title,
                    Json(content_payload),
                    now,
                    new_version,
                    Json(outline.metadata or {}),
                    outline.id,
                ),
            )
    return OutlineSnapshot(
        id=str(snapshot_id),
        outline_id=str(outline_uuid),
        title=outline.title,
        updated_at=now.isoformat(),
        content=outline.content,
        version=new_version,
        metadata=outline.metadata,
    )


def update_outline(
    outline_id: str,
    title: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    content: Optional[List[Block]] = None,
) -> Outline:
    """
    update_outline 的 Docstring
    该函数用于更新 Outline 的内容或标题等元信息。
    """
    _ensure_tables()
    existing = get_outline_by_id(outline_id)
    outline_uuid = _as_uuid(outline_id, "outline_id")
    updated_title = title if title is not None else existing.title
    updated_metadata = metadata if metadata is not None else existing.metadata
    updated_content = content if content is not None else existing.content
    now = datetime.now(timezone.utc)
    payload = {"blocks": [block_to_dict(b) for b in updated_content]}
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE outlines
                SET title = %s, content = %s, updated_at = %s, metadata = %s
                WHERE id = %s
                """,
                (
                    updated_title,
                    Json(payload),
                    now,
                    Json(updated_metadata or {}),
                    outline_uuid,
                ),
            )
    return Outline(
        id=existing.id,
        user_id=existing.user_id,
        title=updated_title,
        content=updated_content,
        updated_at=now.isoformat(),
        version=existing.version,
        metadata=updated_metadata or {},
    )
