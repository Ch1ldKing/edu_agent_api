from typing import Callable

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.auth import JWTError, decode_supabase_jwt, extract_bearer_token

PUBLIC_PATHS = {"/health", "/auth/supabase"}
PUBLIC_PREFIXES = ("/docs", "/openapi.json", "/redoc")


class SupabaseJWTMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable):
        path = request.url.path
        if request.method == "OPTIONS":
            return await call_next(request)
        if path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES):
            return await call_next(request)
        token = extract_bearer_token(request.headers.get("Authorization"))
        if not token:
            return JSONResponse(status_code=401, content={"error": "缺少 Authorization Bearer token"})
        try:
            claims = decode_supabase_jwt(token)
        except RuntimeError as exc:
            return JSONResponse(status_code=500, content={"error": str(exc)})
        except JWTError:
            return JSONResponse(status_code=401, content={"error": "无效的 access_token"})

        request.state.user = claims
        request.state.user_id = claims.get("sub") or claims.get("user_id")
        return await call_next(request)
