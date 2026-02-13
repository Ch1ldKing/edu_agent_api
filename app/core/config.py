from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path


def _get_env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    if value is not None:
        return value
    return default


_config_loaded = False


def _parse_env_file(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    if not path.exists() or not path.is_file():
        return data
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key:
            data[key] = value
    return data


def init_config() -> None:
    global _config_loaded
    if _config_loaded:
        return
    config_path = _get_env("CONFIG_FILE", ".env")
    env_path = Path(config_path)
    for key, value in _parse_env_file(env_path).items():
        os.environ.setdefault(key, value)
    _config_loaded = True


@dataclass(frozen=True)
class AppConfig:
    database_uri: str | None
    dashscope_api_key: str | None
    langsmith_tracing: str
    langsmith_project: str | None
    langsmith_api_key: str | None
    langsmith_endpoint: str | None
    supabase_project_id: str | None
    supabase_jwt_audience: str
    supabase_url: str | None
    supabase_key: str | None
    host: str
    port: int


@lru_cache
def get_config() -> AppConfig:
    init_config()
    port_raw = _get_env("PORT", "8000")
    try:
        port = int(port_raw) if port_raw is not None else 8000
    except ValueError:
        port = 8000
    return AppConfig(
        database_uri=_get_env("DATABASE_URI"),
        dashscope_api_key=_get_env("DASHSCOPE_API_KEY"),
        langsmith_tracing=_get_env("LANGSMITH_TRACING", "false"),
        langsmith_project=_get_env("LANGSMITH_PROJECT"),
        langsmith_api_key=_get_env("LANGSMITH_API_KEY"),
        langsmith_endpoint=_get_env("LANGSMITH_ENDPOINT"),
        supabase_project_id=_get_env("SUPABASE_PROJECT_ID"),
        supabase_jwt_audience=_get_env("SUPABASE_JWT_AUDIENCE", "authenticated") or "authenticated",
        supabase_url=_get_env("SUPABASE_URL"),
        supabase_key=_get_env("SUPABASE_KEY"),
        host=_get_env("HOST", "0.0.0.0") or "0.0.0.0",
        port=port,
    )
