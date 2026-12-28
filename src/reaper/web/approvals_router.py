"""Interactive approval API — Slack Block Kit & Teams MessageCard callbacks.

Endpoints:
  POST /api/v1/finops/approvals                     create a pending approval
  GET  /api/v1/finops/approvals                     list pending approvals
  POST /api/v1/finops/approvals/{id}/notify         push interactive message
  POST /api/v1/finops/approvals/decision            generic approve/reject
  POST /api/v1/finops/approvals/slack/interactions  Slack interactivity Request URL
  POST /api/v1/finops/approvals/teams               Teams HttpPOST action target
"""

from __future__ import annotations

import asyncio
import json
import os
from urllib.parse import parse_qs

import requests
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from reaper.services import approvals as approval_svc
from reaper.utils.error_handler import get_logger
from reaper.web.deps import require_mutation_auth

logger = get_logger(__name__)

approvals_router = APIRouter(tags=["approvals"])


def _configured_webhooks() -> dict[str, str]:
    """Resolve Slack/Teams webhook URLs from settings_state, then env."""
    urls = {"slack": "", "teams": ""}
    try:
        from reaper.web.app_async import settings_state

        urls["slack"] = settings_state.get("slack_webhook_url") or ""
        urls["teams"] = settings_state.get("teams_webhook_url") or ""
    except Exception:
        pass
    urls["slack"] = urls["slack"] or os.getenv("SLACK_WEBHOOK_URL", "")
    urls["teams"] = urls["teams"] or os.getenv("TEAMS_WEBHOOK_URL", "")
    return urls


def _public_base_url(request: Request) -> str:
    """Best-effort externally reachable base URL for callback links."""
    configured = os.getenv("REAPER_PUBLIC_URL", "").rstrip("/")
    if configured:
        return configured + "/"
    return str(request.base_url).rstrip("/") + "/"


@approvals_router.post(
    "/api/v1/finops/approvals", dependencies=[Depends(require_mutation_auth)]
)
async def create_approval_endpoint(request: Request):
    data = (await request.json() if await request.body() else {}) or {}
    title = (data.get("title") or "").strip()
    message = (data.get("message") or "").strip()
    if not title or not message:
        return JSONResponse(
            status_code=400,
            content={"status": "error", "message": "title and message are required"},
        )

    record = approval_svc.create_approval(
        title=title,
        message=message,
        action=data.get("action", "REAP"),
        provider=data.get("provider"),
        resource_id=data.get("resource_id"),
        resource_type=data.get("resource_type", ""),
        details=data.get("details") or {},
        estimated_savings=data.get("estimated_savings"),
        requested_by=data.get("requested_by", "api"),
    )
    # Never expose the decision token in API responses — it is embedded in the
    # chat messages and required to decide.
    public = {k: v for k, v in record.items() if k != "token"}
    return {"status": "success", "approval": public}


@approvals_router.get("/api/v1/finops/approvals")
async def list_approvals_endpoint():
    return {"status": "success", "approvals": approval_svc.list_pending()}


@approvals_router.post(
    "/api/v1/finops/approvals/{approval_id}/notify",
    dependencies=[Depends(require_mutation_auth)],
)
async def notify_approval_endpoint(request: Request, approval_id: str):
    approval = approval_svc.get_approval(approval_id)
    if approval is None:
        return JSONResponse(status_code=404, content={"status": "error", "message": "Unknown approval"})
    if approval["status"] != "pending":
        return JSONResponse(
            status_code=409,
            content={"status": "error", "message": f"Approval is {approval['status']}"},
        )

    data = (await request.json() if await request.body() else {}) or {}
    channels = data.get("channels") or ["slack", "teams"]
    urls = _configured_webhooks()
    # Optional explicit webhook override for the request.
    override = (data.get("webhook_url") or "").strip()

    results: dict[str, bool] = {}
    base = _public_base_url(request)

    def _send_all() -> dict[str, bool]:
        out: dict[str, bool] = {}
        for raw_ch in channels:
            ch = str(raw_ch).lower()
            if ch == "slack":
                out["slack"] = approval_svc.send_slack_approval(
                    override or urls["slack"], approval
                )
            elif ch == "teams":
                out["teams"] = approval_svc.send_teams_approval(
                    override or urls["teams"], approval, f"{base}api/v1/finops/approvals/teams"
                )
        return out

    results = await asyncio.to_thread(_send_all)
    return {"status": "success", "approval_id": approval_id, "delivered": results}


