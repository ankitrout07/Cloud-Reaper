# src/reaper/web/metrics_router.py
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse

from reaper.engine.models.resources import CloudResource, Resource, SessionLocal
from reaper.engine.notifications.notifier import (
    send_discord_alert,
    send_slack_alert,
    send_teams_alert,
)
from reaper.engine.telemetry.metrics_analyzer import FinOpsTelemetryAnalyzer

telemetry_router = APIRouter()
# Points to internal standard Prometheus routing endpoints
analyzer = FinOpsTelemetryAnalyzer(
    prometheus_url=os.getenv("PROMETHEUS_URL", "http://localhost:9090")
)

_DASHBOARD_REL_PATH = Path("grafana") / "dashboards" / "cloud-reaper.json"


def _grafana_dashboard_path() -> Path | None:
    """Locate the bundled Grafana dashboard JSON.

    Walks up from this module looking for ``grafana/dashboards/cloud-reaper.json``
    so the asset resolves both in a source checkout (repo root) and inside the
    Docker image (``/app``), where ``grafana/`` is copied next to ``src/``.
    """
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / _DASHBOARD_REL_PATH
        if candidate.is_file():
            return candidate
    return None


@telemetry_router.get("/api/v1/finops/grafana-dashboard")
async def get_grafana_dashboard():
    """Serve the ready-made Grafana dashboard JSON for import into Grafana."""
    path = _grafana_dashboard_path()
    if path is None:
        return JSONResponse(
            status_code=404,
            content={
                "status": "error",
                "message": "Grafana dashboard asset not found (grafana/dashboards/cloud-reaper.json).",
            },
        )
    return FileResponse(
        path,
        media_type="application/json",
        filename="cloud-reaper-grafana-dashboard.json",
    )


@telemetry_router.get("/api/v1/finops/grafana-dashboard/dynamic")
async def get_dynamic_grafana_dashboard(provider: str | None = None):
    """Serve a Grafana dashboard JSON extended with per-provider sections
    discovered from the live resource snapshot. ``?provider=azure,aws`` can
    restrict which provider sections are generated."""
    from reaper.engine.telemetry.grafana_dashboard import generate_dashboard

    try:
        dashboard = await asyncio.to_thread(generate_dashboard, provider)
    except FileNotFoundError as e:
        return JSONResponse(status_code=404, content={"status": "error", "message": str(e)})
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": f"Dashboard generation failed: {e!s}"},
        )
    return JSONResponse(content=dashboard)


@telemetry_router.post("/api/v1/finops/telemetry-insights")
async def get_telemetry_driven_insights():
    # Offload blocking SQLAlchemy query to thread pool
    def _fetch_inventory():
        db = SessionLocal()
        try:
            cloud_rows = db.query(CloudResource).all()
            if cloud_rows:
                items = []
                for cr in cloud_rows:
                    attrs = cr.cost_attributes or {}
                    if attrs.get("dismissed"):
                        continue
                    tags = attrs.get("tags") or {}
                    items.append(
                        {
                            "resource_id": cr.id,
                            "private_ip": attrs.get("private_ip") or tags.get("private_ip") or "",
                            "sku_size": attrs.get("sku") or tags.get("sku_size") or cr.resource_type or "Unknown",
                            "monthly_cost": float(attrs.get("monthly_cost") or tags.get("monthly_cost") or 0.0),
                        }
                    )
                return items
            resources = db.query(Resource).filter(Resource.active).all()
            return [
                {
                    "resource_id": r.id,
                    "private_ip": (r.tags or {}).get("private_ip") or "",
                    "sku_size": (r.tags or {}).get("sku_size") or r.type or "Unknown",
                    "monthly_cost": float((r.tags or {}).get("monthly_cost", 0.0)),
                }
                for r in resources
            ]
        finally:
            db.close()

    try:
        db_inventory = await asyncio.to_thread(_fetch_inventory)
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": f"Database fetch failure: {e!s}"},
        )

    try:
        actionable_insights = analyzer.analyze_compute_waste_index(db_inventory)
        return {
            "status": "success",
            "telemetry_source": "Prometheus v1 Engine",
            "recommendations": actionable_insights,
        }
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": f"Telemetry parsing failure: {e!s}"},
        )


@telemetry_router.post("/api/v1/finops/test-webhook")
async def test_alert_webhook(payload: dict[str, Any] | None = None):
    data = payload or {}
    platform = str(data.get("platform", "")).strip().lower()
    webhook_url = str(data.get("webhook_url", "")).strip()

    if not webhook_url:
        if data.get("discord_webhook_url"):
            platform = platform or "discord"
            webhook_url = str(data.get("discord_webhook_url", "")).strip()
        elif data.get("slack_webhook_url"):
            platform = platform or "slack"
            webhook_url = str(data.get("slack_webhook_url", "")).strip()
        elif data.get("teams_webhook_url"):
            platform = platform or "teams"
            webhook_url = str(data.get("teams_webhook_url", "")).strip()
        else:
            from reaper.web.app_async import settings_state

            slack_url = str(settings_state.get("slack_webhook_url") or os.getenv("SLACK_WEBHOOK_URL", "")).strip()
            discord_url = str(settings_state.get("discord_webhook_url") or os.getenv("DISCORD_WEBHOOK_URL", "")).strip()
            teams_url = str(settings_state.get("teams_webhook_url") or os.getenv("TEAMS_WEBHOOK_URL", "")).strip()
            if slack_url:
                platform = platform or "slack"
                webhook_url = slack_url
            elif discord_url:
                platform = platform or "discord"
                webhook_url = discord_url
            elif teams_url:
                platform = platform or "teams"
                webhook_url = teams_url

    if not webhook_url:
        return JSONResponse(
            status_code=400,
            content={"status": "error", "message": "Webhook URL is required"},
        )

    # Standard security validation
    if not webhook_url.startswith("http://") and not webhook_url.startswith("https://"):
        return JSONResponse(
            status_code=400,
            content={"status": "error", "message": "Invalid webhook URL format"},
        )

    try:
        success = False
        if platform == "discord" or "discord.com" in webhook_url:
            # async_mode=False so the test actually verifies delivery
            success = await asyncio.to_thread(
                send_discord_alert,
                title="🔔 Cloud-Reaper Webhook Active",
                message="Your Discord notification channel has been successfully verified!",
                color=0x00F3FF,
                webhook_url=webhook_url,
                async_mode=False,
            )
        elif platform == "slack" or "slack.com" in webhook_url:
            success = await asyncio.to_thread(
                send_slack_alert,
                message="🔔 *Cloud-Reaper Webhook Active*\nYour Slack notification channel has been successfully verified!",
                webhook_url=webhook_url,
                async_mode=False,
            )
        elif platform == "teams" or "webhook.office.com" in webhook_url or "outlook.office.com" in webhook_url:
            success = await asyncio.to_thread(
                send_teams_alert,
                title="Cloud-Reaper Webhook Active",
                message="Your Teams notification channel has been successfully verified!",
                webhook_url=webhook_url,
                async_mode=False,
            )
        else:
            return JSONResponse(
                status_code=400,
                content={
                    "status": "error",
                    "message": "Unrecognized or unsupported webhook platform",
                },
            )

        if success:
            return {"status": "success", "message": "Test notification sent successfully!"}

        return JSONResponse(
            status_code=400,
            content={
                "status": "error",
                "message": "Test notification failed. Please verify the URL.",
            },
        )
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": f"Alert dispatch failure: {e!s}"},
        )
