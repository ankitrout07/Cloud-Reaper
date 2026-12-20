"""Tests for the shared web-layer dependencies introduced for the audit fixes.

Covers:
  - ``require_mutation_auth`` (API-token path, first-run open path, deny path)
  - ``compat.jsonify`` shim semantics
  - ``AppSetting`` model persistence round-trip
"""

from __future__ import annotations

import asyncio
import json

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.requests import Request

from reaper.web.compat import jsonify
from reaper.web.deps import require_mutation_auth


def _request(headers: dict[str, str] | None = None) -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/test",
            "headers": raw,
            "query_string": b"",
        }
    )


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


class TestRequireMutationAuth:
    def test_allows_when_no_token_and_no_vault(self, monkeypatch):
        monkeypatch.delenv("REAPER_API_TOKEN", raising=False)
        # Vault not configured in test env → first-run/dev mode allows.
        result = _run(require_mutation_auth(_request()))
        assert result is None

    def test_denies_without_token_when_api_token_configured(self, monkeypatch):
        monkeypatch.setenv("REAPER_API_TOKEN", "sekrit")
        result = _run(require_mutation_auth(_request()))
        assert result is not None
        assert result.status_code == 403
        body = json.loads(result.body)
        assert body["code"] == "AUTH_REQUIRED"

    def test_allows_with_matching_api_key(self, monkeypatch):
        monkeypatch.setenv("REAPER_API_TOKEN", "sekrit")
        req = _request({"X-API-Key": "sekrit"})
        assert _run(require_mutation_auth(req)) is None

    def test_allows_with_bearer_token(self, monkeypatch):
        monkeypatch.setenv("REAPER_API_TOKEN", "sekrit")
        req = _request({"Authorization": "Bearer sekrit"})
        assert _run(require_mutation_auth(req)) is None

    def test_denies_with_wrong_token(self, monkeypatch):
        monkeypatch.setenv("REAPER_API_TOKEN", "sekrit")
        req = _request({"X-API-Key": "wrong"})
        result = _run(require_mutation_auth(req))
        assert result is not None and result.status_code == 403


class TestJsonify:
    def test_dict_payload(self):
        resp = jsonify({"status": "ok", "n": 1})
        assert resp.status_code == 200
        assert json.loads(resp.body) == {"status": "ok", "n": 1}

    def test_kwargs_payload_with_status(self):
        resp = jsonify(status="success", status_code=201)
        assert resp.status_code == 201
        assert json.loads(resp.body) == {"status": "success"}

    def test_empty_call(self):
        resp = jsonify()
        assert json.loads(resp.body) == {}


class TestAppSettingPersistence:
    def test_round_trip(self, tmp_path):
        from reaper.engine.models.resources import AppSetting

        engine = create_engine(f"sqlite:///{tmp_path}/settings.db")
        AppSetting.__table__.create(engine)
        session_factory = sessionmaker(bind=engine)
        db = session_factory()
        try:
            row = AppSetting(key="ui_settings", value={"currency": "EUR"})
            db.add(row)
            db.commit()

            loaded = db.get(AppSetting, "ui_settings")
            assert loaded is not None
            assert loaded.value["currency"] == "EUR"

            loaded.value = {"currency": "USD", "budget_threshold": 100}
            db.commit()
            db.expire_all()
            reloaded = db.get(AppSetting, "ui_settings")
            assert reloaded.value == {"currency": "USD", "budget_threshold": 100}
        finally:
            db.close()
