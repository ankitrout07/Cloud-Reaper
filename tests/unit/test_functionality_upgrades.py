from __future__ import annotations

import asyncio
import os
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from reaper.engine.ai_backends.manager import (
    AIBackendManager,
    EnsembleGenerationBackend,
    GeminiGenerationBackend,
    OpenAIGenerationBackend,
)
from reaper.engine.copilot.engine import AnomalyTriager, KnapsackCopilotEngine
from reaper.engine.core.scheduler import FinOpsPipeline
from reaper.engine.models.resources import CloudConnection, CloudResource, SessionLocal
from reaper.integrations.go_websocket import WebSocketClient
from reaper.web.app_async import _fetch_active_cpu_average, app


def test_cost_optimization_snapshot_analysis():
    """POST /api/cost-optimization/analyze works on DB snapshot without ImportError/NameError."""
    with SessionLocal() as db:
        db.merge(
            CloudResource(
                id="aws-ec2-test-idle-1",
                provider="aws",
                resource_type="ec2",
                region="us-east-1",
                cost_attributes={
                    "name": "idle-worker-1",
                    "sku": "t3.medium",
                    "status": "Idle",
                    "cpu_utilization": 3.0,
                    "memory_utilization": 15.0,
                    "estimated_cost": 30.37,
                },
            )
        )
        db.commit()

    client = TestClient(app)
    resp = client.post(
        "/api/cost-optimization/analyze",
        json={"provider": "aws", "source": "snapshot"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "success"
    assert data["source"] == "snapshot"
    assert data["analyzed_resources"] >= 1
    assert "summary" in data


def test_context_switch_imports_set_cloud_env():
    """GET /api/context/switch activates stored provider without NameError on _set_cloud_env."""
    with SessionLocal() as db:
        db.query(CloudConnection).filter_by(connection_name="test-aws-ctx").delete()
        db.add(
            CloudConnection(
                provider_type="aws",
                connection_name="test-aws-ctx",
                credentials={
                    "access_key_id": "AKIATEST",
                    "secret_access_key": "secret",
                    "region": "us-east-1",
                },
                is_active=False,
            )
        )
        db.commit()

    client = TestClient(app)
    resp = client.get("/api/context/switch?provider=aws")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "success"
    assert data["provider"] == "aws"


def test_finops_routed_endpoints():
    """Verify spot-prediction, k8s bin-packing/hibernation, and ai-tokens routes respond."""
    client = TestClient(app)

    r_spot = client.get("/api/finops/spot-prediction?instance_id=vm-1&region=eastus")
    assert r_spot.status_code == 200
    assert r_spot.json()["status"] == "success"
    assert "prediction" in r_spot.json()

    r_bp = client.get("/api/finops/k8s/bin-packing")
    assert r_bp.status_code == 200
    assert r_bp.json()["status"] == "success"
    assert isinstance(r_bp.json()["bin_packing"], list)

    r_hib = client.get("/api/finops/k8s/hibernation")
    assert r_hib.status_code == 200
    assert r_hib.json()["status"] == "success"
    assert isinstance(r_hib.json()["hibernation"], list)

    r_ai = client.get("/api/finops/ai-tokens")
    assert r_ai.status_code == 200
    assert r_ai.json()["status"] == "success"
    assert "allocations" in r_ai.json()


def test_websocket_client_get_connected_clients():
    """WebSocketClient.get_connected_clients queries Go HTTP /api/ws/clients endpoint."""
    client = WebSocketClient(host="127.0.0.1", port=7072)
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"clients": [{"id": "c1", "room": "metrics"}], "count": 1}

    mock_http = AsyncMock()
    mock_http.__aenter__.return_value = mock_http
    mock_http.__aexit__.return_value = False
    mock_http.get.return_value = mock_resp

    with patch("reaper.integrations.go_websocket.httpx.AsyncClient", return_value=mock_http):
        clients = asyncio.run(client.get_connected_clients())

    assert clients == [{"id": "c1", "room": "metrics"}]
    mock_http.get.assert_awaited_once_with("http://127.0.0.1:7072/api/ws/clients")


def test_scheduler_commitment_management_uses_baseline():
    """FinOpsPipeline._stage_commitment_management computes coverage and excludes shutdowns."""
    pipeline = FinOpsPipeline(price_book={"Standard_D4s_v3": 0.20, "Standard_D2s_v3": 0.10})
    telemetry = [
        {
            "id": "vm-prod-steady",
            "name": "prod-api-01",
            "sku": "Standard_D4s_v3",
            "tags": {"environment": "production"},
            "cpu_history": [55.0] * 7,
            "memory_history": [60.0] * 7,
            "iops": 120,
            "network_throughput": 50,
        },
        {
            "id": "vm-dev-idle",
            "name": "dev-idle-01",
            "sku": "Standard_D2s_v3",
            "tags": {"env": "dev"},
            "cpu_history": [2.0] * 7,
            "memory_history": [10.0] * 7,
            "iops": 10,
            "network_throughput": 5,
        },
    ]
    res = pipeline.execute_pipeline(telemetry_data=telemetry, provider="azure", lookback_days=7)
    assert res["pipeline_status"] == "completed"
    insights = res["stages"]["commitment_management"]["commitment_insights"]
    assert insights["avoided_capital_waste"] is True
    assert "coverage_percentage" in insights
    assert "eligible_hourly_spend" in insights


def test_ai_backend_manager_and_copilot_offline_fallback():
    """AIBackendManager wires concrete backends and Copilot/Triager work offline."""
    with patch.dict(
        os.environ,
        {
            "AI_BACKEND": "ensemble",
            "GEMINI_API_KEY": "fake-gemini",
            "OPENAI_API_KEY": "fake-openai",
        },
        clear=False,
    ):
        mgr = AIBackendManager()
        assert isinstance(mgr.get_generation_backend(), EnsembleGenerationBackend)
        assert mgr.get_embedding_backend() is not None
        assert mgr.get_backend_info()["generation_backend"]["provider"] == "ensemble"

    with patch.dict(
        os.environ,
        {"AI_BACKEND": "openai", "GEMINI_API_KEY": "", "OPENAI_API_KEY": "fake-openai"},
        clear=False,
    ):
        mgr_oai = AIBackendManager()
        assert isinstance(mgr_oai.get_generation_backend(), OpenAIGenerationBackend)

    with patch.dict(
        os.environ,
        {"AI_BACKEND": "gemini", "GEMINI_API_KEY": "fake-gemini", "OPENAI_API_KEY": ""},
        clear=False,
    ):
        mgr_gem = AIBackendManager()
        assert isinstance(mgr_gem.get_generation_backend(), GeminiGenerationBackend)

    with patch.dict(
        os.environ,
        {"AI_BACKEND": "gemini", "GEMINI_API_KEY": "", "OPENAI_API_KEY": ""},
        clear=False,
    ):
        copilot = KnapsackCopilotEngine()
        bp = copilot.compile_max_performance_infrastructure("aws", "api server", 100.0)
        assert bp.calculated_total_cost <= 100.0
        assert len(bp.infrastructure_components) >= 1

        triager = AnomalyTriager()
        playbook = triager.generate_triage_playbook("AmazonEC2", 420.50, "+180%")
        assert "AmazonEC2" in playbook


def test_fetch_active_cpu_average_snapshot_fallback():
    """_fetch_active_cpu_average reads snapshot CPU for non-Azure active providers."""
    with SessionLocal() as db:
        db.merge(
            CloudResource(
                id="gcp-vm-metrics-1",
                provider="gcp",
                resource_type="compute",
                region="us-central1",
                cost_attributes={"name": "gcp-1", "cpu_utilization": 42.0},
            )
        )
        db.commit()

    with patch.dict("reaper.web.app_async.PROVIDER_AUTH_STATE", {"provider": "gcp"}):
        avg = _fetch_active_cpu_average()
        assert avg is not None
        assert avg > 0
