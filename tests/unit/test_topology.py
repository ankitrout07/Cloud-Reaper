import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

from reaper.engine.telemetry.topology import (
    build_elements,
    count_elements,
    scope_for,
)


def _res(rid, provider, rtype, region="", attrs=None):
    return {
        "id": rid,
        "provider": provider,
        "resource_type": rtype,
        "region": region,
        "cost_attributes": attrs or {},
    }


class ScopeForTestCase(unittest.TestCase):
    def test_azure_groups_by_resource_group(self):
        res = _res(
            "/subscriptions/s/resourceGroups/prod-rg/providers/Microsoft.Compute/virtualMachines/vm1",
            "azure",
            "VirtualMachine",
        )
        scope_id, label, scope_type = scope_for("azure", res)
        self.assertEqual(scope_id, "azure:rg:prod-rg")
        self.assertEqual(label, "prod-rg")
        self.assertEqual(scope_type, "ResourceGroup")

    def test_azure_falls_back_to_region(self):
        res = _res("vm-no-rg", "azure", "VirtualMachine", region="eastus")
        scope_id, _label, scope_type = scope_for("azure", res)
        self.assertEqual(scope_id, "azure:region:eastus")
        self.assertEqual(scope_type, "Region")

    def test_aws_groups_by_account_from_arn(self):
        res = _res(
            "arn:aws:ec2:us-east-1:123456789012:instance/i-0abc",
            "aws",
            "EC2Instance",
            region="us-east-1",
        )
        scope_id, _label, scope_type = scope_for("aws", res)
        self.assertEqual(scope_id, "aws:account:123456789012")
        self.assertEqual(scope_type, "Account")

    def test_aws_falls_back_to_region(self):
        res = _res("i-0abc", "aws", "EC2Instance", region="eu-west-1")
        scope_id, _, scope_type = scope_for("aws", res)
        self.assertEqual(scope_id, "aws:region:eu-west-1")
        self.assertEqual(scope_type, "Region")

    def test_gcp_groups_by_region(self):
        res = _res("projects/p/zones/z/instances/vm", "gcp", "GCEInstance", region="us-central1")
        scope_id, _label, scope_type = scope_for("gcp", res)
        self.assertEqual(scope_id, "gcp:region:us-central1")
        self.assertEqual(scope_type, "Region")

    def test_gcp_groups_by_project_from_scraper_id(self):
        # Go GCP scraper emits ids like "gcp://<project>/<selfLink>"
        res = _res(
            "gcp://my-project/projects/my-project/zones/us-central1-a/instances/vm1",
            "gcp",
            "GCEInstance",
            region="us-central1",
        )
        scope_id, label, scope_type = scope_for("gcp", res)
        self.assertEqual(scope_id, "gcp:project:my-project")
        self.assertEqual(label, "my-project")
        self.assertEqual(scope_type, "Project")

    def test_k8s_groups_by_namespace(self):
        res = _res(
            "default/pod-1",
            "k8s",
            "KubernetesNode",
            attrs={"tags": {"namespace": "prod"}},
        )
        scope_id, _label, scope_type = scope_for("k8s", res)
        self.assertEqual(scope_id, "k8s:ns:prod")
        self.assertEqual(scope_type, "Namespace")


