"""Access control for administrative endpoints (disabled unless explicitly configured)."""
import hmac

from fastapi import Header, HTTPException

from services import config


def require_admin(authorization: str = Header(None)):
    """
    FastAPI dependency: the admin API must be enabled (VARUNA_ENABLE_ADMIN_API=true), a token must
    be configured (VARUNA_ADMIN_TOKEN) and the request must carry "Authorization: Bearer <token>".
    A disabled admin API answers 404 so its existence is not advertised.
    """
    if not (config.ENABLE_ADMIN_API and config.ADMIN_TOKEN):
        raise HTTPException(status_code=404, detail="Not Found")
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(token.strip().encode(), config.ADMIN_TOKEN.encode()):
        raise HTTPException(status_code=401, detail="Administrator token required",
                            headers={"WWW-Authenticate": "Bearer"})
