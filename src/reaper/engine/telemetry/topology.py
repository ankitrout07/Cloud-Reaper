"""Provider-agnostic infrastructure topology builder.

Builds a Cytoscape.js element list from the ``resources`` snapshot table
(``CloudResource``) — the same inventory the FinOps pages use — so the
topology visualizer works for Azure, AWS, GCP, and Kubernetes instead of
only Azure.

Hierarchy:
    cloud-<provider>            (root, one per provider present)
      └── scope node            (Azure: resource group; others: region/namespace)
            └── resource node   (one per CloudResource row)

Dependency edges come from ``cost_attributes.tags._reaper_edges`` (written
by the Go scrapers, e.g. Azure VM → managed disk / NIC links).

The output envelope matches the Go bridge ``/api/v1/topology/graph``
response so the existing Cytoscape frontend renders it unchanged.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

_PROVIDER_LABELS = {
    "azure": "Azure",
    "aws": "AWS",
    "gcp": "GCP",
    "k8s": "Kubernetes",
}

_RG_RE = re.compile(r"(?i)/resource[Gg]roups/([^/]+)")
_AWS_ARN_RE = re.compile(r"^arn:aws:[^:]*:[^:]*:(\d{12}):")
_GCP_ID_RE = re.compile(r"^gcp://([^/]+)/")

# Azure-ish resource-type keywords that imply a resource-group scope even
# when the ARM id path is absent.


# ---------------------------------------------------------------------------
# Scope resolution
# ---------------------------------------------------------------------------


def _attrs(resource: dict[str, Any]) -> dict[str, Any]:
    attrs = resource.get("cost_attributes") or {}
    return attrs if isinstance(attrs, dict) else {}


def _tags(resource: dict[str, Any]) -> dict[str, Any]:
    tags = _attrs(resource).get("tags")
    return tags if isinstance(tags, dict) else {}


def _resource_name(resource: dict[str, Any]) -> str:
    attrs = _attrs(resource)
    return str(attrs.get("name") or resource.get("id") or "?")


def _azure_resource_group(resource: dict[str, Any]) -> str:
    rid = str(resource.get("id") or "")
    m = _RG_RE.search(rid)
    if m:
        return m.group(1)
    # Fall back to tags / attributes some scrapers populate.
    for source in (_tags(resource), _attrs(resource)):
        for key in ("resource_group", "resourceGroup", "rg"):
            val = source.get(key)
            if val:
                return str(val)
    return ""


def _aws_account(resource: dict[str, Any]) -> str:
    rid = str(resource.get("id") or "")
    m = _AWS_ARN_RE.match(rid)
    return m.group(1) if m else ""


def _gcp_project(resource: dict[str, Any]) -> str:
    # Go GCP scraper ids look like "gcp://<project>/<selfLink>".
    m = _GCP_ID_RE.match(str(resource.get("id") or ""))
    return m.group(1) if m else ""


def _k8s_namespace(resource: dict[str, Any]) -> str:
    for source in (_tags(resource), _attrs(resource)):
        for key in ("namespace", "kubernetes_namespace", "k8s_namespace"):
            val = source.get(key)
            if val:
                return str(val)
    return ""


def scope_for(  # noqa: PLR0911 - per-provider grouping branches
    provider: str, resource: dict[str, Any]
) -> tuple[str, str, str]:
    """Return ``(scope_node_id, scope_label, scope_type)`` for a resource.

    Provider-specific grouping keeps diagrams readable:
      * Azure  → resource group (fallback: region)
      * AWS    → account when the ARN exposes one, else region
      * GCP    → project parsed from ``gcp://<project>/`` ids, else region
      * k8s    → namespace (fallback: cluster tag, else region)
    """
    region = str(resource.get("region") or "unknown")
    provider = (provider or "unknown").lower()

    if provider == "azure":
        rg = _azure_resource_group(resource)
        if rg:
            return f"azure:rg:{rg}", rg, "ResourceGroup"
        return f"azure:region:{region}", region, "Region"

    if provider == "aws":
        acct = _aws_account(resource)
        if acct:
            return f"aws:account:{acct}", f"account {acct}", "Account"
        return f"aws:region:{region}", region, "Region"

    if provider == "k8s":
        ns = _k8s_namespace(resource)
        if ns:
            return f"k8s:ns:{ns}", ns, "Namespace"
        for source in (_tags(resource), _attrs(resource)):
            cluster = source.get("cluster") or source.get("cluster_name")
            if cluster:
                return f"k8s:cluster:{cluster}", str(cluster), "Cluster"
        return f"k8s:region:{region}", region, "Region"

    if provider == "gcp":
        project = _gcp_project(resource)
        if project:
            return f"gcp:project:{project}", project, "Project"
        return f"gcp:region:{region}", region, "Region"

    # anything else → region grouping
    return f"{provider}:region:{region}", region, "Region"


# ---------------------------------------------------------------------------
# Element builders
# ---------------------------------------------------------------------------


def _stub_label(resource_id: str) -> str:
    """Human-friendly label for a referenced-but-not-inventoried resource."""
    tail = resource_id.rstrip("/").rsplit("/", 1)[-1]
    return tail or resource_id


def build_elements(resources: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert resource dicts into Cytoscape elements (nodes + edges)."""
    elements: list[dict[str, Any]] = []
    roots: dict[str, bool] = {}
    scopes: dict[str, dict[str, str]] = {}
    seen_ids: set[str] = set()
    pending_deps: list[tuple[str, str, str, list[str]]] = []
    stub_ids: set[str] = set()

    def node(node_id: str, label: str, ntype: str, **extra: Any) -> dict[str, Any]:
        data: dict[str, Any] = {"id": node_id, "label": label, "type": ntype, "kind": "node"}
        data.update({k: v for k, v in extra.items() if v is not None})
        return {"data": data}

    def edge(edge_id: str, source: str, target: str) -> dict[str, Any]:
        return {"data": {"id": edge_id, "source": source, "target": target, "kind": "edge"}}

    def ensure_scope(scope_id: str, label: str, scope_type: str, root_id: str) -> None:
        if scope_id in scopes:
            return
        scopes[scope_id] = {"label": label, "type": scope_type}
        elements.append(node(scope_id, label, scope_type))
        if root_id in roots:
            elements.append(edge(f"edge-{scope_id}-root", scope_id, root_id))

    for res in resources:
        rid = str(res.get("id") or "")
        if not rid or rid in seen_ids:
            continue
        seen_ids.add(rid)

        provider = str(res.get("provider") or "unknown").lower()
        rtype = str(res.get("resource_type") or _attrs(res).get("type") or "resource")
        region = str(res.get("region") or "")

        # Provider root
        root_id = f"cloud-{provider}"
        if root_id not in roots:
            roots[root_id] = True
            elements.append(
                node(
                    root_id,
                    _PROVIDER_LABELS.get(provider, provider.upper() or "Cloud"),
                    "cloud",
                )
            )

        # Scope node
        scope_id, scope_label, scope_type = scope_for(provider, res)
        ensure_scope(scope_id, scope_label, scope_type, root_id)

        # Resource node
        elements.append(
            node(
                rid,
                _resource_name(res),
                rtype,
                region=res.get("region"),
                sku=_attrs(res).get("sku"),
            )
        )
        elements.append(edge(f"edge-parent-{rid}", rid, scope_id))

        # Defer dependency edges until all resource ids are known so missing
        # targets can be materialized as stub nodes below.
        edges_str = _tags(res).get("_reaper_edges") or ""
        targets = [t.strip() for t in str(edges_str).split(",") if t.strip()]
        if targets:
            pending_deps.append((rid, provider, region, targets))

    # Dependency edges. Targets absent from the inventory (e.g. Azure NICs and
    # disks that scrapers reference but don't list) become "Referenced" stub
    # nodes scoped like the source so the relationship still renders.
    for src_id, provider, region, targets in pending_deps:
        for target in targets:
            if target == src_id:
                continue
            if target not in seen_ids and target not in stub_ids:
                stub_ids.add(target)
                stub_res = {
                    "id": target,
                    "provider": provider,
                    "region": region,
                    "cost_attributes": {},
                }
                scope_id, scope_label, scope_type = scope_for(provider, stub_res)
                ensure_scope(scope_id, scope_label, scope_type, f"cloud-{provider}")
                elements.append(
                    node(target, _stub_label(target), "Referenced", region=region or None)
                )
                elements.append(edge(f"edge-parent-{target}", target, scope_id))
            elements.append(edge(f"edge-dep-{src_id}-{target}", src_id, target))

    return elements


