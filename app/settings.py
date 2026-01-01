import os


def set_default_env() -> None:
    os.environ.setdefault(
        "DATABASE_URI",
        "*",
    )
    os.environ.setdefault("DASHSCOPE_API_KEY", "*")
    os.environ.setdefault("LANGSMITH_TRACING", "false")
    os.environ.setdefault("LANGSMITH_PROJECT", "*")
    os.environ.setdefault(
        "LANGSMITH_API_KEY",
        "*",
    )
    os.environ.setdefault("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com")
