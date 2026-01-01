from typing import Any, Optional

from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend, StoreBackend
from langchain_community.chat_models import ChatTongyi
from app.models import UserContext
from app.agent.tools import edit_outline_content, edit_outline_metadata, read_outline


def _build_model() -> Any:
    return ChatTongyi(
        model="qwen-plus",
        extra_body={},
    )


def user_postgres_backend_factory(rt):
    # 动态获取当前请求的用户 ID
    return CompositeBackend(
        default=StateBackend(rt),  # 根目录仍使用内存，加速临时操作
        routes={
            # 将 /memories/ 映射到 PostgresStore，并按用户 ID 隔离命名空间
            "/memories/": StoreBackend(rt)
        },
    )

from langchain.agents.middleware import ToolRetryMiddleware
def build_outline_agent(
    *,
    checkpointer: Optional[Any] = None,
    store: Optional[Any] = None,
    system_prompt: Optional[str] = None,
    context_schema: Optional[Any] = UserContext,
):
    prompt = system_prompt or(
        "你是一名教案设计专家，请根据用户需求生成教学大纲（outline），内容详略得当。"
        "使用 edit_outline_metadata 对大纲的标题和元数据进行编辑。"
        "使用 edit_outline_content 传入包含修改部分的 blocks 列表。"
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
    )
    retry_middleware = ToolRetryMiddleware(
        max_retries=3,           # 最大重试次数
        initial_delay=1.0,       # 初始延迟（秒）
        backoff_factor=2.0,      # 指数增加倍数
        retry_on=(Exception,),   # 捕获哪些异常进行重试
        on_failure='return_message'    # 失败耗尽后的行为："continue" 返回错误给 LLM，"raise" 抛出异常
    )

    return create_deep_agent(
        model=_build_model(),
        tools=[
            read_outline,
            edit_outline_metadata,
            edit_outline_content,
        ],
        backend=user_postgres_backend_factory,
        checkpointer=checkpointer,
        store=store,
        name="OutlineAgent",
        system_prompt=prompt,
        middleware=[retry_middleware],
        context_schema=context_schema,
    )