def count_elements(elements: list[dict[str, Any]]) -> tuple[int, int]:
    nodes = edges = 0
    for el in elements:
        data = el.get("data") or {}
        if data.get("source"):
            edges += 1
        else:
            nodes += 1
    return nodes, edges


# ---------------------------------------------------------------------------
# DB-backed entry point
# ---------------------------------------------------------------------------


def iter_snapshot_resources(provider: str | None = None) -> list[dict[str, Any]]:
    """Read the resource snapshot from SQLite (provider-agnostic)."""
    from reaper.engine.models.resources import CloudResource, SessionLocal

    db = SessionLocal()
    try:
        query = db.query(CloudResource)
        if provider:
            query = query.filter(CloudResource.provider == provider.lower())
        rows = query.all()
        out = []
        for row in rows:
            out.append(
                {
                    "id": row.id,
                    "provider": row.provider,
                    "resource_type": row.resource_type,
                    "region": row.region,
                    "cost_attributes": row.cost_attributes,
                }
            )
        return out
    finally:
        db.close()


def build_topology(provider: str | None = None) -> dict[str, Any]:
    """Build the full topology envelope for the visualizer."""
    resources = iter_snapshot_resources(provider)
    elements = build_elements(resources)
    node_count, edge_count = count_elements(elements)
    return {
        "elements": elements,
        "node_count": node_count,
        "edge_count": edge_count,
        "live_scan": False,
        "resource_cnt": len(resources),
        "provider": (provider or "all").lower(),
        "generated_at": datetime.now(UTC).isoformat(),
    }


def snapshot_providers() -> dict[str, int]:
    """Return ``{provider: resource_count}`` for the snapshot."""
    from sqlalchemy import func

    from reaper.engine.models.resources import CloudResource, SessionLocal

    db = SessionLocal()
    try:
        rows = (
            db.query(CloudResource.provider, func.count(CloudResource.id))
            .group_by(CloudResource.provider)
            .all()
        )
        return dict(rows)
    finally:
        db.close()
