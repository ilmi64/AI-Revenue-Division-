"""Portable council packet readback remains scoped and informational."""

from contextlib import redirect_stdout
from datetime import timedelta
from io import StringIO
import json
import unittest
from unittest.mock import patch

import test_occ_retained_dashboard as fixtures
from occ_retained_dashboard import build_review_packet, compare_review_packet, main, review_retained_dashboard


AI, TRADING, NOW = fixtures.AI, fixtures.TRADING, fixtures.NOW


class ReviewPacketTests(unittest.TestCase):
    def setUp(self):
        fixtures.RetainedDashboardTests.setUp(self)

    prove = fixtures.RetainedDashboardTests.prove
    initialize = fixtures.RetainedDashboardTests.initialize
    sign = fixtures.RetainedDashboardTests.sign
    review = fixtures.RetainedDashboardTests.review

    def test_versioned_packet_from_retained_evidence_and_readback(self):
        report = self.review()
        packet = build_review_packet(report)
        self.assertFalse(packet["operational_claim"])
        for company in (AI, TRADING):
            self.assertEqual(packet["companies"][company]["status"], "REPORTED")
            self.assertIn("expires_at_utc", packet["companies"][company]["receipt_window"])
        self.assertEqual(compare_review_packet(packet, report)["companies"],
                         {company: {"status": "MATCHED"} for company in (AI, TRADING)})
        self.assertNotRegex(json.dumps(packet), "private-|signature_hex|enrollment_pin")

    def test_changed_and_expired_company_evidence_never_verified_by_packet(self):
        report = self.review()
        packet = build_review_packet(report)
        packet["companies"][AI]["review"]["council_review"] = {
            "state": "PENDING_OWNER_REVIEW", "pending_owner_review_count": 1,
        }
        self.assertEqual(compare_review_packet(packet, report)["companies"],
                         {AI: {"status": "CHANGED"}, TRADING: {"status": "MATCHED"}})
        expired = review_retained_dashboard(aevora_profile=self.files[AI], trading_profile=self.files[TRADING],
                                            now=NOW + timedelta(seconds=30))
        self.assertEqual(compare_review_packet(packet, expired)["companies"],
                         {AI: {"status": "UNAVAILABLE"}, TRADING: {"status": "UNAVAILABLE"}})

    def test_malformed_timestamp_or_authority_payload_does_not_leak(self):
        report = self.review()
        packet = build_review_packet(report)
        for bad in ({**packet, "operational_claim": True}, {**packet, "packet_version": "unknown"}):
            with self.assertRaisesRegex(ValueError, "unsupported"):
                compare_review_packet(bad, report)
        report["companies"][AI]["verified_receipt_window"]["issued_at_utc"] = "PRIVATE TEXT"
        redacted = build_review_packet(report)
        self.assertEqual(redacted["companies"][AI], {"status": "UNAVAILABLE"})
        self.assertNotIn("PRIVATE TEXT", json.dumps(redacted))

    def test_cli_export_and_operator_private_packet_check(self):
        args = ["occ_retained_dashboard", "--aevora-profile", str(self.files[AI])]
        with patch("sys.argv", [*args, "--format", "review-packet-json"]), patch(
            "occ_retained_dashboard.datetime", fixtures.FixedClock,
        ), redirect_stdout(StringIO()) as capture:
            main()
        path = self.files[AI].with_name("private-packet")
        path.touch(mode=0o600)
        path.write_text(capture.getvalue())
        before = path.read_bytes()
        with patch("sys.argv", [*args, "--check-review-packet", str(path)]), patch(
            "occ_retained_dashboard.datetime", fixtures.FixedClock,
        ), redirect_stdout(StringIO()) as checked:
            main()
        self.assertEqual(json.loads(checked.getvalue())["companies"],
                         {AI: {"status": "MATCHED"}, TRADING: {"status": "UNAVAILABLE"}})
        self.assertEqual(path.read_bytes(), before)
