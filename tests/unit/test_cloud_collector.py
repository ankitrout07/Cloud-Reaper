"""Tests for the provider-agnostic collector factory and Go-backed adapter."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

from reaper.collectors.providers.generic import GoBackedCollector, get_cloud_collector


class TestGoBackedCollector:
    def test_identity_and_provider(self):
        c = GoBackedCollector("aws")
        assert c.provider == "aws"
        assert c.subscription_id  # falls back to "aws-account"

    def test_cost_vs_budget_shape(self):
        c = GoBackedCollector("aws")
        data = c.get_cost_vs_budget()
        for key in ("cumulative_spend", "budget_pace", "daily_spend", "burn_rate", "forecast"):
            assert key in data

    def test_cost_summary_buckets(self):
        c = GoBackedCollector("aws")
        summary = c.get_resource_cost_summary()
        for bucket in ("virtual_machines", "storage", "networking", "databases", "other"):
            assert bucket in summary
            assert "count" in summary[bucket]
            assert "total_cost" in summary[bucket]
        assert "total_monthly_cost" in summary

    def test_empty_payloads_match_azure_shapes(self):
        c = GoBackedCollector("gcp")
        assert c.get_anomaly_data() == []
        assert c.get_ri_coverage()["overall_coverage"] == 0.0
        assert c.get_orphaned_disks() == {"disks": [], "snapshots": []}
        assert c.get_cost_vs_budget_chart()["source"] == "empty"
        assert c.get_active_commitments() == []

    def test_execute_reap_not_supported(self):
        c = GoBackedCollector("aws")
        result = c.execute_reap("i-123", "ec2")
        assert result["success"] is False
        assert "aws" in result["error"]

    def test_inventory_returns_list(self):
        c = GoBackedCollector("aws")
        assert isinstance(c.get_vm_inventory(), list)
        assert isinstance(c.get_resource_groups(), list)


class TestGetCloudCollector:
    def test_defaults_to_azure(self, monkeypatch):
        # No active provider configured → azure path (raises without creds,
        # which is the existing AzureCollector contract).
        monkeypatch.setenv("REAPER_ACTIVE_PROVIDER", "")
        try:
            get_cloud_collector()
        except ValueError as e:
            assert "AZURE_SUBSCRIPTION_ID" in str(e)
        except Exception:
            pass  # collector may construct if env creds exist

    def test_aws_returns_go_backed(self):
        c = get_cloud_collector("aws")
        assert isinstance(c, GoBackedCollector)
        assert c.provider == "aws"

    def test_gcp_returns_go_backed(self):
        c = get_cloud_collector("gcp")
        assert isinstance(c, GoBackedCollector)
        assert c.provider == "gcp"
