"""Provider-agnostic infrastructure topology API.

Serves the Cytoscape.js graph envelope built from the ``resources``
snapshot table, so the Topology visualizer works for Azure, AWS, GCP, and
Kubernetes — not just Azure (which remains available via the Go bridge
``/api/v1/topology/*`` live-scan endpoints).
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request

from reaper.engine.telemetry.topology import build_topology, snapshot_providers
from reaper.utils.error_handler import get_logger

logger = get_logger(__name__)

topology_router = APIRouter(tags=["topology"])

_VALID_PROVIDERS = {"azure", "aws", "gcp", "k8s", "all", ""}


@topology_router.get("/api/topology/providers")
async def topology_providers():
    """List providers present in the resource snapshot with counts."""
    try:
        counts = await asyncio.to_thread(snapshot_providers)
        return {"status": "success", "providers": counts}
    except Exception as e:
        logger.error(f"topology providers failed: {e}")
        return {"status": "error", "providers": {}, "message": str(e)}


@topology_router.get("/api/topology/graph")
async def topology_graph(request: Request):
    """Cytoscape.js element graph for the resource snapshot.

    Query params:
        provider — azure | aws | gcp | k8s | all (default: all)
    """
    provider = (request.query_params.get("provider") or "").strip().lower()
    if provider not in _VALID_PROVIDERS:
        return {
            "status": "error",
            "message": f"Unsupported provider '{provider}'. Use azure|aws|gcp|k8s|all.",
        }
    provider = None if provider in ("", "all") else provider

    try:
        graph = await asyncio.to_thread(build_topology, provider)
        return {"status": "success", **graph}
    except Exception as e:
        logger.error(f"topology graph build failed: {e}")
        return {
            "status": "error",
            "elements": [],
            "node_count": 0,
            "edge_count": 0,
            "message": str(e),
        }
