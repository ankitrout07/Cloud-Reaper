"""Dynamic Grafana dashboard generation from live Cloud-Reaper inventory.

Builds on the static ``grafana/dashboards/cloud-reaper.json`` asset: discovers
the providers present in the resource snapshot (``resources`` table) and
``cloud_connections``, then appends a per-provider section whose panels are
filtered to that provider's ``cloud_reaper_savings`` series.  Providers can
also be restricted explicitly via ``provider_filter``.
"""

from __future__ import annotations

import copy
import json
import time
from pathlib import Path
from typing import Any

_DASHBOARD_REL = Path("grafana") / "dashboards" / "cloud-reaper.json"
_STATIC_UID = "cloud-reaper-finops"
_DYNAMIC_UID = "cloud-reaper-finops-dynamic"


def _dashboard_asset_path() -> Path | None:
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / _DASHBOARD_REL
        if candidate.is_file():
            return candidate
    return None


def _load_static_dashboard() -> dict[str, Any]:
    path = _dashboard_asset_path()
    if path is None:
        raise FileNotFoundError(
            f"Grafana dashboard asset not found ({_DASHBOARD_REL.as_posix()})"
        )
    with path.open() as f:
        return json.load(f)


def discover_providers() -> list[str]:
    """Return sorted provider names seen in connections and the resource snapshot."""
    providers: set[str] = set()

    try:
        from reaper.engine.models.resources import CloudConnection, CloudResource, SessionLocal

        with SessionLocal() as sess:
            for row in sess.query(CloudConnection.provider_type).all():
                if row[0] and row[0].lower() != "k8s":
                    providers.add(row[0].lower())
            for row in sess.query(CloudResource.provider).distinct().all():
                if row[0]:
                    providers.add(row[0].lower())
    except Exception:
        # DB unavailable (e.g. fresh install) — fall back to env detection.
        import os

        if os.getenv("AZURE_SUBSCRIPTION_ID"):
            providers.add("azure")
        if os.getenv("AWS_DEFAULT_REGION") or os.getenv("AWS_ACCESS_KEY_ID"):
            providers.add("aws")
        if os.getenv("GOOGLE_CLOUD_PROJECT"):
            providers.add("gcp")

    return sorted(providers)


def _provider_inventory_stats(provider: str) -> dict[str, Any]:
    """Resource count + estimated monthly spend for a provider from the snapshot."""
    stats = {"resources": 0, "monthly_cost": 0.0}
    try:
        from reaper.engine.models.resources import CloudResource, SessionLocal

        with SessionLocal() as sess:
            rows = (
                sess.query(CloudResource)
                .filter(CloudResource.provider == provider)
                .all()
            )
        stats["resources"] = len(rows)
        stats["monthly_cost"] = round(
            sum(float((r.cost_attributes or {}).get("estimated_cost") or 0.0) for r in rows), 2
        )
    except Exception:
        pass
    return stats


