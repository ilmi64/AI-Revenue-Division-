"""Read-only exact recovery diagnosis for protected retained profiles."""

from contextlib import redirect_stdout
from datetime import timedelta
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import test_occ_retained_dashboard as fixtures
from occ_durable_receipt_anchor import DurableReceiptAnchor
from occ_retained_dashboard import main, review_recovery_evidence
from occ_signed_visibility import ReceiptJournal, build_authenticated_visibility
from test_occ_receipt_anchor import LostAcknowledgement


AI, TRADING, NOW = fixtures.AI, fixtures.TRADING, fixtures.NOW


class RecoveryReviewTests(unittest.TestCase):
    def setUp(self):
        fixtures.RetainedDashboardTests.setUp(self)

    prove = fixtures.RetainedDashboardTests.prove
    initialize = fixtures.RetainedDashboardTests.initialize
    sign = fixtures.RetainedDashboardTests.sign
    review = fixtures.RetainedDashboardTests.review

    def diagnose(self, **changes):
        defaults = {"aevora_profile": self.files[AI], "trading_profile": self.files[TRADING], "now": NOW}
        return review_recovery_evidence(**{**defaults, **changes})

    def interrupt_one_receipt(self):
        config = self.configs[AI]
        pin = config["enrollment_pin"]
        authority = DurableReceiptAnchor(
            Path(config["authority_path"]), {AI: self.approval_keys[AI]}, {AI: pin},
        )
        journal = ReceiptJournal(Path(config["journal_path"]), AI, LostAcknowledgement(authority))
        wire = self.sign(AI, 2)
        view = build_authenticated_visibility(
            ai_revenue_wire=wire, trust_by_company={AI: self.trust[AI]}, journal_by_company={AI: journal},
            witnessed_enrollment_pins={AI: pin}, now=NOW,
        )
        self.assertEqual(view["companies"][AI]["input_status"], "REJECTED")
        self.assertEqual(authority.read(AI).count, 2)
        Path(config["wire_path"]).write_bytes(wire)

    def test_aligned_and_unconfigured_are_explicit(self):
        self.assertEqual(self.diagnose(trading_profile=None), {
            "mode": "offline_read_only", "operational_claim": False,
            "companies": {AI: {"recovery_evidence": "CHECKPOINTS_ALIGNED"},
                          TRADING: {"recovery_evidence": "NOT_CONFIGURED"}},
        })

    def test_exact_pending_candidate_stays_out_of_dashboard_without_mutating_stores(self):
        self.interrupt_one_receipt()
        before = [sha256(path.read_bytes()).hexdigest() for path in self.state]
        result = self.diagnose()
        self.assertEqual(result["companies"][AI]["recovery_evidence"], "EXACT_RECEIPT_REQUIRES_WITNESS")
        self.assertEqual(result["companies"][TRADING]["recovery_evidence"], "CHECKPOINTS_ALIGNED")
        self.assertEqual(self.review()["companies"][AI]["input_status"], "REJECTED")
        self.assertFalse(result["operational_claim"])
        self.assertEqual(before, [sha256(path.read_bytes()).hexdigest() for path in self.state])
        self.assertNotRegex(json.dumps(result), "private-|enrollment_pin|wire_sha256")

    def test_missing_wrong_or_expired_candidate_stays_unavailable(self):
        self.interrupt_one_receipt()
        self.assertEqual(self.diagnose(now=NOW + timedelta(seconds=30))["companies"][AI]["recovery_evidence"],
                         "UNAVAILABLE")
        path = Path(self.configs[AI]["wire_path"])
        path.write_bytes(self.sign(AI, 3))
        self.assertEqual(self.diagnose()["companies"][AI]["recovery_evidence"], "UNAVAILABLE")
        path.unlink()
        self.assertEqual(self.diagnose()["companies"][AI]["recovery_evidence"], "UNAVAILABLE")
        self.assertFalse(path.exists())
        self.assertEqual(self.diagnose()["companies"][TRADING]["recovery_evidence"], "CHECKPOINTS_ALIGNED")

    def test_cli_reports_pending_witness_without_signing_or_repairing(self):
        self.interrupt_one_receipt()
        args = ["occ_retained_dashboard", "--aevora-profile", str(self.files[AI]), "--format", "recovery-json"]
        with patch("sys.argv", args), patch("occ_retained_dashboard.datetime", fixtures.FixedClock), redirect_stdout(
            StringIO(),
        ) as output:
            main()
        self.assertEqual(json.loads(output.getvalue())["companies"][AI]["recovery_evidence"],
                         "EXACT_RECEIPT_REQUIRES_WITNESS")
        self.assertEqual(self.review()["companies"][AI]["input_status"], "REJECTED")