@approvals_router.post("/api/v1/finops/approvals/decision")
async def decision_endpoint(request: Request):
    data = (await request.json() if await request.body() else {}) or {}
    ok, payload = approval_svc.decide_approval(
        data.get("approval_id", ""),
        data.get("token", ""),
        data.get("decision", ""),
        actor=data.get("actor", "api"),
    )
    return JSONResponse(status_code=200 if ok else 400, content=payload)


# ── Slack interactivity callback ─────────────────────────────────────────────


def _post_response_url(response_url: str, text: str) -> None:
    try:
        requests.post(
            response_url,
            json={"response_type": "ephemeral", "text": text},
            timeout=10,
        )
    except Exception as exc:
        logger.warning(f"Slack response_url post failed: {exc}")


@approvals_router.post("/api/v1/finops/approvals/slack/interactions")
async def slack_interactions_endpoint(request: Request):  # noqa: PLR0911 - platform callback has many guard clauses
    raw_body = await request.body()

    # Verify Slack request signature when a signing secret is configured.
    signing_secret = os.getenv("SLACK_SIGNING_SECRET", "")
    if signing_secret:
        valid = approval_svc.verify_slack_signature(
            raw_body,
            request.headers.get("x-slack-request-timestamp", ""),
            request.headers.get("x-slack-signature", ""),
            signing_secret,
        )
        if not valid:
            return JSONResponse(status_code=401, content={"error": "invalid signature"})

    form = parse_qs(raw_body.decode("utf-8", errors="replace"))
    payload_raw = form.get("payload", [""])[0]
    if not payload_raw:
        # Slack also sends url_verification challenges during app setup.
        try:
            challenge_payload = json.loads(payload_raw or "{}")
        except json.JSONDecodeError:
            challenge_payload = {}
        if form.get("type") == ["url_verification"] or challenge_payload.get("type") == "url_verification":
            return {"challenge": challenge_payload.get("challenge", "")}
        return JSONResponse(status_code=400, content={"error": "missing payload"})

    try:
        payload = json.loads(payload_raw)
    except json.JSONDecodeError:
        return JSONResponse(status_code=400, content={"error": "invalid payload JSON"})

    ptype = payload.get("type")
    if ptype == "url_verification":
        return {"challenge": payload.get("challenge", "")}
    if ptype != "block_actions":
        return {"ok": True}

    actions = payload.get("actions") or []
    if not actions:
        return {"ok": True}
    try:
        value = json.loads(actions[0].get("value", "{}"))
    except json.JSONDecodeError:
        return JSONResponse(status_code=400, content={"error": "invalid action value"})

    approval_id = value.get("approval_id", "")
    token = value.get("token", "")
    decision = value.get("decision", "")
    user = (payload.get("user") or {}).get("username") or (payload.get("user") or {}).get("id") or "slack"
    response_url = payload.get("response_url", "")

    # Ack immediately — Slack requires a response within ~3s and execution can
    # involve slow cloud API calls. Final result is posted to response_url.
    def _decide_and_report() -> None:
        ok, result = approval_svc.decide_approval(
            approval_id, token, decision, actor=f"slack:{user}"
        )
        if response_url:
            icon = "✅" if ok and result.get("decision") == "approve" else "❌"
            _post_response_url(
                response_url,
                f"{icon} Approval `{approval_id[:8]}` {result.get('decision', 'failed')}: "
                f"{result.get('message') or json.dumps(result.get('result', {}))[:300]}",
            )

    asyncio.get_event_loop().run_in_executor(None, _decide_and_report)
    return {
        "response_type": "ephemeral",
        "text": f"⏳ Processing {decision} for approval `{approval_id[:8]}`…",
    }


# ── Teams HttpPOST callback ──────────────────────────────────────────────────


@approvals_router.post("/api/v1/finops/approvals/teams")
async def teams_approval_endpoint(request: Request):
    try:
        data = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "invalid JSON body"})

    ok, payload = approval_svc.decide_approval(
        data.get("approval_id", ""),
        data.get("token", ""),
        data.get("decision", ""),
        actor="teams",
    )
    icon = "✅" if ok and payload.get("decision") == "approve" else "❌"
    detail = payload.get("message") or json.dumps(payload.get("result", {}))[:300]
    # Teams renders a refreshed MessageCard when the response is one.
    return {
        "@type": "MessageCard",
        "@context": "http://schema.org/extensions",
        "themeColor": "0076D7",
        "summary": "Cloud-Reaper approval decision recorded",
        "sections": [
            {
                "activityTitle": f"{icon} Approval `{str(data.get('approval_id', ''))[:8]}`",
                "text": detail,
            }
        ],
    }
