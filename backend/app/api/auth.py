"""Optional bearer-token protection for state-changing endpoints ("authorised personnel" in the brief).

If the API_TOKEN environment variable is set, approve/reject, simulate and reset require
`Authorization: Bearer <token>`. The comparison is constant-time. If it is not set (the public demo), these
endpoints stay open so judges can try the workflow; this is logged once at startup.
"""

from __future__ import annotations

import hmac
import logging

from fastapi import Header, HTTPException

from ..config import settings

log = logging.getLogger("medsupply")
if not settings.api_token:
    log.warning("API_TOKEN not set: write endpoints are open (demo mode).")


def require_token(authorization: str | None = Header(default=None)) -> None:
    """FastAPI dependency: enforce the bearer token when one is configured."""
    if not settings.api_token:
        return
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(token.encode(), settings.api_token.encode()):
        raise HTTPException(401, "Missing or invalid token", headers={"WWW-Authenticate": "Bearer"})
