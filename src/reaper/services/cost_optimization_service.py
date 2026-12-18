from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from reaper.collectors.providers.azure_collector import get_azure_collector
from reaper.engine.core.calculator import CostCalculator
from reaper.engine.core.cost_optimizer import ComprehensiveCostOptimizer, ResourceMetrics
from reaper.engine.models.resources import CloudResource, SessionLocal
from reaper.utils.error_handler import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class _ServiceSpec:
    """Declarative mapping from an AzureCollector list method to optimizer inputs."""

    method: str
    category: str
    sku_keys: tuple[str, ...]
    default_sku: str
    metrics: ResourceMetrics
    append_resource: bool = True
    multiply_node_count: bool = False


_AZURE_SERVICE_SPECS: tuple[_ServiceSpec, ...] = (
    _ServiceSpec(
        method="get_idle_vms",
        category="compute",
        sku_keys=("sku", "size"),
        default_sku="Standard_D2s_v3",
        metrics=ResourceMetrics(
            cpu_utilization=5,
            memory_utilization=20,
            disk_utilization=50,
            network_in_mbps=0.1,
            network_out_mbps=0.1,
            iops=10,
            latency_ms=0,
            error_rate=0,
            uptime_percentage=95,
            peak_cpu_utilization=10,
            peak_memory_utilization=30,
        ),
        append_resource=False,
    ),
    _ServiceSpec(
        method="get_storage_accounts",
        category="storage",
        sku_keys=("sku",),
        default_sku="Standard_LRS",
        metrics=ResourceMetrics(
            cpu_utilization=0,
            memory_utilization=0,
            disk_utilization=50,
            network_in_mbps=1.0,
            network_out_mbps=1.0,
            iops=100,
            latency_ms=10,
            error_rate=0,
            uptime_percentage=99.9,
            peak_cpu_utilization=0,
            peak_memory_utilization=0,
        ),
    ),
    _ServiceSpec(
        method="get_aks_clusters",
        category="container",
        sku_keys=("sku",),
        default_sku="Free",
        metrics=ResourceMetrics(
            cpu_utilization=40,
            memory_utilization=50,
            disk_utilization=60,
            network_in_mbps=5.0,
            network_out_mbps=5.0,
            iops=500,
            latency_ms=5,
            error_rate=0,
            uptime_percentage=99.9,
            peak_cpu_utilization=70,
            peak_memory_utilization=80,
        ),
        multiply_node_count=True,
    ),
    _ServiceSpec(
        method="get_container_instances",
        category="container",
        sku_keys=(),
        default_sku="Standard",
        metrics=ResourceMetrics(
            cpu_utilization=30,
            memory_utilization=40,
            disk_utilization=20,
            network_in_mbps=0.5,
            network_out_mbps=0.5,
            iops=50,
            latency_ms=10,
            error_rate=0,
            uptime_percentage=95,
            peak_cpu_utilization=50,
            peak_memory_utilization=60,
        ),
    ),
    _ServiceSpec(
        method="get_function_apps",
        category="compute",
        sku_keys=(),
        default_sku="Consumption",
        metrics=ResourceMetrics(
            cpu_utilization=25,
            memory_utilization=35,
            disk_utilization=15,
            network_in_mbps=0.2,
            network_out_mbps=0.2,
            iops=20,
            latency_ms=50,
            error_rate=0,
            uptime_percentage=99,
            peak_cpu_utilization=45,
            peak_memory_utilization=55,
        ),
    ),
    _ServiceSpec(
        method="get_key_vaults",
        category="database",
        sku_keys=(),
        default_sku="Standard",
        metrics=ResourceMetrics(
            cpu_utilization=10,
            memory_utilization=20,
            disk_utilization=10,
            network_in_mbps=0.1,
            network_out_mbps=0.1,
            iops=10,
            latency_ms=5,
            error_rate=0,
            uptime_percentage=99.99,
            peak_cpu_utilization=20,
            peak_memory_utilization=30,
        ),
    ),
    _ServiceSpec(
        method="get_redis_caches",
        category="database",
        sku_keys=("sku_name",),
        default_sku="Basic",
        metrics=ResourceMetrics(
            cpu_utilization=45,
            memory_utilization=65,
            disk_utilization=30,
            network_in_mbps=2.0,
            network_out_mbps=2.0,
            iops=1000,
            latency_ms=1,
            error_rate=0,
            uptime_percentage=99.9,
            peak_cpu_utilization=75,
            peak_memory_utilization=85,
        ),
    ),
    _ServiceSpec(
        method="get_cosmos_db_accounts",
        category="database",
        sku_keys=(),
        default_sku="Standard",
        metrics=ResourceMetrics(
            cpu_utilization=35,
            memory_utilization=45,
            disk_utilization=40,
            network_in_mbps=1.5,
            network_out_mbps=1.5,
            iops=500,
            latency_ms=5,
            error_rate=0,
            uptime_percentage=99.99,
            peak_cpu_utilization=60,
            peak_memory_utilization=70,
        ),
    ),
    _ServiceSpec(
        method="get_data_factories",
        category="compute",
        sku_keys=(),
        default_sku="Standard",
        metrics=ResourceMetrics(
            cpu_utilization=20,
            memory_utilization=30,
            disk_utilization=25,
            network_in_mbps=1.0,
            network_out_mbps=1.0,
            iops=100,
            latency_ms=20,
            error_rate=0,
            uptime_percentage=95,
            peak_cpu_utilization=40,
            peak_memory_utilization=50,
        ),
    ),
    _ServiceSpec(
        method="get_logic_apps",
        category="compute",
        sku_keys=("sku",),
        default_sku="Consumption",
        metrics=ResourceMetrics(
            cpu_utilization=15,
            memory_utilization=25,
            disk_utilization=10,
            network_in_mbps=0.1,
            network_out_mbps=0.1,
            iops=10,
            latency_ms=100,
            error_rate=0,
            uptime_percentage=99,
            peak_cpu_utilization=30,
            peak_memory_utilization=40,
        ),
    ),
    _ServiceSpec(
        method="get_event_hubs",
        category="network",
        sku_keys=("sku_name",),
        default_sku="Basic",
        metrics=ResourceMetrics(
            cpu_utilization=30,
            memory_utilization=40,
            disk_utilization=20,
            network_in_mbps=5.0,
            network_out_mbps=5.0,
            iops=1000,
            latency_ms=2,
            error_rate=0,
            uptime_percentage=99.9,
            peak_cpu_utilization=50,
            peak_memory_utilization=60,
        ),
    ),
    _ServiceSpec(
        method="get_service_bus_namespaces",
        category="network",
        sku_keys=("sku_name",),
        default_sku="Basic",
        metrics=ResourceMetrics(
            cpu_utilization=25,
            memory_utilization=35,
            disk_utilization=15,
            network_in_mbps=2.0,
            network_out_mbps=2.0,
            iops=500,
            latency_ms=5,
            error_rate=0,
            uptime_percentage=99.9,
            peak_cpu_utilization=45,
            peak_memory_utilization=55,
        ),
    ),
    _ServiceSpec(
        method="get_iot_hubs",
        category="network",
        sku_keys=("sku_name",),
        default_sku="F1",
        metrics=ResourceMetrics(
            cpu_utilization=20,
            memory_utilization=30,
            disk_utilization=15,
            network_in_mbps=1.0,
            network_out_mbps=1.0,
            iops=200,
            latency_ms=10,
            error_rate=0,
            uptime_percentage=99.9,
            peak_cpu_utilization=40,
            peak_memory_utilization=50,
        ),
    ),
    _ServiceSpec(
        method="get_cognitive_services",
        category="compute",
        sku_keys=("sku_name",),
        default_sku="S0",
        metrics=ResourceMetrics(
            cpu_utilization=35,
            memory_utilization=45,
            disk_utilization=20,
            network_in_mbps=1.0,
            network_out_mbps=1.0,
            iops=100,
            latency_ms=20,
            error_rate=0,
            uptime_percentage=99.9,
            peak_cpu_utilization=60,
            peak_memory_utilization=70,
        ),
    ),
    _ServiceSpec(
        method="get_application_insights",
        category="network",
        sku_keys=(),
        default_sku="Standard",
        metrics=ResourceMetrics(
            cpu_utilization=15,
            memory_utilization=25,
            disk_utilization=30,
            network_in_mbps=0.5,
            network_out_mbps=0.5,
            iops=50,
            latency_ms=10,
            error_rate=0,
            uptime_percentage=99.9,
            peak_cpu_utilization=30,
            peak_memory_utilization=40,
        ),
    ),
    _ServiceSpec(
        method="get_cdn_profiles",
        category="network",
        sku_keys=("sku_name",),
        default_sku="Standard_Microsoft",
        metrics=ResourceMetrics(
            cpu_utilization=20,
            memory_utilization=30,
            disk_utilization=10,
            network_in_mbps=10.0,
            network_out_mbps=10.0,
            iops=100,
            latency_ms=5,
            error_rate=0,
            uptime_percentage=99.99,
            peak_cpu_utilization=40,
            peak_memory_utilization=50,
        ),
    ),
    _ServiceSpec(
        method="get_api_management_instances",
        category="network",
        sku_keys=("sku_name",),
        default_sku="Developer",
        metrics=ResourceMetrics(
            cpu_utilization=35,
            memory_utilization=45,
            disk_utilization=30,
            network_in_mbps=3.0,
            network_out_mbps=3.0,
            iops=200,
            latency_ms=10,
            error_rate=0,
            uptime_percentage=99.9,
            peak_cpu_utilization=60,
            peak_memory_utilization=70,
        ),
    ),
)