def _provider_panels(provider: str, start_y: int, start_id: int) -> list[dict[str, Any]]:
    """Build the panel set for a single provider section."""
    stats = _provider_inventory_stats(provider)
    expr_base = f'cloud_reaper_savings{{job=~"$job", provider="{provider}"}}'
    ds = {"type": "prometheus", "uid": "${DS_PROMETHEUS}"}

    row = {
        "collapsed": False,
        "gridPos": {"h": 1, "w": 24, "x": 0, "y": start_y},
        "id": start_id,
        "panels": [],
        "title": f"☁️ {provider.upper()} — {stats['resources']} resources · ~${stats['monthly_cost']:,.2f}/mo (snapshot)",
        "type": "row",
    }

    stat = {
        "datasource": ds,
        "fieldConfig": {
            "defaults": {
                "color": {"mode": "thresholds"},
                "decimals": 2,
                "mappings": [],
                "thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}]},
                "unit": "currencyUSD",
            },
            "overrides": [],
        },
        "gridPos": {"h": 8, "w": 6, "x": 0, "y": start_y + 1},
        "id": start_id + 1,
        "options": {
            "colorMode": "value",
            "graphMode": "area",
            "justifyMode": "auto",
            "orientation": "auto",
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "showPercentChange": False,
            "textMode": "auto",
            "wideLayout": True,
        },
        "targets": [
            {
                "datasource": ds,
                "expr": f"sum({expr_base})",
                "instant": True,
                "legendFormat": f"{provider} savings",
                "refId": "A",
            }
        ],
        "title": f"{provider.upper()} Captured Savings",
        "type": "stat",
    }

    ts = {
        "datasource": ds,
        "fieldConfig": {
            "defaults": {
                "color": {"mode": "palette-classic"},
                "custom": {
                    "axisBorderShow": False,
                    "axisCenteredZero": False,
                    "axisColorMode": "text",
                    "axisLabel": "",
                    "axisPlacement": "auto",
                    "barAlignment": 0,
                    "drawStyle": "line",
                    "fillOpacity": 15,
                    "gradientMode": "none",
                    "hideFrom": {"legend": False, "tooltip": False, "viz": False},
                    "insertNulls": False,
                    "lineInterpolation": "linear",
                    "lineWidth": 2,
                    "pointSize": 5,
                    "scaleDistribution": {"type": "linear"},
                    "showPoints": "never",
                    "spanNulls": False,
                    "stacking": {"group": "A", "mode": "normal"},
                    "thresholdsStyle": {"mode": "off"},
                },
                "decimals": 2,
                "mappings": [],
                "thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}]},
                "unit": "currencyUSD",
            },
            "overrides": [],
        },
        "gridPos": {"h": 8, "w": 12, "x": 6, "y": start_y + 1},
        "id": start_id + 2,
        "options": {
            "legend": {"calcs": ["lastNotNull", "max"], "displayMode": "list", "placement": "bottom", "showLegend": True},
            "tooltip": {"mode": "multi", "sort": "desc"},
        },
        "targets": [
            {
                "datasource": ds,
                "expr": f"sum by (action_type) ({expr_base})",
                "legendFormat": "{{action_type}}",
                "refId": "A",
            }
        ],
        "title": f"{provider.upper()} Savings by Action",
        "type": "timeseries",
    }

    table = {
        "datasource": ds,
        "fieldConfig": {
            "defaults": {
                "color": {"mode": "thresholds"},
                "custom": {"align": "auto", "cellOptions": {"type": "auto"}, "inspect": False},
                "decimals": 2,
                "mappings": [],
                "thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}]},
                "unit": "currencyUSD",
            },
            "overrides": [],
        },
        "gridPos": {"h": 8, "w": 6, "x": 18, "y": start_y + 1},
        "id": start_id + 3,
        "options": {
            "cellHeight": "sm",
            "footer": {"countRows": False, "fields": "", "reducer": ["sum"], "show": False},
            "showHeader": True,
            "sortBy": [],
        },
        "targets": [
            {
                "datasource": ds,
                "expr": f'topk(5, sum by (resource_id) ({expr_base}))',
                "format": "table",
                "instant": True,
                "legendFormat": "",
                "refId": "A",
            }
        ],
        "title": f"Top {provider.upper()} Savings Resources",
        "type": "table",
    }

    return [row, stat, ts, table]


def generate_dashboard(provider_filter: str | list[str] | None = None) -> dict[str, Any]:
    """Return a Grafana dashboard JSON extended with per-provider sections.

    Args:
        provider_filter: Optional provider name or comma-separated list to
            restrict the generated sections (e.g. ``"azure"`` or ``"aws,gcp"``).
    """
    if isinstance(provider_filter, str):
        wanted = {p.strip().lower() for p in provider_filter.split(",") if p.strip()}
    elif provider_filter:
        wanted = {p.lower() for p in provider_filter}
    else:
        wanted = set()

    providers = discover_providers()
    if wanted:
        providers = [p for p in providers if p in wanted]

    dashboard = _load_static_dashboard()
    dashboard = copy.deepcopy(dashboard)
    dashboard["uid"] = _DYNAMIC_UID
    dashboard["title"] = "Cloud-Reaper FinOps — Dynamic"
    dashboard["id"] = None
    dashboard["version"] = int(time.time())

    # Add a provider picker ahead of the job variable so users can slice the
    # overview panels (which remain provider-agnostic) by provider.
    provider_var = {
        "current": {"selected": True, "text": ["All"], "value": ["$__all"]},
        "datasource": {"type": "prometheus", "uid": "${DS_PROMETHEUS}"},
        "definition": "label_values(cloud_reaper_savings, provider)",
        "hide": 0,
        "includeAll": True,
        "label": "Provider",
        "multi": True,
        "name": "provider",
        "options": [],
        "query": {
            "query": "label_values(cloud_reaper_savings, provider)",
            "refId": "PrometheusVariableQueryEditor-ProviderQuery",
        },
        "refresh": 2,
        "regex": "",
        "skipUrlSync": False,
        "sort": 1,
        "type": "query",
    }
    templating = dashboard.setdefault("templating", {}).setdefault("list", [])
    templating.insert(0, provider_var)

    if not providers:
        return dashboard

    # Append per-provider sections below the static panels.
    max_y = max(
        (p.get("gridPos", {}).get("y", 0) + p.get("gridPos", {}).get("h", 0) for p in dashboard["panels"]),
        default=0,
    )
    next_id = max((p.get("id", 0) for p in dashboard["panels"]), default=0) + 1
    y = max_y + 1

    for provider in providers:
        section = _provider_panels(provider, y, next_id)
        dashboard["panels"].extend(section)
        y += 9  # row (1) + panel height (8)
        next_id += 4

    return dashboard
