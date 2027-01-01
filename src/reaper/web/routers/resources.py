from __future__ import annotations

import asyncio
import csv as csv_module
import datetime
import io
import json as json_module

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import func, select

# AzureCollector is imported lazily inside the routes that still need it
# (reap, search, etc.) so that the SDK credential flow does not run at import time.
from reaper.utils.error_handler import get_logger
from reaper.web.compat import jsonify
from reaper.web.deps import api_error_response, require_mutation_auth

logger = get_logger(__name__)

router = APIRouter(tags=["resources"])

# Track in-flight background scans so they are not garbage-collected and so
# completion/failure can be reported (RUF006 — no dangling create_task).
_scan_tasks: set[asyncio.Task] = set()


# ---------------------------------------------------------------------------
# Category mapping: Go/Azure resource_type string → UI category bucket
# ---------------------------------------------------------------------------
_RESOURCE_TYPE_TO_CATEGORY: dict[str, str] = {
    "virtual_machines": "virtual_machines",
    "disks": "disks",
    "storage_accounts": "storage_accounts",
    "network_resources": "network_resources",
    "databases": "databases",
    "cosmos_db": "databases",
    "app_services": "app_services",
    "functions": "functions",
    "kubernetes": "kubernetes",
    "container_instances": "other_resources",
    "key_vaults": "key_vaults",
    "redis_caches": "messaging",
    "data_factories": "other_resources",
    "logic_apps": "other_resources",
    "event_hubs": "messaging",
    "service_bus": "messaging",
    "iot_hubs": "messaging",
    "cognitive_services": "cognitive_services",
    "monitoring": "monitoring",
    "cdn_profiles": "other_resources",
    "api_management": "other_resources",
    "recovery_vaults": "other_resources",
    "other_resources": "other_resources",
    # ARM type strings from legacy_resources table
    "microsoft.compute/virtualmachines": "virtual_machines",
    "microsoft.compute/disks": "disks",
    "microsoft.storage/storageaccounts": "storage_accounts",
    "microsoft.network/publicipaddresses": "network_resources",
    "microsoft.network/networksecuritygroups": "network_resources",
    "microsoft.network/loadbalancers": "network_resources",
    "microsoft.network/virtualnetworks": "network_resources",
    "microsoft.containerservice/managedclusters": "kubernetes",
    "microsoft.containerinstance/containergroups": "other_resources",
    "microsoft.web/sites": "app_services",
    "microsoft.web/serverfarms": "app_services",
    "microsoft.sql/servers/databases": "databases",
    "microsoft.keyvault/vaults": "key_vaults",
    "microsoft.cache/redis": "messaging",
    "microsoft.documentdb/databaseaccounts": "databases",
    "microsoft.datafactory/factories": "other_resources",
    "microsoft.logic/workflows": "other_resources",
    "microsoft.eventhub/namespaces": "messaging",
    "microsoft.servicebus/namespaces": "messaging",
    "microsoft.devices/iothubs": "messaging",
    "microsoft.cognitiveservices/accounts": "cognitive_services",
    "microsoft.insights/components": "monitoring",
    "microsoft.cdn/profiles": "other_resources",
    "microsoft.apimanagement/service": "other_resources",
    "microsoft.recoveryservices/vaults": "other_resources",
}

# Reverse map: UI category → set of resource_type values stored in
# CloudResource.resource_type.  Used to push category filters into SQL.
_CATEGORY_TO_TYPES: dict[str, set[str]] = {}
for _rtype, _cat in _RESOURCE_TYPE_TO_CATEGORY.items():
    _CATEGORY_TO_TYPES.setdefault(_cat, set()).add(_rtype)

_EMPTY_INVENTORY = {
    "virtual_machines": [],
    "disks": [],
    "storage_accounts": [],
    "network_resources": [],
    "databases": [],
    "app_services": [],
    "functions": [],
    "kubernetes": [],
    "key_vaults": [],
    "cognitive_services": [],
    "monitoring": [],
    "messaging": [],
    "other_resources": [],
}