class BuildElementsTestCase(unittest.TestCase):
    def test_multi_provider_roots_and_grouping(self):
        resources = [
            _res(
                "/subscriptions/s/resourceGroups/rg1/providers/Microsoft.Compute/virtualMachines/vm1",
                "azure",
                "VirtualMachine",
                attrs={"name": "vm1"},
            ),
            _res(
                "/subscriptions/s/resourceGroups/rg1/providers/Microsoft.Compute/disks/d1",
                "azure",
                "ManagedDisk",
                attrs={"name": "d1"},
            ),
            _res(
                "arn:aws:ec2:us-east-1:123456789012:instance/i-1",
                "aws",
                "EC2Instance",
                region="us-east-1",
                attrs={"name": "web-1"},
            ),
            _res(
                "arn:aws:s3:::my-bucket",
                "aws",
                "S3Bucket",
                attrs={"name": "my-bucket"},
            ),
            _res("projects/p/instances/g1", "gcp", "GCEInstance", region="us-central1"),
        ]
        elements = build_elements(resources)
        nodes = [e["data"] for e in elements if not e["data"].get("source")]
        edges = [e["data"] for e in elements if e["data"].get("source")]

        # One cloud root per provider
        cloud_roots = {n["id"] for n in nodes if n.get("type") == "cloud"}
        self.assertEqual(cloud_roots, {"cloud-azure", "cloud-aws", "cloud-gcp"})

        # Azure RG scope groups both azure resources
        rg_nodes = [n for n in nodes if n["id"] == "azure:rg:rg1"]
        self.assertEqual(len(rg_nodes), 1)

        # Every resource node has a parent edge to a scope
        resource_nodes = {n["id"] for n in nodes if n.get("type") not in ("cloud", "ResourceGroup", "Region", "Account", "Namespace", "Cluster", "Project", "Referenced")}
        self.assertTrue(resource_nodes.issubset({e["source"] for e in edges if e["id"].startswith("edge-parent-")}))

        nodes_n, edges_n = count_elements(elements)
        self.assertEqual(nodes_n, len(nodes))
        self.assertEqual(edges_n, len(edges))

    def test_reaper_edges_become_dependency_edges(self):
        resources = [
            _res(
                "/subscriptions/s/resourceGroups/rg/providers/Microsoft.Compute/virtualMachines/vm",
                "azure",
                "VirtualMachine",
                attrs={"name": "vm", "tags": {"_reaper_edges": "/subscriptions/s/disks/d1,/subscriptions/s/nics/n1"}},
            ),
            _res("/subscriptions/s/disks/d1", "azure", "ManagedDisk", attrs={"name": "d1"}),
        ]
        elements = build_elements(resources)
        dep_edges = [
            e["data"]
            for e in elements
            if e["data"].get("id", "").startswith("edge-dep-")
        ]
        self.assertEqual(len(dep_edges), 2)
        self.assertTrue(all(e["source"].endswith("/vm") for e in dep_edges))

    def test_missing_dep_target_becomes_referenced_stub(self):
        # Azure NICs/disks are referenced via _reaper_edges but not scanned
        # as resources — they should render as stub nodes, not dangle.
        resources = [
            _res(
                "/subscriptions/s/resourceGroups/rg/providers/Microsoft.Compute/virtualMachines/vm",
                "azure",
                "VirtualMachine",
                attrs={"name": "vm", "tags": {"_reaper_edges": "/subscriptions/s/resourceGroups/rg/providers/Microsoft.Network/networkInterfaces/nic1"}},
            ),
        ]
        elements = build_elements(resources)
        nodes = {e["data"]["id"]: e["data"] for e in elements if not e["data"].get("source")}
        nic_id = "/subscriptions/s/resourceGroups/rg/providers/Microsoft.Network/networkInterfaces/nic1"
        self.assertIn(nic_id, nodes)
        self.assertEqual(nodes[nic_id]["type"], "Referenced")
        self.assertEqual(nodes[nic_id]["label"], "nic1")
        # Stub is parented into the same resource group scope as the VM
        parent_edges = [
            e["data"] for e in elements
            if e["data"].get("id") == f"edge-parent-{nic_id}"
        ]
        self.assertEqual(parent_edges[0]["target"], "azure:rg:rg")
        dep = [
            e["data"] for e in elements
            if e["data"].get("id") == f"edge-dep-/subscriptions/s/resourceGroups/rg/providers/Microsoft.Compute/virtualMachines/vm-{nic_id}"
        ]
        self.assertEqual(len(dep), 1)

    def test_dedup_and_empty(self):
        dup = _res("r1", "aws", "EC2Instance", region="us-east-1")
        elements = build_elements([dup, dict(dup)])
        resource_nodes = [
            e["data"] for e in elements
            if e["data"].get("id") == "r1" and not e["data"].get("source")
        ]
        self.assertEqual(len(resource_nodes), 1)
        self.assertEqual(build_elements([]), [])

    def test_envelope_shape(self):
        # build_topology hits the DB; test the envelope contract via a stubbed
        # iterator is covered by router tests — here verify count_elements math.
        elements = build_elements([_res("a", "aws", "EC2Instance", region="us-east-1")])
        nodes, edges = count_elements(elements)
        self.assertGreater(nodes, 0)
        self.assertGreater(edges, 0)


if __name__ == "__main__":
    unittest.main()
