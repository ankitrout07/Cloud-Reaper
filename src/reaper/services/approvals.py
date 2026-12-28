"""Interactive approval workflow for Slack and Microsoft Teams.

Cloud-Reaper can post actionable approval requests to Slack (Block Kit
buttons) and Teams (Office 365 connector MessageCard ``HttpPOST`` actions).
Each approval carries an unguessable token; the decision endpoint validates
the token before executing the underlying remediation, so possession of the
message itself is the authorization capability.

Flow:
    1. ``create_approval(...)`` registers a pending action and returns ids.
    2. ``send_slack_approval`` / ``send_teams_approval`` post the interactive
       message to the configured incoming webhook.
    3. The chat platform calls back into ``approvals_router`` endpoints, which
       delegate to ``decide_approval`` — the same ``execute_reap`` + audit
       path used by ``/api/finops/issues/remediate``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import uuid
from typing import Any

import requests

from reaper.utils.error_handler import get_logger

logger = get_logger(__name__)

APPROVAL_TTL_SECONDS = int(os.getenv("REAPER_APPROVAL_TTL_SEC", "3600"))

_pending: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


def _audit_decision(approval: dict[str, Any], decision: str, actor: str) -> None:
    """Best-effort ActionLog/ReapAction write mirroring finops._record_finops_action."""
    try:
        from reaper.engine.models.resources import ActionLog, ReapAction, SessionLocal

        db = SessionLocal()
        try:
            db.add(
                ActionLog(
                    resource_id=None,
                    action_type="APPROVAL_DECISION",
                    status="SUCCESS",
                    details=json.dumps(
                        {
                            "approval_id": approval["approval_id"],
                            "decision": decision,
                            "actor": actor,
                            "resource_id": approval.get("resource_id"),
                            "action": approval.get("action"),
                        }
                    ),
                )
            )
            db.add(
                ReapAction(
                    resource_id=None,
                    action=approval.get("action") or decision.upper(),
                    authorized_by=f"approval:{actor}:{approval.get('resource_id') or '-'}",
                )
            )
            db.commit()
        finally:
            db.close()
    except Exception as exc:
        logger.warning(f"approval audit write failed: {exc}")


def create_approval(  # noqa: PLR0913 - public API mirrors approval record fields
    title: str,
    message: str,
    *,
    action: str = "REAP",
    provider: str | None = None,
    resource_id: str | None = None,
    resource_type: str = "",
    details: dict | None = None,
    estimated_savings: float | None = None,
    requested_by: str = "system",
) -> dict[str, Any]:
    """Register a pending approval and return its public handle."""
    approval_id = uuid.uuid4().hex
    token = secrets.token_urlsafe(24)
    record = {
        "approval_id": approval_id,
        "token": token,
        "title": title,
        "message": message,
        "action": action,
        "provider": (provider or "").lower() or None,
        "resource_id": resource_id,
        "resource_type": resource_type,
        "details": details or {},
        "estimated_savings": estimated_savings,
        "requested_by": requested_by,
        "status": "pending",
        "created_at": time.time(),
        "expires_at": time.time() + APPROVAL_TTL_SECONDS,
        "decided_by": None,
        "decision": None,
        "result": None,
    }
    with _lock:
        _pending[approval_id] = record
    logger.info(f"approval created: {approval_id} action={action} resource={resource_id}")
    return record


def get_approval(approval_id: str) -> dict[str, Any] | None:
    with _lock:
        record = _pending.get(approval_id)
    if record is None:
        return None
    if record["status"] == "pending" and time.time() > record["expires_at"]:
        record["status"] = "expired"
    return record


def list_pending() -> list[dict[str, Any]]:
    now = time.time()
    with _lock:
        records = list(_pending.values())
    out = []
    for r in records:
        if r["status"] == "pending" and now <= r["expires_at"]:
            out.append({k: v for k, v in r.items() if k != "token"})
    return out


def _execute_action(approval: dict[str, Any]) -> dict[str, Any]:
    """Run the approved remediation — same path as /api/finops/issues/remediate."""
    resource_id = approval.get("resource_id")
    if not resource_id:
        return {"executed": False, "note": "approval carries no resource_id; audit only"}

    from reaper.collectors.providers.generic import get_cloud_collector

    collector = get_cloud_collector(approval.get("provider"))
    result = collector.execute_reap(resource_id, approval.get("resource_type") or "")
    result.setdefault("provider", approval.get("provider") or collector.provider)
    return {"executed": True, **result}


def decide_approval(
    approval_id: str,
    token: str,
    decision: str,
    *,
    actor: str = "unknown",
) -> tuple[bool, dict[str, Any]]:
    """Validate and record an approve/reject decision.

    Returns ``(ok, payload)`` where payload carries status/result or an error.
    """
    approval = get_approval(approval_id)
    if approval is None:
        return False, {"status": "error", "message": "Unknown approval_id"}

    # Atomically validate and claim the decision so concurrent callbacks
    # (e.g. Slack + Teams) cannot execute the same approval twice.
    with _lock:
        if approval["status"] != "pending":
            return False, {
                "status": "error",
                "message": f"Approval already {approval['status']}",
            }
        if time.time() > approval["expires_at"]:
            approval["status"] = "expired"
            return False, {"status": "error", "message": "Approval expired"}
        if not secrets.compare_digest(token or "", approval["token"]):
            return False, {"status": "error", "message": "Invalid approval token"}

        decision = (decision or "").lower()
        if decision not in ("approve", "reject"):
            return False, {"status": "error", "message": "decision must be 'approve' or 'reject'"}

        approval["status"] = "processing"
        approval["decided_by"] = actor
        approval["decision"] = decision

    result: dict[str, Any] = {"executed": False}
    final_status = "approved" if decision == "approve" else "rejected"
    if decision == "approve":
        try:
            result = _execute_action(approval)
        except Exception as exc:
            result = {"executed": True, "status": "error", "error": str(exc)}
            final_status = "failed"
    approval["status"] = final_status
    approval["result"] = result
    _audit_decision(approval, decision, actor)

    return True, {
        "status": "success",
        "approval_id": approval_id,
        "decision": decision,
        "actor": actor,
        "result": result,
    }


# ── Slack ────────────────────────────────────────────────────────────────────


def _slack_value(approval: dict[str, Any], decision: str) -> str:
    return json.dumps(
        {
            "approval_id": approval["approval_id"],
            "token": approval["token"],
            "decision": decision,
        }
    )


def build_slack_blocks(approval: dict[str, Any]) -> list[dict[str, Any]]:
    """Block Kit payload for an approval request with Approve/Reject buttons."""
    savings = (
        f" · est. savings ${approval['estimated_savings']:,.2f}/mo"
        if approval.get("estimated_savings") is not None
        else ""
    )
    meta = f"`{approval.get('action', 'REAP')}`"
    if approval.get("provider"):
        meta += f" · {approval['provider']}"
    if approval.get("resource_id"):
        meta += f" · `{approval['resource_id']}`"
    if approval.get("resource_type"):
        meta += f" · {approval['resource_type']}"

    return [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": f"🛡️ {approval['title']}", "emoji": True},
        },
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"{approval['message']}{savings}\n{meta}"},
        },
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"Requested by {approval.get('requested_by', 'system')} · expires in {APPROVAL_TTL_SECONDS // 60}m · approval `{approval['approval_id'][:8]}`",
                }
            ],
        },
        {
            "type": "actions",
            "block_id": f"reaper_approval_{approval['approval_id']}",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "✅ Approve", "emoji": True},
                    "style": "primary",
                    "action_id": "reaper_approve",
                    "value": _slack_value(approval, "approve"),
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": "❌ Reject", "emoji": True},
                    "style": "danger",
                    "action_id": "reaper_reject",
                    "value": _slack_value(approval, "reject"),
                },
            ],
        },
    ]


def send_slack_approval(webhook_url: str, approval: dict[str, Any]) -> bool:
    """Post an interactive approval message to a Slack incoming webhook."""
    if not webhook_url or "YOUR_WEBHOOK" in webhook_url:
        return False
    payload = {"text": f"🛡️ {approval['title']}", "blocks": build_slack_blocks(approval)}
    try:
        resp = requests.post(webhook_url, json=payload, timeout=10)
        return resp.status_code == 200
    except Exception as exc:
        logger.error(f"Slack approval post failed: {exc}")
        return False


def verify_slack_signature(
    body: bytes, timestamp: str, signature: str, signing_secret: str
) -> bool:
    """Verify Slack's ``X-Slack-Signature`` v0 HMAC scheme."""
    if not signing_secret or not timestamp or not signature:
        return False
    try:
        if abs(time.time() - int(timestamp)) > 300:
            return False
    except ValueError:
        return False
    basestring = f"v0:{timestamp}:{body.decode('utf-8', errors='replace')}"
    digest = hmac.new(signing_secret.encode(), basestring.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"v0={digest}", signature)


