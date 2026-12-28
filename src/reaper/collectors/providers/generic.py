"""Provider-agnostic cloud collector backed by the Go engine's snapshot.

The Python web tier historically only had ``AzureCollector``.  AWS and GCP
resources are already scanned by the Go engine into the shared SQLite
``resources`` table (``CloudResource`` rows with a ``cost_attributes`` JSON
blob).  ``GoBackedCollector`` exposes the same method surface the web
endpoints call, sourcing inventory and spend from that snapshot so AWS/GCP
accounts return real data instead of ``AZURE_SUBSCRIPTION_ID`` errors.

Methods that require live provider APIs with no Go equivalent yet
(anomaly detection, RI/Savings-Plan advice, orphan analysis, ...) return
empty payloads in the same shape as ``AzureCollector`` so endpoints render
empty states rather than failing.
"""

from __future__ import annotations

import time
from typing import Any

from reaper.utils.error_handler import get_logger

logger = get_logger(__name__)

_CACHE_TTL_SECONDS = 60.0
_resource_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}

# Azure resource_type strings (and Go-side type names) mapped to the
# ResourceCostSummary buckets used by the financial endpoints.
_BUCKET_KEYWORDS = {
    "virtual_machines": ("virtual_machine", "instance", "vm", "ec2", "compute_instance"),
    "storage": ("disk", "storage", "bucket", "snapshot", "volume", "blob"),
    "networking": ("network", "load_balancer", "public_ip", "nat", "firewall", "vpc", "subnet", "route"),
    "databases": ("sql", "database", "rds", "cosmos", "redis", "dynamodb", "spanner", "datastore", "mysql", "postgres"),
}


def _bucket_for(resource_type: str) -> str:
    rt = (resource_type or "").lower()
    for bucket, keywords in _BUCKET_KEYWORDS.items():
        if any(k in rt for k in keywords):
            return bucket
    return "other"


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


