from dataclasses import replace
import unittest

from evidence_verifier import VerificationBlocked
from revenue_workforce_routing import (
    RouteGrant, RouteHealth, RoutePin, RouteScope, select_offline_route,
)
from revenue_workflow_demo import run_demo


class OfflineWorkforceRoutingTests(unittest.TestCase):
    def setUp(self):
        self.scope = RouteScope(
            "ai_revenue", "ai_revenue", "synthetic-task-1", "ar_engineering_worker",
            "SYNTHETIC_FIXTURE_ONLY", ("fixed_local_fixture_worker",),
        )
        self.primary = RoutePin("synthetic_primary", "a" * 64)
        self.fallback = RoutePin("synthetic_fallback", "b" * 64)
        self.grant = RouteGrant(self.scope, (self.primary, self.fallback), 100, 200)
        self.normal = RouteHealth(self.primary, self.scope, 145, "AVAILABLE", False, 0)
        self.standby = replace(self.normal, pin=self.fallback)

    def select(self, *health, grant=None, scope=None, now=150):
        return select_offline_route(
            self.scope if scope is None else scope, self.grant if grant is None else grant,
            health, now_epoch=now,
        )

    def test_first_available_or_current_explicitly_unavailable_fallback(self):
        self.assertEqual(self.select(self.normal, self.standby).selected, self.primary)
        decision = self.select(replace(self.normal, status="UNAVAILABLE"), self.standby)
        self.assertEqual(decision.selected, self.fallback)
        self.assertEqual(decision.unavailable, (self.primary.adapter_id,))
        self.assertIs(decision.execution_authorized, False)

    def test_missing_unknown_stale_and_future_health_prevent_failover(self):
        with self.assertRaisesRegex(VerificationBlocked, "health_missing"):
            self.select(self.standby)
        for changes, now in (({"status": "UNKNOWN"}, 150), ({"observed_at": 151}, 150),
                             ({"observed_at": 100}, 161)):
            with self.subTest(changes=changes), self.assertRaises(VerificationBlocked):
                self.select(replace(self.normal, **changes), replace(self.standby, observed_at=150), now=now)

    def test_paid_networked_mismatched_and_privilege_expanding_routes_denied(self):
        for changes in (
            {"cost_cad_cents": 1}, {"cost_cad_cents": False}, {"network_allowed": True},
            {"pin": replace(self.fallback, build_sha256="c" * 64)},
            {"scope": replace(self.scope, company_id="trading_technology")},
            {"scope": replace(self.scope, task_id="different-task")},
            {"scope": replace(self.scope, role_id="ar_cto")},
            {"scope": replace(self.scope, allowed_tools=("shell",))},
        ):
            with self.subTest(changes=changes), self.assertRaises(VerificationBlocked):
                self.select(replace(self.normal, status="UNAVAILABLE"), replace(self.standby, **changes))

    def test_expired_grant_duplicate_and_total_outage_stay_blocked(self):
        with self.assertRaisesRegex(VerificationBlocked, "grant_absent_stale"):
            self.select(self.normal, self.standby, now=200)
        with self.assertRaisesRegex(VerificationBlocked, "health_invalid"):
            self.select(self.normal, self.normal)
        with self.assertRaisesRegex(VerificationBlocked, "approved_routes_unavailable"):
            self.select(*(replace(item, status="UNAVAILABLE") for item in (self.normal, self.standby)))

    def test_existing_workforce_workflow_remains_private_and_hold(self):
        report = run_demo(mode="anchored", service="coding")
        self.assertEqual(report["private_audit"][0]["runtime"], "fixed_local_fixture")
        self.assertNotIn("fixed_local_fixture", str(report["occ"]))
        self.assertEqual(report["private_runtime"]["commissioning"]["status"], "HOLD")
        self.assertIs(report["receipt"]["release_authorized"], False)
