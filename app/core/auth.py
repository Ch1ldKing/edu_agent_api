from typing import Any, Dict, Optional

import os
from supabase import Client, create_client


class JWTError(Exception):
    pass


def decode_supabase_jwt(token: str) -> Dict[str, Any]:
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_KEY")
    if not url or not key:
        raise JWTError("SUPABASE_URL or SUPABASE_KEY is not set")
    supabase: Client = create_client(url, key)
    user_claims = supabase.auth.get_claims(token)
    claims = user_claims.get("claims") if isinstance(user_claims, dict) else None
    if not claims:
        raise JWTError("无法解析用户信息")
    return claims


def extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    prefix = "Bearer "
    if not authorization.startswith(prefix):
        return None
    token = authorization[len(prefix):].strip()
    return token or None


def get_user_id_from_claims(claims: Dict[str, Any]) -> Optional[str]:
    return claims.get("sub") or claims.get("user_id")


__all__ = [
    "JWTError",
    "decode_supabase_jwt",
    "extract_bearer_token",
    "get_user_id_from_claims",
]
