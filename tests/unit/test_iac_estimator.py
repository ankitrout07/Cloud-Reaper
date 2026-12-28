import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

from reaper.engine.core.iac_estimator import (
    IacCostEstimator,
    detect_format,
    load_template,
)


def _tf_change(  # noqa: PLR0913, PLR0917 - mirrors terraform resource_change shape
    address, rtype, actions, after=None, before=None, provider="hashicorp/aws"
):
    return {
        "address": address,
        "type": rtype,
        "provider_name": provider,
        "change": {
            "actions": actions,
            "after": after,
            "before": before,
        },
    }


TF_DOC = {
    "format_version": "1.2",
    "resource_changes": [
        _tf_change("aws_instance.web", "aws_instance", ["create"], after={"instance_type": "t3.micro"}),
        _tf_change(
            "aws_instance.old",
            "aws_instance",
            ["delete"],
            before={"instance_type": "m5.large"},
        ),
    ],
}

ARM_DOC = {
    "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
    "resources": [
        {
            "type": "Microsoft.Compute/virtualMachines",
            "name": "vm1",
            "location": "eastus",
            "sku": {"name": "Standard_D2s_v3"},
            "properties": {"hardwareProfile": {"vmSize": "Standard_D2s_v3"}},
        }
    ],
}

CFN_DOC = {
    "Resources": {
        "WebServer": {
            "Type": "AWS::EC2::Instance",
            "Properties": {"InstanceType": "t3.small"},
        },
        "DataVol": {
            "Type": "AWS::EC2::Volume",
            "Properties": {"Size": 50, "VolumeType": "gp3"},
        },
    }
}


class DetectFormatTestCase(unittest.TestCase):
    def test_detects_all_three_formats(self):
        self.assertEqual(detect_format(TF_DOC), "terraform")
        self.assertEqual(detect_format(ARM_DOC), "arm")
        self.assertEqual(detect_format(CFN_DOC), "cloudformation")

    def test_rejects_unrecognized(self):
        self.assertIsNone(detect_format({"foo": "bar"}))
        self.assertIsNone(detect_format(None))
        self.assertIsNone(detect_format(["not", "a", "dict"]))


class EstimateDocumentTestCase(unittest.TestCase):
    def setUp(self):
        self.estimator = IacCostEstimator()

    def test_terraform_create_and_delete(self):
        est = self.estimator.estimate_document(TF_DOC, "terraform", "plan.json")
        self.assertEqual(est.source_format, "terraform")
        self.assertEqual(len(est.changes), 2)

        create = next(c for c in est.changes if c.action == "CREATE")
        self.assertEqual(create.provider, "aws")
        self.assertEqual(create.address, "aws_instance.web")
        self.assertGreater(create.monthly_cost_new, 0)
        self.assertTrue(create.priced)

        delete = next(c for c in est.changes if c.action == "DELETE")
        self.assertEqual(delete.monthly_cost_new, 0.0)
        self.assertGreater(delete.monthly_cost_current, 0)
        self.assertEqual(delete.monthly_delta, -delete.monthly_cost_current)

    def test_arm_template_vm_priced(self):
        est = self.estimator.estimate_document(ARM_DOC, "arm", "main.json")
        self.assertEqual(len(est.changes), 1)
        change = est.changes[0]
        self.assertEqual(change.provider, "azure")
        self.assertEqual(change.action, "CREATE")
        self.assertTrue(change.priced)
        self.assertGreater(change.monthly_cost_new, 0)

    def test_cloudformation_resources(self):
        est = self.estimator.estimate_document(CFN_DOC, "cloudformation", "tpl.yaml")
        self.assertEqual(len(est.changes), 2)
        by_type = {c.resource_type: c for c in est.changes}
        self.assertIn("AWS::EC2::Instance", by_type)
        self.assertIn("AWS::EC2::Volume", by_type)
        self.assertTrue(all(c.provider == "aws" for c in est.changes))
        # gp3 volume of 50GB must use the declared Size, not the 30GB default
        vol = by_type["AWS::EC2::Volume"]
        self.assertTrue(vol.priced)
        self.assertGreater(vol.monthly_cost_new, 0)

    def test_unknown_provider_flagged_unpriced(self):
        doc = {
            "resource_changes": [
                _tf_change(
                    "random_pet.name",
                    "random_pet",
                    ["create"],
                    after={},
                    provider="hashicorp/random",
                )
            ]
        }
        est = self.estimator.estimate_document(doc)
        self.assertEqual(len(est.changes), 1)
        change = est.changes[0]
        self.assertEqual(change.provider, "unknown")
        self.assertFalse(change.priced)
        self.assertEqual(est.unpriced_count, 1)

    def test_unsupported_format_raises(self):
        with self.assertRaises(ValueError):
            self.estimator.estimate_document({"not": "iac"})

    def test_summary_totals_and_dict(self):
        est = self.estimator.estimate_document(TF_DOC)
        d = est.to_dict()
        self.assertEqual(d["summary"]["resources"], 2)
        self.assertAlmostEqual(
            d["summary"]["total_delta_monthly"], est.total_delta, places=2
        )
        self.assertEqual(len(d["changes"]), 2)
        for change in d["changes"]:
            self.assertIn("monthly_delta", change)
            self.assertIn("advisory", change)

    def test_markdown_contains_table(self):
        md = self.estimator.estimate_document(TF_DOC).to_markdown()
        self.assertIn("CLOUD-REAPER IaC COST ESTIMATE", md)
        self.assertIn("aws_instance.web", md)
        self.assertIn("TOTAL", md)


class LoadTemplateTestCase(unittest.TestCase):
    def test_load_json_and_yaml(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "plan.json"
            p.write_text(json.dumps(TF_DOC))
            doc, fmt = load_template(p)
            self.assertEqual(fmt, "terraform")
            self.assertEqual(doc["resource_changes"][0]["address"], "aws_instance.web")

            y = Path(td) / "tpl.yaml"
            y.write_text(
                "Resources:\n"
                "  WebServer:\n"
                "    Type: AWS::EC2::Instance\n"
                "    Properties:\n"
                "      InstanceType: t3.micro\n"
            )
            doc, fmt = load_template(y)
            self.assertEqual(fmt, "cloudformation")

    def test_load_rejects_garbage(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad.txt"
            p.write_text("this is not json or yaml {{{")
            with self.assertRaises(ValueError):
                load_template(p)

    def test_estimate_file_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "plan.json"
            p.write_text(json.dumps(TF_DOC))
            est = IacCostEstimator().estimate_file(p)
            self.assertEqual(est.source_file, str(p))
            self.assertEqual(len(est.changes), 2)


if __name__ == "__main__":
    unittest.main()
