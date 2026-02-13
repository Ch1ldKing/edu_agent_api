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

edit_subagent = {
    "name": "edit_outline_subagent",
    "description": "MUST call it after you complete the outline.txt, which will help you polish it.",
    "system_prompt": """Your job is to convert the markdown version of outline to the blocks version and follow the definitions available for the latter.
    1. First, use read_file to read the existing outline.txt, it's markdown content, store in /memories/teaching/*/outline.txt.
    2. Use tools read_outline to read the outline content which stored in json blocks.
    3. Then, use edit_outline_metadata to edit the outline title and metadata if needed. 
    4. use read_outline and edit_outline_content to iteratively edit the outline blocks until the outline is complete.

    Output format:
    - boolean value: whether the outline editing is completed.

    Don't output anything else except the final boolean value.
    """,
    "tools": [read_outline, edit_outline_metadata, edit_outline_content],
}

# Save the materials of teaching to /memories/teaching/, separately saved according to the knowledge point:
# For example, when the knowledge point is "Trigonometric function", save:
# - /memories/teaching/trigonometric_function/outline.txt - Teaching outline
# When teaching other knowledge points, you can refer to these files and use the learned knowledge points and homework to make students think in connection

# Here are other materials not related to a specific knowledge point, such as:
# - /memories/teaching/outline_style.txt - User preferred outline style

from langchain.agents.middleware import ToolRetryMiddleware
def build_outline_agent(
    *,
    checkpointer: Optional[Any] = None,
    store: Optional[Any] = None,
    system_prompt: Optional[str] = None,
    context_schema: Optional[Any] = UserContext,
):
    prompt = system_prompt or(
        "You are an expert in instructional design. Please generate a detailed teaching outline based on the user's requirements. "
        "Use edit_outline_metadata to edit the outline title and metadata. "
        "Use edit_outline_content to pass a blocks list that only contains the modified parts. "
        "Before calling edit_outline_content, you must use read_outline to read the current content to ensure you do not overwrite content you have not read. "
        "Only one existing_blocks placeholder is allowed. Use read_outline to obtain the current outline content."
        """
The outline should follow these principles:
- Take the students’ learning and understanding process as the main thread  
- Use problem-driven learning instead of one-way knowledge delivery  
- Aim for “being able to use”, not merely “covering all content”  
- Emphasize process participation and the formation of thinking

Follow this structure:
I. Before class: Activate prior experience
1. Context introduction  
   Note: Drawn from daily life or existing experience; immediately understandable; can be a question, a phenomenon, or a simple scenario
2. Core question  
   Note: Only one is needed; students cannot solve it yet, but can after learning; it runs through the entire lesson
3. Light preparation  
   Note: Do not introduce new knowledge; do not add burden; can be observation, thinking, or simple judgment
---
II. During class: Construct understanding (core phase)
1. Review the context and clarify objectives  
   Note: Explain in student-friendly language what problem this lesson aims to solve
2. Inquiry and discovery  
   Note: Students think first, then discuss; guide them to discover patterns through observation, discussion, trial, or comparison
3. Teacher guidance  
   Note: Precisely explain key methods; organize steps; correct common mistakes; keep language concise
4. In-class practice  
   Note: One typical example plus variations
   - Basic level: consolidate methods (everyone can do it)  
   - Intermediate level: understanding and application (most students complete)  
   - Advanced level: thinking enhancement (some students)
5. Immediate feedback and summary  
   Note: Clearly state what has been learned, common pitfalls, and why the method works
---
III. After class: Consolidation and transfer
1. Homework design  
   Note: Small but high-quality; aligned with lesson objectives; avoid mechanical repetition
2. Learning reflection  
   Note: Can be completed in one sentence — what I have learned / what is still unclear
3. Differentiated extension  
   - Basic consolidation  
   - Applied improvement  
   - Advanced exploration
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
        # backend=user_postgres_backend_factory,
        checkpointer=checkpointer,
        store=store,
        name="OutlineAgent",
        system_prompt=prompt,
        middleware=[retry_middleware],
        context_schema=context_schema,
    )
