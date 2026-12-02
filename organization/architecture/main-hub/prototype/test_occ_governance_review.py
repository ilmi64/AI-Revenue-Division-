"""Scoped council and workforce follow-up from verified retained evidence."""

import json
import unittest

import test_occ_decision_records as fixtures
from occ_retained_dashboard import project_governance_review
from occ_signed_visibility import read_accepted_visibility


AI, TRADING, NOW = fixtures.AI, fixtures.TRADING, fixtures.NOW


class GovernanceReviewTests(unittest.TestCase):
    def setUp(self):
        fixtures.SignedDecisionRecordTests.setUp(self)

    prove = fixtures.SignedDecisionRecordTests.prove
    initialize = fixtures.SignedDecisionRecordTests.initialize
    wire = fixtures.SignedDecisionRecordTests.wire
    verify = fixtures.SignedDecisionRecordTests.verify

    def retained(self, **wires):
        return read_accepted_visibility(
            **wires, trust_by_company=self.trust, journal_by_company=self.journals, now=NOW,
            witnessed_enrollment_pins=self.anchor.enrollment_pins,
        )

    def test_verified_signed_and_retained_company_summaries_drive_review_only(self):
        self.trading["subsystems"].update(ai_workforce="DEGRADED", recovery="BLOCKED")
        wires = {
            "ai_revenue_wire": self.wire(AI, fixtures.summary(AI, [fixtures.decision(AI, 1)])),
            "trading_wire": self.wire(TRADING, fixtures.summary(TRADING, [])),
        }
        self.verify(**wires)
        review = project_governance_review(self.retained(**wires))
        ai, trading = (review["companies"][company] for company in (AI, TRADING))
        self.assertEqual(ai["council_review"], {"state": "PENDING_OWNER_REVIEW", "pending_owner_review_count": 1})
        self.assertEqual(trading["council_review"], {"state": "NONE_REPORTED", "pending_owner_review_count": 0})
        self.assertEqual(trading["workforce_subsystem"], "DEGRADED")
        self.assertEqual(trading["recovery_subsystem"], "BLOCKED")
        self.assertEqual(ai["workforce_subsystem"], "UNKNOWN")
        self.assertFalse(review["operational_claim"])
        self.assertNotRegex(json.dumps(review), "DEC-1|PRIVATE|approval_authorized")

    def test_fresh_only_or_missing_retained_report_does_not_imply_no_review(self):
        report = self.verify(ai_revenue_wire=self.wire(AI, fixtures.summary(AI, [])))
        projected = project_governance_review(report)
        for company in (AI, TRADING):
            self.assertEqual(projected["companies"][company]["retained_report"], "UNAVAILABLE")
            self.assertEqual(projected["companies"][company]["council_review"], {"state": "NOT_REPORTED"})

    def test_peer_governance_metadata_in_projection_cannot_surface_on_wrong_card(self):
        wires = {"ai_revenue_wire": self.wire(AI, fixtures.summary(AI, [])),
                 "trading_wire": self.wire(TRADING, fixtures.summary(TRADING, []))}
        self.verify(**wires)
        report = self.retained(**wires)
        report["companies"][AI]["reported_divisional_telemetry"]["decision_register"] = fixtures.summary(
            TRADING, [fixtures.decision(TRADING, 1)],
        )
        report["companies"][AI]["reported_subsystem_statuses"] = {"recovery": "private"}
        report["companies"][AI]["reported_divisional_telemetry"]["resource_qualification"] = {
            "native_workforce": "STAGED_FOR_REVIEW",
        }
        projected = project_governance_review(report)
        self.assertEqual(projected["companies"][AI]["council_review"], {"state": "NOT_REPORTED"})
        self.assertEqual(projected["companies"][AI]["recovery_subsystem"], "UNKNOWN")
        self.assertEqual(projected["companies"][AI]["workforce_resource_qualification"], "STAGED_FOR_REVIEW")
        self.assertEqual(projected["companies"][TRADING]["council_review"]["state"], "NONE_REPORTED")
