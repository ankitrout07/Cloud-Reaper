import importlib
import json
import sys
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from reaper.engine.models.resources import ActionLog, CloudResource, CostHistory, SessionLocal
from reaper.services.pusher import DataPusher
from reaper.web.app_async import app, settings_state


@pytest.mark.asyncio
async def test_architect_estimate_calls_generate_blueprint():
    transport = ASGITransport(app=app)
    fake_bp = {"nodes": [{"id": "vm1", "type": "compute"}], "edges": []}
    fake_calc = {"total_monthly_cost": 42.0, "components": [{"id": "vm1", "monthly_cost": 42.0}]}

    with (
        patch("reaper.web.app_async.architect_manager.generate_blueprint", return_value=fake_bp) as mock_bp,
        patch("reaper.web.app_async.resolve_component_costs", return_value=fake_calc) as mock_cost,
    ):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/architect/estimate",
                json={"prompt": "2 web VMs", "provider": "azure", "region": "eastus"},
            )

    assert resp.status_code == 200
    body = resp.json()
    assert body["total_monthly_cost"] == 42.0
    mock_bp.assert_called_once()
    mock_cost.assert_called_once_with(fake_bp, "azure", "eastus")


def test_data_pusher_local_db_writes_valid_models():
    pusher = DataPusher(backend="local")
    ok = pusher.push_savings("azure", 19.75, resource_id=None, action_type="SAVINGS_PUSH", metadata={"source": "test"})
    assert ok is True

    with SessionLocal() as sess:
        cost_row = (
            sess.query(CostHistory)
            .filter(CostHistory.cost_type == "SAVINGS")
            .order_by(CostHistory.id.desc())
            .first()
        )
        assert cost_row is not None
        assert float(cost_row.cost) == pytest.approx(-19.75)

        log_row = (
            sess.query(ActionLog)
            .filter(ActionLog.action_type == "SAVINGS_PUSH")
            .order_by(ActionLog.id.desc())
            .first()
        )
        assert log_row is not None
        details = json.loads(log_row.details)
        assert details["provider"] == "azure"
        assert details["amount"] == pytest.approx(19.75)


@pytest.mark.asyncio
async def test_webhook_accepts_legacy_and_standard_payloads():
    transport = ASGITransport(app=app)
    with (
        patch("reaper.web.metrics_router.send_discord_alert", return_value=True) as mock_discord,
        patch("reaper.web.metrics_router.send_slack_alert", return_value=True) as mock_slack,
    ):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.post(
                "/api/v1/finops/test-webhook",
                json={"discord_webhook_url": "https://discord.example/hook"},
            )
            r2 = await client.post(
                "/api/v1/finops/test-webhook",
                json={"slack_webhook_url": "https://hooks.slack.example/abc"},
            )
            r3 = await client.post(
                "/api/v1/finops/test-webhook",
                json={"platform": "slack", "webhook_url": "https://hooks.slack.example/xyz"},
            )

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 200
    mock_discord.assert_called_once()
    assert mock_slack.call_count == 2


@pytest.mark.asyncio
async def test_webhook_uses_settings_state_fallback_when_empty_body():
    transport = ASGITransport(app=app)
    prev = settings_state.get("slack_webhook_url")
    settings_state["slack_webhook_url"] = "https://hooks.slack.example/configured"
    try:
        with patch("reaper.web.metrics_router.send_slack_alert", return_value=True) as mock_slack:
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post("/api/v1/finops/test-webhook", json={})
        assert resp.status_code == 200
        mock_slack.assert_called_once()
    finally:
        if prev is None:
            settings_state.pop("slack_webhook_url", None)
        else:
            settings_state["slack_webhook_url"] = prev


@pytest.mark.asyncio
async def test_telemetry_insights_reads_cloud_resource_snapshot():
    res_id = "test-telemetry-vm-wiring"
    with SessionLocal() as sess:
        sess.merge(
            CloudResource(
                id=res_id,
                provider="azure",
                resource_type="virtual_machines",
                region="eastus",
                cost_attributes={"name": "vm-tele", "private_ip": "10.0.0.9", "monthly_cost": 80.0},
            )
        )
        sess.commit()

    transport = ASGITransport(app=app)
    with patch("reaper.web.metrics_router.analyzer.analyze_compute_waste_index", return_value=[{"resource_id": res_id}]) as mock_an:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/v1/finops/telemetry-insights")

    assert resp.status_code == 200
    called_inv = mock_an.call_args[0][0]
    assert any(item["resource_id"] == res_id and item["private_ip"] == "10.0.0.9" for item in called_inv)


@pytest.mark.asyncio
async def test_dismiss_persists_and_exports_honor_filters_and_category():
    res_keep = "test-export-other-keep"
    res_dismiss = "test-export-other-dismiss"
    with SessionLocal() as sess:
        for rid, name, status in [
            (res_keep, "keep-me", "Orphaned"),
            (res_dismiss, "dismiss-me", "Idle"),
        ]:
            sess.merge(
                CloudResource(
                    id=rid,
                    provider="azure",
                    resource_type="custom_unmapped_type",
                    region="eastus",
                    cost_attributes={"name": name, "status": status},
                )
            )
        sess.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        d_resp = await client.post(
            "/api/resources/dismiss",
            json={"resource_id": res_dismiss, "reason": "Verified cleanup"},
        )
        assert d_resp.status_code == 200

        with SessionLocal() as sess:
            refreshed = sess.get(CloudResource, res_dismiss)
            assert refreshed is not None
            assert refreshed.cost_attributes.get("dismissed") is True
            assert refreshed.cost_attributes.get("dismiss_reason") == "Verified cleanup"

        csv_resp = await client.get("/api/resources/export/csv?status=Orphaned")
        assert csv_resp.status_code == 200
        csv_text = csv_resp.text
        assert res_keep in csv_text
        assert "other_resources" in csv_text
        assert res_dismiss not in csv_text

        json_resp = await client.get("/api/resources/export/json?status=Orphaned")
        assert json_resp.status_code == 200
        lines = [json.loads(line) for line in json_resp.text.strip().splitlines() if line.strip()]
        matching = [row for row in lines if row["id"] == res_keep]
        assert matching and matching[0]["category"] == "other_resources"
        assert all(row["id"] != res_dismiss for row in lines)


def test_go_stream_bridge_env_configuration(monkeypatch):
    monkeypatch.setenv("GO_BRIDGE_HOST", "go-bridge")
    monkeypatch.setenv("GO_BRIDGE_PORT", "7099")
    monkeypatch.delenv("REAPER_GO_BRIDGE_PORT", raising=False)
    mod_name = "reaper.integrations.go_stream_bridge"
    mod = importlib.reload(sys.modules.get(mod_name) or importlib.import_module(mod_name))
    try:
        assert mod._BRIDGE_BASE == "http://go-bridge:7099"
        assert mod._STREAM_BASE == "http://go-bridge:7099/stream"
    finally:
        monkeypatch.delenv("GO_BRIDGE_HOST", raising=False)
        monkeypatch.delenv("GO_BRIDGE_PORT", raising=False)
        importlib.reload(mod)