async def _read_inventory_from_db(
    *,
    category_filter: str,
    status_filter: str,
    search_q: str,
    include_buckets: bool = True,
) -> tuple[dict, list[dict], datetime.datetime | None]:
    """Read the resource snapshot from SQLite and return (inventory_dict, flat_list, last_scanned).

    This replaces the live AzureCollector fanout.  Reads are <20 ms on a local
    database with the composite index on (provider, resource_type, region, last_scanned).
    
    Performance optimizations:
    - Uses database-level filtering where possible
    - Batches JSON extraction
    - Minimizes memory allocations
    """
    import copy

    from reaper.engine.models.resources import CloudResource, SessionLocal

    inventory: dict[str, list | dict] = copy.deepcopy(_EMPTY_INVENTORY)
    inventory["summary"] = {
        "total_resources": 0,
        "idle_resources": 0,
        "orphaned_resources": 0,
        "estimated_monthly_cost": 0.0,
        "by_category": {},
    }

    last_scanned: datetime.datetime | None = None
    flat: list[dict] = []

    def _sync_read() -> tuple[list[dict], datetime.datetime | None]:
        """Synchronous read used in a thread to avoid blocking the event loop.
        
        Optimized to reduce memory allocations and improve query performance.
        """
        rows: list[dict] = []
        max_ts: datetime.datetime | None = None
        with SessionLocal() as db_session:
            # ── CloudResource rows (written by the Go engine) ──────────────
            # Push the category filter into SQL as a resource_type IN (...) so
            # the ix_resources_lookup index is used instead of scanning every
            # provider's rows.  Status/text filters stay in Python because they
            # live inside the cost_attributes JSON blob.
            stmt = select(CloudResource).order_by(CloudResource.last_scanned.desc())
            if category_filter:
                allowed_types = _CATEGORY_TO_TYPES.get(category_filter)
                if allowed_types is not None:
                    stmt = stmt.where(CloudResource.resource_type.in_(allowed_types))
                else:
                    # Unknown category can never match — short-circuit.
                    return [], None
            results = db_session.execute(stmt).scalars().all()
            
            # Pre-allocate list size for better performance
            rows = []
            for cr in results:
                attrs: dict = cr.cost_attributes or {}
                # last_scanned watermark
                if cr.last_scanned and (max_ts is None or cr.last_scanned > max_ts):
                    max_ts = cr.last_scanned

                # Dismissed resources are hidden from the inventory until the
                # next scan rewrites their cost_attributes.
                if attrs.get("dismissed"):
                    continue

                # Extract category once to avoid repeated dict lookups
                resource_type_lower = cr.resource_type.lower()
                category = _RESOURCE_TYPE_TO_CATEGORY.get(resource_type_lower, "other_resources")
                
                rows.append({
                    "id": cr.id,
                    "name": attrs.get("name") or cr.id.split("/")[-1],
                    "type": attrs.get("type") or cr.resource_type,
                    "location": cr.region,
                    "size": attrs.get("size", ""),
                    "status": attrs.get("status", "Active"),
                    "tags": attrs.get("tags") or {},
                    "category": category,
                    "can_dismiss": attrs.get("can_dismiss", False),
                    "dismiss_reason": attrs.get("dismiss_reason"),
                    "estimated_cost": float(attrs.get("estimated_cost", 0.0)),
                    "sku": attrs.get("sku", ""),
                    "kind": attrs.get("kind", ""),
                    "_source": "go_engine",
                })
        return rows, max_ts

    try:
        rows, last_scanned = await asyncio.to_thread(_sync_read)
    except Exception as exc:
        logger.warning(f"DB snapshot read failed: {exc} — returning empty inventory")
        rows = []

    # ── Build category buckets + summary ─────────────────────────────────────
    # Optimized: reduce dict lookups and use in operator for set membership
    idle_statuses = {"Idle"}
    orphaned_statuses = {"Orphaned", "Unassociated", "Empty"}
    
    for row in rows:
        # Apply filters early to skip unnecessary processing
        if category_filter and row.get("category", "") != category_filter:
            continue
        if status_filter and row.get("status", "") != status_filter:
            continue
        
        name_lower = (row.get("name") or "").lower()
        type_lower = (row.get("type") or "").lower()
        if search_q and search_q not in name_lower and search_q not in type_lower:
            continue

        cat = row.get("category", "other_resources")
        if cat not in inventory:
            cat = "other_resources"
        if include_buckets:
            inventory[cat].append(row)  # type: ignore[union-attr]
        flat.append(row)

        summary = inventory["summary"]
        summary["total_resources"] += 1  # type: ignore[index]
        summary["by_category"][cat] = summary["by_category"].get(cat, 0) + 1  # type: ignore[index]
        summary["estimated_monthly_cost"] += row.get("estimated_cost", 0.0)  # type: ignore[index]
        
        status = row.get("status", "")
        if status in idle_statuses:
            summary["idle_resources"] += 1  # type: ignore[index]
        elif status in orphaned_statuses:
            summary["orphaned_resources"] += 1  # type: ignore[index]

    inventory["summary"]["estimated_monthly_cost"] = round(  # type: ignore[index]
        inventory["summary"]["estimated_monthly_cost"], 2  # type: ignore[index]
    )
    return inventory, flat, last_scanned


