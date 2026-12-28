import hashlib
import hmac
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

from reaper.services import approvals


class ApprovalLifecycleTestCase(unittest.TestCase):
    def setUp(self):
        self.approval = approvals.create_approval(
            title="Delete 3 zombie disks",
            message="Reap unattached disks older than 30 days",
            resource_id="disk-123",
            resource_type="Disk",
            estimated_savings=142.50,
            requested_by="test",
        )

    def test_create_and_get(self):
        self.assertEqual(self.approval["status"], "pending")
        fetched = approvals.get_approval(self.approval["approval_id"])
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched["title"], "Delete 3 zombie disks")

    def test_provider_field_recorded_and_displayed(self):
        ap = approvals.create_approval(
            title="Stop idle EC2", message="t3.micro idle 14d", provider="aws"
        )
        self.assertEqual(ap["provider"], "aws")
        meta_text = json.dumps(approvals.build_slack_blocks(ap))
        self.assertIn("aws", meta_text)
        card_text = json.dumps(approvals.build_teams_card(ap, "https://cb"))
        self.assertIn("aws", card_text)

    def test_list_pending_hides_token(self):
        pending = approvals.list_pending()
        match = [p for p in pending if p["approval_id"] == self.approval["approval_id"]]
        self.assertEqual(len(match), 1)
        self.assertNotIn("token", match[0])

    def test_unknown_approval_rejected(self):
        ok, payload = approvals.decide_approval("nope", "tok", "approve")
        self.assertFalse(ok)
        self.assertEqual(payload["status"], "error")

    def test_wrong_token_rejected(self):
        ok, payload = approvals.decide_approval(
            self.approval["approval_id"], "wrong-token", "approve"
        )
        self.assertFalse(ok)
        self.assertIn("token", payload["message"].lower())
        # still pending after failed attempt
        self.assertEqual(approvals.get_approval(self.approval["approval_id"])["status"], "pending")

    def test_invalid_decision_rejected(self):
        ok, payload = approvals.decide_approval(
            self.approval["approval_id"], self.approval["token"], "maybe"
        )
        self.assertFalse(ok)
        self.assertIn("approve", payload["message"].lower())

    def test_reject_flow(self):
        ok, payload = approvals.decide_approval(
            self.approval["approval_id"],
            self.approval["token"],
            "reject",
            actor="slack:user-1",
        )
        self.assertTrue(ok)
        self.assertEqual(payload["status"], "success")
        self.assertEqual(payload["decision"], "reject")
        rec = approvals.get_approval(self.approval["approval_id"])
        self.assertEqual(rec["status"], "rejected")
        self.assertEqual(rec["decided_by"], "slack:user-1")
        self.assertFalse(payload["result"]["executed"])

    def test_double_decision_blocked(self):
        approvals.decide_approval(
            self.approval["approval_id"], self.approval["token"], "reject"
        )
        ok, payload = approvals.decide_approval(
            self.approval["approval_id"], self.approval["token"], "approve"
        )
        self.assertFalse(ok)
        self.assertIn("already", payload["message"].lower())

    def test_approve_without_resource_id_is_audit_only(self):
        ap = approvals.create_approval(title="Audit only", message="No resource attached")
        ok, payload = approvals.decide_approval(
            ap["approval_id"], ap["token"], "approve", actor="teams:user-2"
        )
        self.assertTrue(ok)
        self.assertEqual(payload["status"], "success")
        self.assertFalse(payload["result"]["executed"])
        rec = approvals.get_approval(ap["approval_id"])
        self.assertEqual(rec["status"], "approved")


class SlackSignatureTestCase(unittest.TestCase):
    def test_valid_signature(self):
        signing_key = "signing-secret"
        body = b'{"type":"block_actions"}'
        ts = str(int(time.time()))
        basestring = f"v0:{ts}:{body.decode()}"
        digest = hmac.new(signing_key.encode(), basestring.encode(), hashlib.sha256).hexdigest()
        sig = f"v0={digest}"
        self.assertTrue(
            approvals.verify_slack_signature(body, ts, sig, signing_key)
        )

    def test_invalid_signature(self):
        self.assertFalse(
            approvals.verify_slack_signature(b"{}", str(int(time.time())), "v0=bad", "secret")
        )

    def test_stale_timestamp_rejected(self):
        body = b"{}"
        ts = str(int(time.time()) - 600)
        basestring = f"v0:{ts}:{body.decode()}"
        digest = hmac.new(b"secret", basestring.encode(), hashlib.sha256).hexdigest()
        self.assertFalse(
            approvals.verify_slack_signature(body, ts, f"v0={digest}", "secret")
        )

    def test_missing_inputs_rejected(self):
        self.assertFalse(approvals.verify_slack_signature(b"{}", "", "", ""))


class MessagePayloadTestCase(unittest.TestCase):
    def setUp(self):
        self.approval = approvals.create_approval(
            title="Resize VM",
            message="Downsize Standard_D4s to D2s",
            estimated_savings=70.0,
        )

    def test_slack_blocks_have_approve_reject_actions(self):
        blocks = approvals.build_slack_blocks(self.approval)
        actions = [b for b in blocks if b.get("type") == "actions"]
        self.assertEqual(len(actions), 1)
        buttons = actions[0]["elements"]
        self.assertEqual(len(buttons), 2)
        values = [json.loads(b["value"]) for b in buttons]
        self.assertEqual({v["decision"] for v in values}, {"approve", "reject"})
        for v in values:
            self.assertEqual(v["approval_id"], self.approval["approval_id"])
            self.assertEqual(v["token"], self.approval["token"])

    def test_teams_card_has_http_post_actions(self):
        card = approvals.build_teams_card(self.approval, "https://example.com/cb")
        self.assertEqual(card["@type"], "MessageCard")
        actions = card["potentialAction"]
        self.assertEqual(len(actions), 2)
        for a in actions:
            self.assertEqual(a["@type"], "HttpPOST")
            body = json.loads(a["body"])
            self.assertEqual(body["approval_id"], self.approval["approval_id"])
            self.assertIn(body["decision"], ("approve", "reject"))

    def test_send_without_webhook_returns_false(self):
        self.assertFalse(approvals.send_slack_approval("", self.approval))
        self.assertFalse(approvals.send_slack_approval("YOUR_WEBHOOK_URL", self.approval))
        self.assertFalse(approvals.send_teams_approval("", self.approval, "https://cb"))


if __name__ == "__main__":
    unittest.main()
