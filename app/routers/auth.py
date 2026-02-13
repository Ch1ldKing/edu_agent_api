from fastapi import APIRouter
from pydantic import BaseModel

from app.core.auth import JWTError, decode_supabase_jwt, get_user_id_from_claims


router = APIRouter(prefix="/auth", tags=["auth"])


class SupabaseAuthRequest(BaseModel):
    token: str


@router.post("/supabase")
async def auth_supabase(payload: SupabaseAuthRequest):
    try:
        claims = decode_supabase_jwt(payload.token)
    except RuntimeError as exc:
        return {"error": str(exc)}
    except JWTError:
        return {"error": "无效的 token"}
    user_id = get_user_id_from_claims(claims)
    if not user_id:
        return {"error": "无法解析用户信息"}
    return {
        "user_id": user_id,
        "expires_at": claims.get("exp"),
        "role": claims.get("role"),
    }