# ── Microsoft Teams ──────────────────────────────────────────────────────────


def build_teams_card(approval: dict[str, Any], _callback_url: str) -> dict[str, Any]:
    """Office 365 connector MessageCard with HttpPOST Approve/Reject actions."""
    savings = (
        f" · est. savings ${approval['estimated_savings']:,.2f}/mo"
        if approval.get("estimated_savings") is not None
        else ""
    )
    meta = f"`{approval.get('action', 'REAP')}`"
    if approval.get("provider"):
        meta += f" · {approval['provider']}"
    if approval.get("resource_id"):
        meta += f" · `{approval['resource_id']}`"

    def action(name: str, decision: str) -> dict[str, Any]:
        return {
            "@type": "HttpPOST",
            "name": name,
            "body": json.dumps(
                {
                    "approval_id": approval["approval_id"],
                    "token": approval["token"],
                    "decision": decision,
                }
            ),
            "headers": {"Content-Type": "application/json"},
        }

    return {
        "@type": "MessageCard",
        "@context": "http://schema.org/extensions",
        "themeColor": "0076D7",
        "summary": f"Cloud-Reaper approval: {approval['title']}",
        "sections": [
            {
                "activityTitle": f"🛡️ {approval['title']}",
                "activitySubtitle": f"Cloud-Reaper · {meta}{savings}",
                "text": approval["message"],
                "facts": [
                    {"name": "Action", "value": approval.get("action", "REAP")},
                    {"name": "Expires", "value": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(approval["expires_at"]))},
                ],
            }
        ],
        "potentialAction": [
            action("✅ Approve", "approve"),
            action("❌ Reject", "reject"),
        ],
    }


def send_teams_approval(webhook_url: str, approval: dict[str, Any], callback_url: str) -> bool:
    """Post an actionable MessageCard to a Teams incoming webhook."""
    if not webhook_url or "YOUR_WEBHOOK" in webhook_url:
        return False
    try:
        resp = requests.post(
            webhook_url, json=build_teams_card(approval, callback_url), timeout=10
        )
        return resp.status_code in (200, 202)
    except Exception as exc:
        logger.error(f"Teams approval post failed: {exc}")
        return False
