"""Shared FastAPI dependencies for the Cloud-Reaper web app."""

from __future__ import annotations

import asyncio
import os
import secrets

from fastapi import Request
from fastapi.responses import JSONResponse


async def require_mutation_auth(request: Request):
    """Gate destructive/mutating endpoints.

    A request is authorized when ANY of the following holds:
      1. ``X-API-Key`` (or ``Authorization: Bearer``) matches the
         ``REAPER_API_TOKEN`` env-var (constant-time compare).
      2. The vault is configured AND the session is vault-unlocked.
      3. Neither a vault nor an API token is configured — first-run/dev mode
         on the loopback-bound server.

    Returns a 403 JSONResponse to short-circuit the route when unauthorized.
    """
    token = (os.getenv("REAPER_API_TOKEN") or "").strip()
    if token:
        auth = request.headers.get("authorization", "")
        supplied = request.headers.get("x-api-key") or (
            auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        )
        if supplied and secrets.compare_digest(supplied, token):
            return None

    def _vault_state() -> tuple[bool, bool]:
        try:
            from reaper.web.routers.vault import _is_vault_unlocked, _vault_settings_row

            configured = _vault_settings_row() is not None
            return configured, (_is_vault_unlocked(request) if configured else False)
        except Exception:
            return False, False

    configured, unlocked = await asyncio.to_thread(_vault_state)
    if unlocked:
        return None
    if not configured and not token:
        return None

    return JSONResponse(
        status_code=403,
        content={
            "status": "error",
            "message": "Mutation requires an unlocked vault or a valid API token (X-API-Key).",
            "code": "AUTH_REQUIRED",
        },
    )


# Substrings that indicate missing cloud credentials/configuration rather than
# an internal fault.  Endpoints should surface these as 503 so the UI can show
# a "connect a provider" state instead of a generic 500.
_CONFIG_ERROR_MARKERS = (
    "is required to initialize",
    "credentials",
    "not configured",
    "no active",
    "subscription_id",
    "az login",
    "defaultazurecredential",
)


def api_error_response(exc: Exception, *, status_code: int = 500) -> JSONResponse:
    """Build a consistent error JSONResponse for route handlers.

    Returns 503 + ``code: NOT_CONFIGURED`` when the exception looks like a
    missing-credentials/configuration problem; otherwise the supplied
    ``status_code`` (default 500).
    """
    msg = str(exc)
    lowered = msg.lower()
    if any(marker in lowered for marker in _CONFIG_ERROR_MARKERS):
        return JSONResponse(
            status_code=503,
            content={
                "status": "error",
                "code": "NOT_CONFIGURED",
                "message": msg,
                "user_message": "Cloud credentials are not configured. Connect a provider in Settings to enable live data.",
            },
        )
    return JSONResponse(status_code=status_code, content={"status": "error", "message": msg})
