import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

from fastapi.testclient import TestClient

from reaper.web.app_async import app
from reaper.web.metrics_router import _grafana_dashboard_path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DASHBOARD_PATH = REPO_ROOT / "grafana" / "dashboards" / "cloud-reaper.json"


class GrafanaDashboardAssetTestCase(unittest.TestCase):
    """Validate the bundled Grafana dashboard JSON structure."""

    def test_dashboard_file_exists_and_is_valid_json(self):
        self.assertTrue(DASHBOARD_PATH.is_file(), f"Missing {DASHBOARD_PATH}")
        with DASHBOARD_PATH.open() as f:
            dashboard = json.load(f)

        self.assertEqual(dashboard["title"], "Cloud-Reaper FinOps Overview")
        self.assertEqual(dashboard["uid"], "cloud-reaper-finops")
        self.assertGreaterEqual(dashboard["schemaVersion"], 30)
        self.assertTrue(dashboard["panels"], "Dashboard must contain panels")

    def test_all_panels_have_required_fields(self):
        with DASHBOARD_PATH.open() as f:
            dashboard = json.load(f)

        for panel in dashboard["panels"]:
            self.assertIn("id", panel)
            self.assertIn("type", panel)
            self.assertIn("title", panel)
            self.assertIn("gridPos", panel)

    def test_prometheus_targets_reference_known_metrics(self):
        """Every PromQL expression should reference a metric Cloud-Reaper or
        standard node exporters actually emit."""
        known_metrics = {
            "cloud_reaper_savings",
            "node_cpu_seconds_total",
            "node_memory_MemAvailable_bytes",
            "node_memory_MemTotal_bytes",
            "up",
        }
        with DASHBOARD_PATH.open() as f:
            dashboard = json.load(f)

        def walk_panels(panels):
            for panel in panels:
                yield panel
                yield from walk_panels(panel.get("panels", []))

        exprs = []
        for panel in walk_panels(dashboard["panels"]):
            for target in panel.get("targets", []):
                if "expr" in target:
                    exprs.append(target["expr"])

        self.assertTrue(exprs, "Dashboard should contain at least one PromQL target")
        for expr in exprs:
            referenced = {token for token in known_metrics if token in expr}
            # Each expr must mention at least one known metric family
            self.assertTrue(
                referenced,
                f"PromQL expression references no known metric: {expr}",
            )


class GrafanaDashboardEndpointTestCase(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_grafana_dashboard_endpoint_serves_json(self):
        response = self.client.get("/api/v1/finops/grafana-dashboard")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/json")
        self.assertIn(
            "cloud-reaper-grafana-dashboard.json",
            response.headers.get("content-disposition", ""),
        )

        payload = response.json()
        self.assertEqual(payload["title"], "Cloud-Reaper FinOps Overview")
        self.assertEqual(payload["uid"], "cloud-reaper-finops")
        self.assertTrue(payload["panels"])

    def test_dashboard_path_resolver_finds_asset(self):
        path = _grafana_dashboard_path()
        self.assertIsNotNone(path)
        self.assertTrue(path.is_file())
        self.assertEqual(path.name, "cloud-reaper.json")


if __name__ == "__main__":
    unittest.main()
