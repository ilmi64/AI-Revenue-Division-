"""Read-only re-verification of retained company receipts."""

from datetime import timedelta
from hashlib import sha256
from shutil import copyfile
import unittest

import test_occ_publisher_enrollment as fixtures
from occ_durable_receipt_anchor import DurableReceiptAnchor
from occ_mobile_visibility import render_mobile_visibility
from occ_signed_visibility import ReceiptJournal, build_authenticated_visibility, read_accepted_visibility, sign_fixture


AI, TRADING, NOW = fixtures.AI, fixtures.TRADING, fixtures.NOW


class RetainedVisibilityTests(unittest.TestCase):
    def setUp(self):
        fixtures.PublisherEnrollmentTests.setUp(self)
        initial = self.initialize()
        self.anchor = DurableReceiptAnchor(initial.path, self.approval_keys, initial.enrollment_pins)
        self.journals = {
            name: ReceiptJournal.initialize(self.path / f"{name}-retained.sqlite",
                                             company_id=name, anchor=self.anchor)
            for name in self.scopes
        }
        self.options = dict(trust_by_company=self.trust, journal_by_company=self.journals,
                            witnessed_enrollment_pins=self.anchor.enrollment_pins, now=NOW)

    prove = fixtures.PublisherEnrollmentTests.prove
    initialize = fixtures.PublisherEnrollmentTests.initialize
    sign = fixtures.PublisherEnrollmentTests.sign

    def accept(self, **wires):
        return build_authenticated_visibility(**self.options, **wires)

    def retained(self, **changes):
        return read_accepted_visibility(**{**self.options, **changes})

    def state_bytes(self):
        return {path: sha256(path.read_bytes()).hexdigest()
                for path in (self.anchor.path, *(journal.path for journal in self.journals.values()))}

    def test_exact_latest_reports_rerender_without_advancing_any_store(self):
        wires = dict(ai_revenue_wire=self.sign(AI, 1), trading_wire=self.sign(TRADING, 1))
        self.accept(**wires)
        before = self.state_bytes()
        for _ in range(2):
            report = self.retained(**wires)
            self.assertFalse(report["operational_claim"])
            for company in (AI, TRADING):
                self.assertTrue(report["companies"][company]["verified_retained_receipt"])
                self.assertEqual(self.anchor.read(company).count, 1)
            self.assertEqual(render_mobile_visibility(report, assessed_at=NOW).count(
                "Latest retained receipt matched"), 2)
        self.assertEqual(self.state_bytes(), before)
        self.assertEqual(self.accept(**wires)["companies"][AI]["input_status"], "REJECTED")

    def test_valid_but_unaccepted_older_and_different_signed_bytes_rejected(self):
        first, latest = self.sign(AI, 1), self.sign(AI, 2)
        self.assertEqual(self.retained(ai_revenue_wire=first)["companies"][AI]["input_status"], "REJECTED")
        self.accept(ai_revenue_wire=first)
        self.accept(ai_revenue_wire=latest)
        different_wire_same_sequence = sign_fixture(
            self.ai, trust=self.trust[AI], sequence=2, issued_at=NOW, expires_at=NOW + timedelta(seconds=29),
            private_key=self.keys[AI],
        )
        self.assertNotEqual(different_wire_same_sequence, latest)
        for obsolete in (first, different_wire_same_sequence):
            self.assertEqual(self.retained(ai_revenue_wire=obsolete)["companies"][AI]["input_status"],
                             "REJECTED")
        self.assertTrue(self.retained(ai_revenue_wire=latest)["companies"][AI]["verified_retained_receipt"])

    def test_retained_issuer_expiry_and_independent_pin_are_rechecked(self):
        wire = self.sign(AI, 1)
        self.accept(ai_revenue_wire=wire)
        with self.assertRaisesRegex(ValueError, "independently retained"):
            self.retained(ai_revenue_wire=wire, witnessed_enrollment_pins=None)
        for bad in (
            {"now": NOW + timedelta(seconds=30)},
            {"witnessed_enrollment_pins": {AI: self.anchor.enrollment_pins[TRADING]}},
        ):
            with self.subTest(bad=bad):
                view = self.retained(ai_revenue_wire=wire, **bad)["companies"][AI]
                self.assertEqual(view["input_status"], "REJECTED")
                self.assertNotIn("verified_retained_receipt", view)
        self.assertEqual(self.retained()["companies"][AI]["input_status"], "MISSING")

    def test_rollback_or_unavailable_company_does_not_hide_peer(self):
        backup = self.path / "older-ai.sqlite"
        copyfile(self.journals[AI].path, backup)
        wires = dict(ai_revenue_wire=self.sign(AI, 1), trading_wire=self.sign(TRADING, 1))
        self.accept(**wires)
        for path in (backup, self.path / "missing-ai.sqlite"):
            scoped = {**self.journals, AI: ReceiptJournal(path, AI, self.anchor)}
            report = self.retained(**wires, journal_by_company=scoped)
            self.assertEqual(report["companies"][AI]["input_status"], "REJECTED")
            self.assertTrue(report["companies"][TRADING]["verified_retained_receipt"])
        self.assertFalse((self.path / "missing-ai.sqlite").exists())

    def test_signed_quarantine_is_never_promoted_for_retained_display(self):
        trading = {**self.trading, "incident_summary": {**self.trading["incident_summary"], "quarantined": True}}
        wire = sign_fixture(trading, trust=self.trust[TRADING], sequence=1, issued_at=NOW,
                            expires_at=NOW + timedelta(seconds=30), private_key=self.keys[TRADING])
        self.accept(trading_wire=wire)
        report = self.retained(trading_wire=wire)
        view = report["companies"][TRADING]
        self.assertEqual(view["input_status"], "QUARANTINED")
        self.assertNotIn("verified_retained_receipt", view)
        self.assertNotIn("Latest retained receipt matched", render_mobile_visibility(report, assessed_at=NOW))
