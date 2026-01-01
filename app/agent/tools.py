from typing import Any, Dict, List, Optional, Union
from typing import Literal

from langchain.tools import ToolRuntime, tool
from pydantic import BaseModel, ConfigDict, Field

from app.mappers.outline_mapper import get_outline_by_id, update_outline
from app.models import UserContext, block_from_dict, block_to_dict


# TODO 对于几个tool实现args_schema说明编写，帮助LLM读取参数
class _ReadOutlineArgs(BaseModel):
    block_offset: int = Field(0, description="读取块的起始偏移量（从 0 开始）")
    block_limit: int = Field(100, description="读取块的数量上限")


@tool(args_schema=_ReadOutlineArgs)
def read_outline(
    runtime: ToolRuntime[UserContext], block_offset: int = 0, block_limit: int = 100
) -> Dict[str, Any]:
    """
    read_outline 的 Docstring

    Args:
        该函数用于获取指定大纲的内容，支持按块偏移量获取
        block_offset: 读取块的起始偏移量
        block_limit: 读取块的数量上限

    Returns:
        大纲内容的字符串表示

    !!! note
    - Use pagination (offset/limit) for large outline to avoid context overflow
    - First scan: `read_outline(block_limit=20)` to see content structure
    - Read more: `read_outline(block_offset=20, block_limit=20)` for next section
    - ALWAYS read a file before editing it
    - If file exists but is empty, you'll receive a system reminder warning
    """
    user_id = runtime.context.user_id
    outline_id = runtime.context.outline_id
    if not outline_id:
        return {"error": "outline_id 未设置"}
    outline = get_outline_by_id(outline_id)
    if outline.user_id != user_id:
        return {"error": "没有权限读取该 outline"}
    total = len(outline.content)
    start = max(block_offset, 0)
    end = min(start + max(block_limit, 1), total)
    blocks = [block_to_dict(b) for b in outline.content[start:end]]
    return {
        "title": outline.title,
        "block_offset": start,
        "block_limit": block_limit,
        "total_blocks": total,
        "blocks": blocks,
    }


class _EditOutlineMetadataArgs(BaseModel):
    title: Optional[str] = Field(None, description="新的大纲标题")
    metadata: Optional[Dict[str, Any]] = Field(None, description="新的元数据字典")


@tool(args_schema=_EditOutlineMetadataArgs)
def edit_outline_metadata(
    runtime: ToolRuntime[UserContext],
    title: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    edit_outline_metadata 的 Docstring
    该函数用于更新大纲的标题和元数据。
    Args:
        title: 新的大纲标题
        metadata: 新的元数据字典
    """
    user_id = runtime.context.user_id
    outline_id = runtime.context.outline_id
    if not outline_id:
        return {"error": "outline_id 未设置"}
    outline = get_outline_by_id(outline_id)
    if outline.user_id != user_id:
        return {"error": "没有权限编辑该 outline"}
    updated = update_outline(
        outline_id=outline_id,
        title=title,
        metadata=metadata,
    )
    return {
        "outline_id": updated.id,
        "title": updated.title,
        "version": updated.version,
        "metadata": updated.metadata,
    }

class Inline(BaseModel):
    text: str = Field(..., description="文本内容")
    bold: Optional[bool] = Field(False, description="加粗")
    italic: Optional[bool] = Field(False, description="斜体")
    underline: Optional[bool] = Field(False, description="下划线")
    code: Optional[bool] = Field(False, description="行内代码")
    equation: Optional[bool] = Field(False, description="行内公式")


class Block(BaseModel):
    id: Optional[str] = Field(None, description="已有 block 的 ID，新建 block 不需要")
    type: Literal[
        "paragraph",
        "heading",
        "bulleted_list",
        "numbered_list",
        "code",
        "quote",
        "equation",
    ] = Field(..., description="Block 类型")
    props: Optional[Dict[str, Any]] = Field(
        default_factory=dict, description="Block 的附加属性，如 heading level"
    )
    children: Optional[List[Inline]] = Field(
        default_factory=list, description="文本内容（inline runs）"
    )


class ExistingBlocksPlaceholder(BaseModel):
    type: Literal["existing_blocks"] = Field("existing_blocks", alias="__type")
    model_config = ConfigDict(populate_by_name=True)


class EditBlocksOutput(BaseModel):
    blocks: List[Union[ExistingBlocksPlaceholder, Block]] = Field(
        ...,
        description=(
            "文档最终 blocks 列表："
            '使用 {"__type": "existing_blocks"} 表示保留原有 blocks；'
            "新增或修改的 block 直接写完整结构；"
            "顺序即最终文档顺序。"
        ),
    )


@tool(args_schema=EditBlocksOutput)
def edit_outline_content(
    runtime: ToolRuntime[UserContext], blocks: List[Union[ExistingBlocksPlaceholder, Block]]
) -> Dict[str, Any]:
    """
    block 样例：
    {"type": "paragraph", "children": [{ "text": "Hello ", "bold": true},{"text": "world"}]}
    {"id": "b2", "type": "heading", "props": {"level": 2},"children": [{ "text": "章节标题" }]}
    {"id": "b3","type": "bulleted_list","children": [{ "text": "苹果" },{ "text": "香蕉" }]}
    要求：
    - 在 edit_outline_content 前必须使用 read_outline 读取当前内容，以确保了解当前 block 结构。
    - {"__type": "existing_blocks"} 仅允许出现一次，用来保留原有 blocks。
    - 对于同一个 block 的更新，必须一次性传入完整的 children 列表，否则会覆盖未传入的内容。

    Returns:
    返回一个 dict, 包含 outline_id 与 blocks 数量；或者错误信息 error
    """
    user_id = runtime.context.user_id
    outline_id = runtime.context.outline_id
    if not outline_id:
        return {"error": "outline_id 未设置"}
    outline = get_outline_by_id(outline_id)
    if outline.user_id != user_id:
        return {"error": "没有权限编辑该 outline"}

    def normalize_blocks(blocks_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        normalized: List[Dict[str, Any]] = []
        index_by_id: Dict[str, int] = {}
        for block in blocks_list:
            block_id = block.get("id")
            if block_id and block_id in index_by_id:
                normalized[index_by_id[block_id]] = block
                continue
            normalized.append(block)
            if block_id:
                index_by_id[block_id] = len(normalized) - 1
        return normalized

    existing_blocks_count = 0
    merged_blocks: List[Dict[str, Any]] = []
    old_blocks = [block_to_dict(b) for b in outline.content]

    for item in blocks:
        if isinstance(item, ExistingBlocksPlaceholder):
            existing_blocks_count += 1
            if existing_blocks_count > 1:
                return {"error": "existing_blocks 仅允许出现一次"}
            merged_blocks.extend(old_blocks)
            continue
        merged_blocks.append(item.model_dump(exclude_none=True))

    if existing_blocks_count == 0:
        merged_blocks = [
            item.model_dump(exclude_none=True)
            for item in blocks
            if isinstance(item, Block)
        ]

    merged_blocks = normalize_blocks(merged_blocks)
    outline.content = [block_from_dict(block) for block in merged_blocks]

    updated_outline = update_outline(
        outline_id=outline_id,
        content=outline.content,
    )
    return {
        "outline_id": updated_outline.id,
        "total_blocks": len(updated_outline.content),
    }
