"""Company-owned M2 record aggregation and protected signed reporting."""

from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
import unittest

import test_occ_publisher_enrollment as fixtures
from occ_decision_records import summarize_company_decisions
from occ_mobile_visibility import render_mobile_visibility
from occ_readonly import read_fixture
from occ_signed_visibility import ReceiptJournal, build_authenticated_visibility, sign_fixture


AI, TRADING, NOW = fixtures.AI, fixtures.TRADING, fixtures.NOW
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def decision(company, number, **changes):
    return {
        "decision_id": f"DEC-{number}", "decision": "PRIVATE DECISION",
        "recorded_at": (NOW - timedelta(minutes=5 - number)).isoformat(),
        "scope": company, "approval_state": "pending_owner", "status": "proposed",
        "affected_companies": [company], "workstream_ids": ["WS-COUNCIL"],
        "evidence_refs": ["PRIVATE-EVIDENCE"], "notes": "PRIVATE NOTES", **changes,
    }


def stream(company):
    return {
        "workstream_id": "WS-COUNCIL", "name": "PRIVATE WORKSTREAM", "company_scope": [company],
        "status": "planned", "owner_role": "PRIVATE ROLE", "evidence_refs": [],
    }


def summary(company, records):
    return summarize_company_decisions(
        {"schema_version": "0.1", "decisions": records}, company=company,
        workstreams=[stream(company)], now=NOW,
    )


class DecisionRecordTests(unittest.TestCase):
    def test_explicit_empty_fixture_and_history_publish_only_bounded_counts(self):
        empty = read_fixture(FIXTURES / "decisions.example.json")
        self.assertEqual(summarize_company_decisions(empty, company=AI, workstreams=[], now=NOW), {
            "company_id": AI,
            "status_counts": dict.fromkeys(("proposed", "active", "superseded", "withdrawn"), 0),
            "pending_owner_review_count": 0,
        })
        history = [
            decision(AI, 1, status="superseded"),
            decision(AI, 2, status="active", supersedes="DEC-1", approval_state="owner_approved"),
            decision(AI, 3),
            decision(AI, 4, status="withdrawn"),
        ]
        result = summary(AI, history)
        self.assertEqual(result["status_counts"], dict.fromkeys(("proposed", "active", "superseded", "withdrawn"), 1))
        self.assertEqual(result["pending_owner_review_count"], 1)
        self.assertNotRegex(json.dumps(result), "PRIVATE|DEC-1|owner_approved|WS-COUNCIL|authorized")

    def test_scope_future_and_out_of_order_supersession_fail_closed(self):
        local = decision(AI, 1, status="superseded")
        for records in (
            [decision(TRADING, 1)], [decision(AI, 1, scope="programme")],
            [decision(AI, 2, affected_companies=[AI, TRADING])],
            [decision(AI, 1, recorded_at=(NOW + timedelta(seconds=1)).isoformat())],
            [decision(AI, 2, supersedes="DEC-1"), local],
            [local, decision(AI, 2, supersedes="DEC-1"), decision(AI, 3, supersedes="DEC-1")],
            [local, decision(AI, 1)],
            [decision(AI, 1, workstream_ids=["WS-UNKNOWN"])],
        ):
            with self.subTest(records=records), self.assertRaises(ValueError):
                summary(AI, records)
        with self.assertRaisesRegex(ValueError, "workstream"):
            summarize_company_decisions({"schema_version": "0.1", "decisions": [local]},
                                        company=AI, workstreams=[stream(TRADING)], now=NOW)


class SignedDecisionRecordTests(unittest.TestCase):
    def setUp(self):
        fixtures.PublisherEnrollmentTests.setUp(self)
        self.trust = {company: replace(trust, divisional_telemetry=True) for company, trust in self.trust.items()}
        self.scopes = {company: (journal_id, self.trust[company])
                       for company, (journal_id, _) in self.scopes.items()}
        proofs = {company: (challenge, self.prove(company)) for company, challenge in self.challenges.items()}
        self.anchor = self.initialize(enrollments=proofs)
        self.journals = {
            company: ReceiptJournal.initialize(self.path / f"{company}-decisions.sqlite",
                                                company_id=company, anchor=self.anchor)
            for company in self.scopes
        }

    prove = fixtures.PublisherEnrollmentTests.prove
    initialize = fixtures.PublisherEnrollmentTests.initialize

    def wire(self, company, decision_register=None, *, quarantined=False):
        report = self.ai if company == AI else self.trading
        if quarantined:
            report = {**report, "incident_summary": {**report["incident_summary"], "quarantined": True}}
        counts = {
            "open_incident_count": 0, "pending_approval_count": 1,
            "blocker_count": 0 if company == AI else len(report["blockers"]),
        }
        telemetry = {"company_totals": counts, "divisions": {}}
        if decision_register is not None:
            telemetry["decision_register"] = decision_register
        return sign_fixture(
            {"report": report, "divisional_telemetry": telemetry},
            trust=self.trust[company], sequence=1, issued_at=NOW, expires_at=NOW + timedelta(seconds=30),
            private_key=self.keys[company],
        )

    def verify(self, **options):
        defaults = dict(trust_by_company=self.trust, journal_by_company=self.journals,
                        now=NOW, witnessed_enrollment_pins=self.anchor.enrollment_pins)
        return build_authenticated_visibility(**{**defaults, **options})

    def test_signed_producer_summary_requires_independent_pin_and_stays_in_its_mobile_card(self):
        wire = self.wire(AI, summary(AI, [decision(AI, 1)]))
        self.assertEqual(self.verify(ai_revenue_wire=wire, witnessed_enrollment_pins=None)
                         ["companies"][AI]["input_status"], "REJECTED")
        result = self.verify(ai_revenue_wire=wire, trading_wire=self.wire(TRADING))
        self.assertFalse(result["operational_claim"])
        self.assertNotIn("decision_register", result["companies"][TRADING]["reported_divisional_telemetry"])
        ai, trading = render_mobile_visibility(result, assessed_at=NOW).split(
            '<article aria-labelledby="trading_technology">',
        )
        self.assertIn("Reported executive decision records", ai)
        self.assertIn("Pending owner review</dt><dd>1", ai)
        self.assertNotIn("Reported executive decision records", trading)
        self.assertNotRegex(ai + trading, "PRIVATE|owner_approved|DEC-1")
        self.assertEqual(self.verify(ai_revenue_wire=wire)["companies"][AI]["input_status"], "REJECTED")

    def test_invalid_counts_and_quarantine_never_display_governance(self):
        ai_summary = summary(AI, [decision(AI, 1)])
        for invalid in (
            summary(TRADING, []),
            {**ai_summary, "owner_approved": True},
            {**ai_summary, "pending_owner_review_count": 2},
            {**ai_summary, "status_counts": {**ai_summary["status_counts"], "active": False}},
        ):
            with self.subTest(invalid=invalid):
                report = self.verify(ai_revenue_wire=self.wire(AI, invalid))
                self.assertEqual(report["companies"][AI]["input_status"], "REJECTED")
                self.assertEqual(self.anchor.read(AI).count, 0)
        report = self.verify(ai_revenue_wire=self.wire(AI, ai_summary),
                             trading_wire=self.wire(TRADING, summary(TRADING, []), quarantined=True))
        self.assertEqual(report["companies"][TRADING]["input_status"], "QUARANTINED")
        self.assertNotIn("reported_divisional_telemetry", report["companies"][TRADING])
        self.assertEqual(render_mobile_visibility(report, assessed_at=NOW).count(
            "Reported executive decision records"), 1)