@router.get("/api/resources/inventory")
async def get_resource_inventory(request: Request):
    """Return the latest resource inventory snapshot from the database.

    This endpoint reads from the SQLite snapshot that the Go engine populates
    during a scan.  It does NOT trigger live cloud API calls; use
    ``POST /api/resources/scan`` to kick off a new scan.

    Query params:
        page       (int, default 1)    - page number
        page_size  (int, default 50)   - items per page (max 200)
        category   (str, optional)     - filter by category
        status     (str, optional)     - filter by status (Idle, Orphaned, …)
        q          (str, optional)     - text search against name / type
        stream     (bool, default False) - stream response in NDJSON chunks
        detail     (str, optional)   - "summary" returns only aggregate stats in
                                       ``data`` (skips per-category buckets),
                                       roughly halving the payload for clients
                                       that paginate via ``resources``.
    """
    try:
        page = max(1, int(request.query_params.get("page", 1)))
        page_size = min(200, max(1, int(request.query_params.get("page_size", 50))))
        category_filter = request.query_params.get("category", "").strip().lower()
        status_filter = request.query_params.get("status", "").strip()
        search_q = request.query_params.get("q", "").strip().lower()
        stream_response = request.query_params.get("stream", "false").lower() == "true"
        slim = request.query_params.get("detail", "").strip().lower() == "summary"

        inventory, all_flat, last_scanned = await _read_inventory_from_db(
            category_filter=category_filter,
            status_filter=status_filter,
            search_q=search_q,
            include_buckets=not slim,
        )

        # Slim clients only need aggregate stats — the per-category buckets
        # duplicate every row already present in the paginated ``resources``.
        data_payload = {"summary": inventory["summary"]} if slim else inventory

        # Indicate to the UI that the database is empty and a scan should be triggered
        db_empty = inventory["summary"]["total_resources"] == 0  # type: ignore[index]

        total = len(all_flat)
        start = (page - 1) * page_size
        paginated_flat = all_flat[start : start + page_size]

        ts = (
            last_scanned.isoformat()
            if last_scanned
            else datetime.datetime.now(datetime.UTC).isoformat()
        )

        if stream_response:
            async def generate_stream():
                yield (
                    json_module.dumps({
                        "status": "success",
                        "page": page,
                        "page_size": page_size,
                        "total": total,
                        "total_pages": max(1, (total + page_size - 1) // page_size),
                        "timestamp": ts,
                        "snapshot": True,
                        "db_empty": db_empty,
                    }) + "\n"
                )
                chunk_size = 50
                for i in range(0, len(paginated_flat), chunk_size):
                    chunk = paginated_flat[i : i + chunk_size]
                    yield (
                        json_module.dumps({
                            "type": "resources_chunk",
                            "chunk_index": i // chunk_size,
                            "total_chunks": (len(paginated_flat) + chunk_size - 1) // chunk_size,
                            "resources": chunk,
                        }) + "\n"
                    )
                    await asyncio.sleep(0)
                yield json_module.dumps({"type": "summary", "data": data_payload}) + "\n"

            return StreamingResponse(
                generate_stream(),
                media_type="application/json",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )

        return jsonify({
            "status": "success",
            "data": data_payload,
            "resources": paginated_flat,
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": max(1, (total + page_size - 1) // page_size),
            "timestamp": ts,
            "snapshot": True,
            "db_empty": db_empty,
        })
    except Exception as e:
        logger.exception("Error reading inventory snapshot")
        return api_error_response(e)


@router.post("/api/resources/scan")
async def trigger_scan(request: Request):
    """Trigger a background cloud scan via the Go engine.

    This is the **write path**.  The Go engine authenticates with the cloud
    provider, scrapes resources, and upserts them into the shared SQLite
    database.  Subsequent reads to ``GET /api/resources/inventory`` will
    reflect the new snapshot.

    Body (optional JSON):
        subscription_id (str) - override active subscription
        provider        (str) - cloud provider, default "azure"
    """
    try:
        body: dict = {}
        try:
            body = await request.json()
        except Exception:
            pass

        subscription_id: str = body.get("subscription_id", "")
        provider: str = (body.get("provider") or "azure").lower()

        # Fall back to the active cloud connection stored in the DB
        if not subscription_id:
            try:
                from reaper.engine.models.resources import (
                    CloudConnection,  # type: ignore[attr-defined]
                    SessionLocal,
                )
                with SessionLocal() as sess:
                    conn = sess.execute(
                        select(CloudConnection).where(
                            CloudConnection.is_active == True,  # noqa: E712
                            CloudConnection.provider_type == provider,
                        ).limit(1)
                    ).scalar_one_or_none()
                    if conn:
                        creds = conn.credentials or {}
                        subscription_id = creds.get("subscription_id", "")
            except Exception as exc:
                logger.debug(f"Could not look up active connection: {exc}")

        import os
        if provider == "azure":
            subscription_id = subscription_id or os.getenv("AZURE_SUBSCRIPTION_ID", "")

        # Only Azure requires a subscription id up front — AWS/GCP/K8s
        # authenticate from the stored cloud_connections credentials.
        if provider == "azure" and not subscription_id:
            return JSONResponse(
                status_code=400,
                content={
                    "status": "error",
                    "message": "subscription_id required for azure (or set AZURE_SUBSCRIPTION_ID / add a cloud connection)",
                },
            )

        # Kick off Go engine scan asynchronously
        from reaper.integrations.go_bridge import scan as go_scan

        async def _run_scan():
            try:
                result = await go_scan(subscription_id, provider)
                if result:
                    logger.info(
                        "[scan] Go engine completed: %d resources",
                        result.get("db_stats", {}).get("ResourceCount", 0),
                    )
                    try:
                        from reaper.web.app_async import ws_batcher

                        await ws_batcher.emit(
                            "resource_scan_status",
                            {
                                "status": "completed",
                                "provider": provider,
                                "resources": result.get("db_stats", {}).get("ResourceCount", 0),
                            },
                        )
                    except Exception as ws_exc:
                        logger.debug(f"scan status websocket emit failed: {ws_exc}")
                else:
                    logger.warning("[scan] Go engine returned no result")
                    try:
                        from reaper.web.app_async import ws_batcher

                        await ws_batcher.emit(
                            "resource_scan_status",
                            {"status": "failed", "provider": provider, "message": "Go engine returned no result"},
                        )
                    except Exception:
                        pass
            except Exception:
                logger.exception("[scan] background scan failed")
                try:
                    from reaper.web.app_async import ws_batcher

                    await ws_batcher.emit(
                        "resource_scan_status",
                        {"status": "failed", "provider": provider, "message": "Scan failed — see server logs"},
                    )
                except Exception:
                    pass

        # Fire-and-forget — the client can poll /api/resources/inventory for updates
        task = asyncio.create_task(_run_scan())
        _scan_tasks.add(task)
        task.add_done_callback(_scan_tasks.discard)

        return jsonify({
            "status": "accepted",
            "message": "Scan started in background. Refresh inventory in 30–60 seconds.",
            "subscription_id": subscription_id,
            "provider": provider,
        })
    except Exception as e:
        logger.exception("Error triggering scan")
        return api_error_response(e)



@router.get("/api/resources/inventory/summary")
async def get_resource_inventory_summary(request: Request):
    """Lightweight endpoint returning only counts + cost from the DB snapshot.

    Reads aggregate counts directly from the SQLite database.  Does not
    call any cloud provider API.  Suitable for dashboard widgets.
    """
    try:
        from reaper.engine.models.resources import CloudResource, SessionLocal

        def _sync_summary():
            with SessionLocal() as sess:
                # Total count
                total = sess.execute(
                    select(func.count()).select_from(CloudResource)
                ).scalar_one() or 0

                # Count per resource_type
                type_rows = sess.execute(
                    select(CloudResource.resource_type, func.count())
                    .group_by(CloudResource.resource_type)
                ).all()

                # Last scanned watermark
                last_ts = sess.execute(
                    select(func.max(CloudResource.last_scanned))
                ).scalar_one()

            return total, type_rows, last_ts

        total, type_rows, last_ts = await asyncio.to_thread(_sync_summary)

        type_counts: dict[str, int] = dict(type_rows)
        by_category: dict[str, int] = {}
        for rt, count in type_counts.items():
            cat = _RESOURCE_TYPE_TO_CATEGORY.get(rt.lower(), "other")
            by_category[cat] = by_category.get(cat, 0) + count

        return jsonify({
            "status": "success",
            "total_resources": total,
            "by_category": by_category,
            "by_type": type_counts,
            "last_scanned": last_ts.isoformat() if last_ts else None,
            "snapshot": True,
        })
    except Exception as e:
        logger.exception("Error reading inventory summary")
        return api_error_response(e)

@router.get("/api/resources/search")
async def search_resources(request: Request):
    """Full-text search across all Azure resources by name or type.

    Query params:
        q         (str, required)   - search term
        category  (str, optional)   - filter by category
        status    (str, optional)   - filter by status
        page      (int, default 1)
        page_size (int, default 25)
    """
    q = request.query_params.get("q", "").strip().lower()
    if not q:
        return JSONResponse(
            status_code=400,
            content={"status": "error", "message": "Query param 'q' is required."},
        )

    try:
        page = max(1, int(request.query_params.get("page", 1)))
        page_size = min(100, max(1, int(request.query_params.get("page_size", 25))))
        category_filter = request.query_params.get("category", "").strip().lower()
        status_filter = request.query_params.get("status", "").strip()

        def _matches_filters():
            """WHERE conditions shared by the count and page queries."""
            from reaper.engine.models.resources import CloudResource

            conditions = []
            if category_filter:
                allowed_types = _CATEGORY_TO_TYPES.get(category_filter)
                if allowed_types is None:
                    return None  # unknown category → no rows
                conditions.append(CloudResource.resource_type.in_(allowed_types))
            like = f"%{q}%"
            name_expr = CloudResource.cost_attributes["name"].as_string()
            conditions.append(
                name_expr.ilike(like)
                | CloudResource.resource_type.ilike(like)
                | CloudResource.id.ilike(like)
                | CloudResource.region.ilike(like)
            )
            if status_filter:
                conditions.append(
                    CloudResource.cost_attributes["status"].as_string() == status_filter
                )
            return conditions

        def _search_db() -> tuple[list, int]:
            """Query the CloudResource snapshot instead of calling the live
            Azure Resource Graph on every keystroke."""
            from reaper.engine.models.resources import CloudResource, SessionLocal

            conditions = _matches_filters()
            if conditions is None:
                return [], 0
            with SessionLocal() as sess:
                base = select(CloudResource).where(*conditions)
                total = (
                    sess.execute(select(func.count()).select_from(base.subquery()))
                    .scalar_one()
                    or 0
                )
                rows = (
                    sess.execute(
                        base.order_by(CloudResource.last_scanned.desc())
                        .offset((page - 1) * page_size)
                        .limit(page_size)
                    )
                    .scalars()
                    .all()
                )
            return rows, total

        rows, total = await asyncio.to_thread(_search_db)

        results = []
        for cr in rows:
            attrs = cr.cost_attributes or {}
            if attrs.get("dismissed"):
                continue
            results.append(
                {
                    "id": cr.id,
                    "name": attrs.get("name") or cr.id.split("/")[-1],
                    "type": attrs.get("type") or cr.resource_type,
                    "location": cr.region,
                    "resource_group": attrs.get("resource_group", ""),
                    "tags": attrs.get("tags") or {},
                    "kind": attrs.get("kind", ""),
                    "status": attrs.get("status", ""),
                    "category": _RESOURCE_TYPE_TO_CATEGORY.get(
                        cr.resource_type.lower(), "other_resources"
                    ),
                }
            )

        paginated = results

        return jsonify(
            {
                "status": "success",
                "query": q,
                "results": paginated,
                "page": page,
                "page_size": page_size,
                "total": total,
                "total_pages": max(1, (total + page_size - 1) // page_size),
            }
        )
    except Exception as e:
        return api_error_response(e)


def _persist_dismissal(resource_id: str, reason: str) -> bool:
    """Mark a CloudResource as dismissed in cost_attributes and write an
    ActionLog audit entry.  Returns False when the resource is unknown."""
    from reaper.engine.models.resources import ActionLog, CloudResource, SessionLocal

    with SessionLocal() as sess:
        cr = sess.get(CloudResource, resource_id)
        if cr is None:
            return False
        attrs = dict(cr.cost_attributes or {})
        attrs["dismissed"] = True
        attrs["dismiss_reason"] = reason
        attrs["can_dismiss"] = False
        cr.cost_attributes = attrs  # new dict → SQLAlchemy tracks the change

        # ActionLog.resource_id is a FK into legacy_resources, which only holds
        # Python-side rows — write NULL and keep the real ID inside details.
        try:
            sess.add(
                ActionLog(
                    resource_id=None,
                    action_type="DISMISS",
                    status="SUCCESS",
                    details=json_module.dumps(
                        {"resource_id": resource_id, "reason": reason}
                    ),
                )
            )
        except Exception as exc:  # audit log is best-effort; dismissal still counts
            logger.warning(f"dismiss audit log write failed for {resource_id}: {exc}")
        sess.commit()
        return True


async def _dismiss_resource_payload(resource_id: str, reason: str):
    found = await asyncio.to_thread(_persist_dismissal, resource_id, reason)
    if not found:
        return JSONResponse(
            status_code=404,
            content={"status": "error", "message": f"Resource {resource_id} not found"},
        )
    return jsonify(
        {
            "status": "success",
            "message": f"Resource {resource_id} marked for dismissal",
            "resource_id": resource_id,
            "reason": reason,
            "action_taken": "marked_for_cleanup",
        }
    )


@router.post("/api/resources/dismiss", dependencies=[Depends(require_mutation_auth)])
async def dismiss_resource_by_body(request: Request):
    """Dismiss using JSON body so Azure resource IDs (with slashes) route correctly."""
    try:
        try:
            data = await request.json()
        except Exception:
            data = {}
        resource_id = str((data or {}).get("resource_id") or "").strip()
        if not resource_id:
            return JSONResponse(
                status_code=400, content={"status": "error", "message": "resource_id is required"}
            )
        reason = (data or {}).get("reason", "Manual dismissal")
        return await _dismiss_resource_payload(resource_id, reason)
    except Exception as e:
        return api_error_response(e)


@router.post("/api/resources/{resource_id}/dismiss", dependencies=[Depends(require_mutation_auth)])
async def dismiss_resource(request: Request, resource_id: str):
    """Mark a resource for dismissal/cleanup (legacy path for IDs without slashes).

    NOTE: Azure resource IDs often contain forward slashes (e.g., /subscriptions/{sub}/...),
    which will fail to match this path parameter route. Use POST /api/resources/dismiss
    with the resource_id in the JSON body instead for IDs with slashes.
    """
    try:
        try:
            data = await request.json()
        except Exception:
            data = {}
        reason = (data or {}).get("reason", "Manual dismissal")
        return await _dismiss_resource_payload(resource_id, reason)
    except Exception as e:
        return api_error_response(e)


@router.get("/api/resources/export/csv")
async def export_resources_csv(request: Request):
    """
    Stream resource inventory as CSV to avoid loading entire dataset into memory.

    Query params:
        category  (str, optional) - filter by category
        status    (str, optional) - filter by status
    """
    try:
        category_filter = request.query_params.get("category", "").strip().lower()
        status_filter = request.query_params.get("status", "").strip()

        async def generate_csv():
            # Create CSV writer
            output = io.StringIO()
            writer = csv_module.writer(output)

            # Write header
            writer.writerow([
                "id", "name", "resource_type", "region", "provider",
                "status", "last_scanned", "category"
            ])
            yield output.getvalue()
            output.seek(0)
            output.truncate(0)

            # Fetch and stream resources in batches
            def _fetch_batch(offset=0, limit=100):
                from reaper.engine.models.resources import CloudResource, SessionLocal
                with SessionLocal() as sess:
                    query = select(CloudResource).order_by(CloudResource.last_scanned.desc())
                    if category_filter:
                        allowed_types = _CATEGORY_TO_TYPES.get(category_filter)
                        if allowed_types is None:
                            return []
                        query = query.where(CloudResource.resource_type.in_(allowed_types))
                    query = query.offset(offset).limit(limit)
                    return sess.execute(query).scalars().all()

            offset = 0
            batch_size = 100

            while True:
                batch = await asyncio.to_thread(_fetch_batch, offset, batch_size)
                if not batch:
                    break

                for resource in batch:
                    attrs = resource.cost_attributes or {}
                    if attrs.get("dismissed"):
                        continue
                    row_status = attrs.get("status", "")
                    if status_filter and row_status != status_filter:
                        continue

                    # Determine category
                    cat = _RESOURCE_TYPE_TO_CATEGORY.get(resource.resource_type.lower(), "other_resources")

                    writer.writerow([
                        resource.id,
                        attrs.get("name", ""),
                        resource.resource_type,
                        resource.region,
                        resource.provider,
                        row_status,
                        resource.last_scanned.isoformat() if resource.last_scanned else "",
                        cat
                    ])
                    yield output.getvalue()
                    output.seek(0)
                    output.truncate(0)

                offset += batch_size
                if len(batch) < batch_size:
                    break

        return StreamingResponse(
            generate_csv(),
            media_type="text/csv",
            headers={
                "Content-Disposition": "attachment; filename=resources_export.csv",
                "Cache-Control": "no-cache",
            }
        )
    except Exception as e:
        logger.exception("Error exporting CSV")
        return api_error_response(e)


@router.get("/api/resources/export/json")
async def export_resources_json(request: Request):
    """
    Stream resource inventory as JSON lines (NDJSON) to avoid loading entire dataset into memory.

    Query params:
        category  (str, optional) - filter by category
        status    (str, optional) - filter by status
    """
    try:
        category_filter = request.query_params.get("category", "").strip().lower()
        status_filter = request.query_params.get("status", "").strip()

        async def generate_json():
            # Fetch and stream resources in batches
            def _fetch_batch(offset=0, limit=100):
                from reaper.engine.models.resources import CloudResource, SessionLocal
                with SessionLocal() as sess:
                    query = select(CloudResource).order_by(CloudResource.last_scanned.desc())
                    if category_filter:
                        allowed_types = _CATEGORY_TO_TYPES.get(category_filter)
                        if allowed_types is None:
                            return []
                        query = query.where(CloudResource.resource_type.in_(allowed_types))
                    query = query.offset(offset).limit(limit)
                    return sess.execute(query).scalars().all()

            offset = 0
            batch_size = 100

            while True:
                batch = await asyncio.to_thread(_fetch_batch, offset, batch_size)
                if not batch:
                    break

                for resource in batch:
                    attrs = resource.cost_attributes or {}
                    if attrs.get("dismissed"):
                        continue
                    if status_filter and attrs.get("status", "") != status_filter:
                        continue

                    cat = _RESOURCE_TYPE_TO_CATEGORY.get(resource.resource_type.lower(), "other_resources")
                    resource_dict = {
                        "id": resource.id,
                        "name": attrs.get("name", ""),
                        "resource_type": resource.resource_type,
                        "region": resource.region,
                        "provider": resource.provider,
                        "status": attrs.get("status", ""),
                        "last_scanned": resource.last_scanned.isoformat() if resource.last_scanned else None,
                        "category": cat,
                        "cost_attributes": attrs,
                    }
                    yield json_module.dumps(resource_dict) + "\n"

                offset += batch_size
                if len(batch) < batch_size:
                    break

        return StreamingResponse(
            generate_json(),
            media_type="application/x-ndjson",
            headers={
                "Content-Disposition": "attachment; filename=resources_export.jsonl",
                "Cache-Control": "no-cache",
            }
        )
    except Exception as e:
        logger.exception("Error exporting JSON")
        return api_error_response(e)