class GoBackedCollector:
    """Read-only collector for AWS/GCP backed by the Go engine snapshot."""

    def __init__(self, provider: str):
        self.provider = (provider or "aws").lower()
        self.subscription_id = self._account_id()
        self._resources_cache: list[dict[str, Any]] | None = None
        self._cache_ts = 0.0

    # ── Identity ──────────────────────────────────────────────────────────

    def _account_id(self) -> str:
        try:
            from reaper.services.credential_service import get_credential_service

            creds = get_credential_service().get_credentials(self.provider) or {}
            for key in ("subscription_id", "account_id", "project_id", "tenant_id"):
                if creds.get(key):
                    return str(creds[key])
        except Exception:
            pass
        return f"{self.provider}-account"

    def get_user_name(self) -> str:
        return "Cloud User"

    def get_subscription_name(self) -> str:
        return f"{self.provider.upper()} account ({self.subscription_id[:8]}...)"

    # ── Snapshot access ───────────────────────────────────────────────────

    def _load_resources(self) -> list[dict[str, Any]]:
        """CloudResource rows for this provider, normalized to dicts."""
        now = time.monotonic()
        if self._resources_cache is not None and now - self._cache_ts < _CACHE_TTL_SECONDS:
            return self._resources_cache

        cached = _resource_cache.get(self.provider)
        if cached and now - cached[0] < _CACHE_TTL_SECONDS:
            self._resources_cache = cached[1]
            self._cache_ts = cached[0]
            return cached[1]

        rows: list[dict[str, Any]] = []
        try:
            from reaper.engine.models.resources import CloudResource, SessionLocal

            with SessionLocal() as sess:
                records = (
                    sess.query(CloudResource)
                    .filter(CloudResource.provider == self.provider)
                    .all()
                )
                for cr in records:
                    attrs = dict(cr.cost_attributes or {})
                    attrs.setdefault("id", cr.id)
                    attrs.setdefault("name", attrs.get("name") or cr.id)
                    attrs.setdefault("resource_type", cr.resource_type)
                    attrs.setdefault("type", cr.resource_type)
                    attrs.setdefault("region", cr.region)
                    attrs.setdefault("location", cr.region)
                    attrs["provider"] = self.provider
                    rows.append(attrs)
        except Exception as exc:
            logger.warning(f"GoBackedCollector({self.provider}) snapshot read failed: {exc}")

        _resource_cache[self.provider] = (now, rows)
        self._resources_cache = rows
        self._cache_ts = now
        return rows

    def _monthly_spend(self) -> float:
        return sum(_as_float(r.get("estimated_cost")) for r in self._load_resources())

    # ── Inventory ─────────────────────────────────────────────────────────

    def get_vm_inventory(self) -> list[dict]:
        keywords = ("virtual_machine", "instance", "ec2", "compute_instance", "vm")
        return [
            r
            for r in self._load_resources()
            if any(k in (r.get("resource_type") or "").lower() for k in keywords)
        ]

    def get_resource_groups(self) -> list[str]:
        names = {
            r.get("resource_group") or r.get("rg") or r.get("account") or r.get("project")
            for r in self._load_resources()
        }
        return sorted(n for n in names if n)

    def get_all_resources_via_resource_graph(self, *args, **kwargs) -> list[dict]:
        return self._load_resources()

    def get_resources_by_types_batched(self, resource_types: list[str]) -> dict[str, list[dict]]:
        wanted = {t.lower() for t in resource_types}
        out: dict[str, list[dict]] = {}
        for r in self._load_resources():
            rt = (r.get("resource_type") or "").lower()
            if any(w in rt or rt in w for w in wanted):
                out.setdefault(r.get("resource_type") or "unknown", []).append(r)
        return out

    # ── Cost / budget ─────────────────────────────────────────────────────

    def get_cost_vs_budget(self) -> dict:
        spend = self._monthly_spend()
        burn_rate = spend / 30.0
        return {
            "cumulative_spend": spend,
            "budget_pace": burn_rate,
            "daily_spend": [],
            "burn_rate": burn_rate,
            "forecast": spend,
        }

    def get_cost_vs_budget_chart(self) -> dict:
        return {"labels": [], "cumulative_spend": [], "budget_pace": [], "source": "empty"}

    def get_cost_vs_budget_series(self, monthly_budget: float = 5000.0, resource_group: str | None = None) -> dict:
        return {
            "labels": [],
            "cumulative_spend": [],
            "budget_pace": [],
            "budget_cap": monthly_budget,
        }

    def get_burn_rate_forecast(self, resource_group: str | None = None) -> dict:
        return {
            "projected_total": self._monthly_spend(),
            "daily_history": [],
            "slope": 0.0,
            "confidence": "Low",
        }

    def get_budget_status(self) -> list:
        return []

    def get_finops_dashboard_snapshot(self, monthly_budget: float, resource_group: str | None = None) -> dict:
        return {
            "cost_vs_budget": self.get_cost_vs_budget_series(monthly_budget, resource_group),
            "services": {},
            "families": {},
            "hourly_cpu": {},
        }

    def get_resource_cost_summary(self) -> dict:
        buckets: dict[str, dict[str, Any]] = {
            b: {"count": 0, "total_cost": 0.0, "resources": []}
            for b in ("virtual_machines", "storage", "networking", "databases", "other")
        }
        total = 0.0
        for r in self._load_resources():
            bucket = _bucket_for(str(r.get("resource_type") or ""))
            cost = _as_float(r.get("estimated_cost"))
            total += cost
            b = buckets[bucket]
            b["count"] += 1
            b["total_cost"] = round(b["total_cost"] + cost, 2)
            b["resources"].append(
                {
                    "name": r.get("name"),
                    "cost": cost,
                    "region": r.get("region"),
                    "type": r.get("resource_type"),
                }
            )
        return {**buckets, "total_monthly_cost": round(total, 2)}

    def get_service_bucket_spend(self, resource_group: str | None = None) -> dict:
        return {}

    def get_instance_family_cpu_ram(self, resource_group: str | None = None) -> dict:
        return {}

    def get_hourly_cpu_profile(self, resource_group: str | None = None) -> dict:
        return {}

    # ── Commitments / FinOps recommendations (no Go equivalent yet) ───────

    def get_active_commitments(self) -> list:
        return []

    def get_ri_coverage(self) -> dict:
        return {"overall_coverage": 0.0, "waste_amount": 0.0, "target_coverage": 0.0}

    def get_ri_recommendations(self) -> list:
        return []

    def get_ri_sp_candidates(self) -> list:
        return []

    def get_cold_storage_candidates(self) -> list:
        return []

    def get_modernization_candidates(self) -> list:
        return []

    def get_policy_violations(self) -> list:
        return []

    def get_cost_governance_issues(self) -> list:
        return []

    def get_anomaly_data(self) -> list:
        return []

    def get_virtual_tags(self) -> list:
        return []

    def get_greenops_recommendations(self) -> list:
        return []

    # ── Idle / orphan / zombie analysis (no Go equivalent yet) ───────────

    def get_idle_vms(self, cpu_threshold: float = 5.0) -> list:
        return []

    def get_orphaned_disks(self) -> dict:
        return {"disks": [], "snapshots": []}

    def get_orphaned_network_resources(self) -> dict:
        return {"ips": [], "lbs": []}

    def get_zombie_vms(self) -> list:
        return []

    def get_utilization_report(self) -> list:
        return []

    def get_unassociated_public_ips(self) -> list:
        return []

    def get_idle_load_balancers(self) -> list:
        return []

    def get_idle_app_gateways(self) -> list:
        return []

    def get_empty_app_service_plans(self) -> list:
        return []

    def get_snapshots(self) -> list:
        return []

    def get_recovery_vaults(self) -> list:
        return []

    def get_sql_databases(self) -> list:
        return []

    # ── Metrics / misc ────────────────────────────────────────────────────

    def get_vm_metrics(self, resource_id: str) -> dict:
        return {}

    def get_vm_metric_latest(self, *args, **kwargs) -> dict:
        return {}

    def get_live_subscription_cpu_average(self, max_vms: int = 6) -> float | None:
        return None

    def get_go_scan_results(self) -> dict:
        return {}

    def get_live_prices(self) -> list:
        return []

    def fast_scan(self) -> dict:
        return {}

    def get_arbitrage_data(self, sku: str, regions: list[str]) -> dict:
        return {"error": f"Arbitrage not supported for provider '{self.provider}'"}

    def fetch_regional_prices(self, sku_id: str, region_name: str) -> list:
        return []

    def estimate_resource_cost(self, resource_type: str, sku: str, region: str) -> float:
        return 0.0

    def execute_reap(self, resource_id: str, resource_type: str = "") -> dict:
        console_hints = {
            "aws": "AWS Console → EC2 → Instances / EBS → select resource → Terminate/Release",
            "gcp": "GCP Console → Compute Engine → VM instances / Disks → select resource → Delete",
        }
        hint = console_hints.get(self.provider, "cloud provider console")
        return {
            "success": False,
            "executed": False,
            "manual_action_required": True,
            "provider": self.provider,
            "resource_id": resource_id,
            "resource_type": resource_type,
            "error": f"Automated reaping is not yet supported for provider '{self.provider}'",
            "guidance": (
                f"Approval recorded. To complete this action manually: {hint}. "
                "Cloud-Reaper audits the decision via ActionLog."
            ),
        }


def get_cloud_collector(provider: str | None = None):
    """Return a collector for the requested (or active) cloud provider.

    Azure keeps using the live ``AzureCollector``.  AWS/GCP use the
    Go-engine-backed snapshot adapter.
    """
    if provider is None:
        try:
            from reaper.services.credential_service import get_credential_service

            provider = get_credential_service().get_active_provider()
        except Exception:
            provider = None
    provider = (provider or "azure").lower()

    if provider == "azure":
        from reaper.collectors.providers.azure_collector import get_azure_collector

        return get_azure_collector()

    return GoBackedCollector(provider)
