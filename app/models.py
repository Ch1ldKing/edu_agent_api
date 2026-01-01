from dataclasses import dataclass, field
from typing import Any, Dict, List
from uuid import uuid4


@dataclass
class Block:
    """
    Block 的 Docstring
    block 在 postgres 的 outline 中以 JSONB 存储
    """

    id: str
    type: str
    props: Dict[str, Any] = field(default_factory=dict)
    children: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class Outline:
    id: str
    user_id: str
    title: str
    # content 是一个JSONB结构，{"blocks": [...]}，这里直接映射为 Block 列表
    content: List[Block]
    updated_at: str
    version: int
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class OutlineSnapshot:
    id: str
    outline_id: str
    title: str
    updated_at: str
    content: List[Block]
    version: int
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class UserContext:
    user_id: str
    outline_id: str


def block_to_dict(block: Block) -> Dict[str, Any]:
    return {
        "id": block.id,
        "type": block.type,
        "props": block.props,
        "children": block.children,
    }


def block_from_dict(data: Dict[str, Any]) -> Block:
    children = data.get("children") or []
    return Block(
        id=str(data.get("id") or uuid4()),
        type=data.get("type", "paragraph"),
        props=data.get("props") or {},
        children=list(children),
    )