_TYPE_TO_CATEGORY: dict[str, str] = {
    "virtual_machines": "compute",
    "compute": "compute",
    "ec2": "compute",
    "disks": "storage",
    "snapshots": "storage",
    "storage": "storage",
    "s3": "storage",
    "ebs": "storage",
    "databases": "database",
    "database": "database",
    "sql": "database",
    "rds": "database",
    "aks": "container",
    "kubernetes": "container",
    "container": "container",
    "network": "network",
    "public_ips": "network",
    "load_balancers": "network",
}


class CostOptimizationService:
    """Orchestrates comprehensive cost optimization analysis across live and snapshot inventories."""

    def __init__(
        self,
        optimizer: ComprehensiveCostOptimizer | None = None,
        calculator: CostCalculator | None = None,
    ):
        self.optimizer = optimizer or ComprehensiveCostOptimizer()
        self.calculator = calculator or CostCalculator()

    def _resolve_sku(self, item: dict[str, Any], keys: tuple[str, ...], default: str) -> str:
        for key in keys:
            val = item.get(key)
            if val:
                return str(val)
        return default

    def _analyze_azure_live(self, provider: str) -> list[dict[str, Any]]:
        """Run live Azure collector discovery and populate self.optimizer.recommendations."""
        collector = get_azure_collector()
        resources: list[dict[str, Any]] = []

        # 1. VMs with per-VM telemetry
        try:
            vms = collector.get_vm_inventory()

            def _analyze_vm(vm: dict[str, Any]):
                vm_id = vm.get("id") or ""
                if not vm_id and vm.get("name"):
                    vm_id = (
                        f"/subscriptions/{collector.subscription_id}/resourceGroups/"
                        f"{vm.get('rg', 'unknown')}/providers/Microsoft.Compute/virtualMachines/{vm['name']}"
                    )
                vm_metrics = collector.get_vm_metrics(vm_id)
                metrics = ResourceMetrics(
                    cpu_utilization=vm_metrics.get("cpu_percent", {}).get("average", 50),
                    memory_utilization=vm_metrics.get("memory_percent", {}).get("average", 50),
                    disk_utilization=vm_metrics.get("disk_percent", {}).get("average", 50),
                    network_in_mbps=vm_metrics.get("network_in_mbps", 0),
                    network_out_mbps=vm_metrics.get("network_out_mbps", 0),
                    iops=vm_metrics.get("iops", 0),
                    latency_ms=vm_metrics.get("latency_ms", 0),
                    error_rate=vm_metrics.get("error_rate", 0),
                    uptime_percentage=vm_metrics.get("uptime_percentage", 99),
                    peak_cpu_utilization=vm_metrics.get("cpu_percent", {}).get("max", 70),
                    peak_memory_utilization=vm_metrics.get("memory_percent", {}).get("max", 70),
                )
                current_sku = vm.get("size") or vm.get("sku") or "Standard_D2s_v3"
                current_cost = self.calculator.calculate_monthly_cost(provider, "compute", current_sku)
                resource_data = {
                    "id": vm_id,
                    "name": vm.get("name", ""),
                    "type": "compute",
                    "provider": provider,
                    "sku": current_sku,
                    "region": vm.get("location", ""),
                    "tags": vm.get("tags", {}),
                }
                recs = self.optimizer.analyze_resource(resource_data, metrics, current_cost)
                return recs, {
                    "id": vm_id,
                    "name": vm.get("name", ""),
                    "type": "compute",
                    "current_cost": current_cost,
                    "metrics": vm_metrics,
                }

            with ThreadPoolExecutor(max_workers=8) as pool:
                for recs, resource in pool.map(_analyze_vm, vms):
                    self.optimizer.recommendations.extend(recs)
                    resources.append(resource)
        except Exception as exc:
            logger.warning("Error analyzing VMs: %s", exc)

        # 2. Orphaned disks
        try:
            orphaned_disks = collector.get_orphaned_disks()
            disk_metrics = ResourceMetrics(
                cpu_utilization=0,
                memory_utilization=0,
                disk_utilization=0,
                network_in_mbps=0,
                network_out_mbps=0,
                iops=0,
                latency_ms=0,
                error_rate=0,
                uptime_percentage=100,
                peak_cpu_utilization=0,
                peak_memory_utilization=0,
            )
            for disk in orphaned_disks.get("disks", []):
                current_sku = disk.get("tier", "premium_ssd")
                current_cost = self.calculator.calculate_monthly_cost(provider, "storage", current_sku)
                resource_data = {
                    "id": disk.get("id", ""),
                    "name": disk.get("name", ""),
                    "type": "storage",
                    "provider": provider,
                    "sku": current_sku,
                    "region": disk.get("location", ""),
                    "tags": disk.get("tags", {}),
                }
                self.optimizer.recommendations.extend(
                    self.optimizer.analyze_resource(resource_data, disk_metrics, current_cost)
                )
                resources.append(
                    {
                        "id": disk.get("id", ""),
                        "name": disk.get("name", ""),
                        "type": "storage",
                        "current_cost": current_cost,
                        "metrics": {},
                    }
                )
        except Exception as exc:
            logger.warning("Error analyzing storage: %s", exc)

        # 3. Remaining Azure service specs
        for spec in _AZURE_SERVICE_SPECS:
            try:
                getter = getattr(collector, spec.method)
                items = getter(cpu_threshold=5.0) if spec.method == "get_idle_vms" else getter()
                for item in items or []:
                    current_sku = self._resolve_sku(item, spec.sku_keys, spec.default_sku)
                    current_cost = self.calculator.calculate_monthly_cost(
                        provider, spec.category, current_sku
                    )
                    if spec.multiply_node_count:
                        current_cost *= item.get("node_count", 1)
                    resource_data = {
                        "id": item.get("id", ""),
                        "name": item.get("name", ""),
                        "type": spec.category,
                        "provider": provider,
                        "sku": current_sku,
                        "region": item.get("location", ""),
                        "tags": item.get("tags", {}),
                    }
                    self.optimizer.recommendations.extend(
                        self.optimizer.analyze_resource(resource_data, spec.metrics, current_cost)
                    )
                    if spec.append_resource:
                        resources.append(
                            {
                                "id": item.get("id", ""),
                                "name": item.get("name", ""),
                                "type": spec.category,
                                "current_cost": current_cost,
                                "metrics": {},
                            }
                        )
            except Exception as exc:
                logger.warning("Error analyzing %s: %s", spec.method, exc)

        return resources

    def _analyze_snapshot(self, provider: str | None) -> list[dict[str, Any]]:
        """Analyze resources persisted in the local SQLite/PostgreSQL snapshot."""
        db = SessionLocal()
        try:
            query = db.query(CloudResource)
            if provider and provider != "all":
                query = query.filter(CloudResource.provider == provider)
            rows = query.all()
        finally:
            db.close()

        resources: list[dict[str, Any]] = []
        for row in rows:
            attrs = row.cost_attributes or {}
            category = _TYPE_TO_CATEGORY.get(
                (row.resource_type or "").lower(),
                _TYPE_TO_CATEGORY.get(str(attrs.get("category", "")).lower(), "compute"),
            )
            status = str(attrs.get("status", "")).lower()
            avg_cpu = float(attrs.get("cpu_utilization", attrs.get("usage", 5.0 if status == "idle" else 45.0)))
            avg_mem = float(attrs.get("memory_utilization", 20.0 if status == "idle" else 50.0))
            disk_util = 0.0 if status in {"orphaned", "unassociated", "empty"} else float(
                attrs.get("disk_utilization", 40.0)
            )
            metrics = ResourceMetrics(
                cpu_utilization=avg_cpu,
                memory_utilization=avg_mem,
                disk_utilization=disk_util,
                network_in_mbps=float(attrs.get("network_in_mbps", 0.5)),
                network_out_mbps=float(attrs.get("network_out_mbps", 0.5)),
                iops=float(attrs.get("iops", 0.0 if disk_util == 0 else 100.0)),
                latency_ms=float(attrs.get("latency_ms", 5.0)),
                error_rate=float(attrs.get("error_rate", 0.0)),
                uptime_percentage=float(attrs.get("uptime_percentage", 99.0)),
                peak_cpu_utilization=float(attrs.get("peak_cpu_utilization", max(avg_cpu * 1.4, avg_cpu))),
                peak_memory_utilization=float(attrs.get("peak_memory_utilization", max(avg_mem * 1.3, avg_mem))),
            )
            current_sku = str(attrs.get("sku") or attrs.get("size") or "Standard_D2s_v3")
            prov = (row.provider or provider or "azure").lower()
            current_cost = float(
                attrs.get("estimated_cost")
                or self.calculator.calculate_monthly_cost(prov, category, current_sku)
            )
            resource_data = {
                "id": row.id,
                "name": str(attrs.get("name") or row.id),
                "type": category,
                "provider": prov,
                "sku": current_sku,
                "region": row.region,
                "tags": attrs.get("tags", {}),
            }
            self.optimizer.recommendations.extend(
                self.optimizer.analyze_resource(resource_data, metrics, current_cost)
            )
            resources.append(
                {
                    "id": row.id,
                    "name": resource_data["name"],
                    "type": category,
                    "provider": prov,
                    "current_cost": current_cost,
                    "metrics": {"cpu_utilization": avg_cpu, "memory_utilization": avg_mem},
                }
            )
        return resources

    async def analyze_cost_optimization(self, request: Request):
        """Comprehensive cost optimization analysis across live Azure or multi-cloud DB snapshots."""
        from reaper.web.app_async import is_first_run

        try:
            body = await request.body()
            data = (await request.json() if body else {}) or {}
            provider = str(data.get("provider", "azure")).lower()
            source = str(data.get("source", "auto")).lower()

            self.optimizer.recommendations.clear()
            analysis_source = "snapshot"

            if source == "live" and provider != "azure":
                return JSONResponse(
                    status_code=400,
                    content={
                        "status": "error",
                        "message": f"Live analysis is only supported for Azure; use source='snapshot' for {provider}.",
                    },
                )

            if source != "snapshot" and provider == "azure" and not is_first_run():
                resources = await asyncio.to_thread(self._analyze_azure_live, provider)
                analysis_source = "live"
            else:
                resources = await asyncio.to_thread(self._analyze_snapshot, provider)
                if not resources and is_first_run() and provider == "azure":
                    return JSONResponse(
                        status_code=200,
                        content={
                            "status": "unconfigured",
                            "message": "Please configure cloud credentials or run a scan first.",
                        },
                    )

            prioritized_recommendations = self.optimizer.prioritize_recommendations()
            summary = self.optimizer.generate_summary_report()

            return JSONResponse(
                status_code=200,
                content={
                    "status": "success",
                    "source": analysis_source,
                    "summary": summary,
                    "recommendations": [rec.to_dict() for rec in prioritized_recommendations],
                    "analyzed_resources": len(resources),
                },
            )
        except Exception as exc:
            logger.exception("Error in cost optimization analysis")
            return JSONResponse(status_code=500, content={"status": "error", "message": str(exc)})
