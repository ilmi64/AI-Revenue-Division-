from hashlib import sha256
import json
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

from evidence_verifier import VerificationBlocked
from revenue_fixture_dispatch import canonical
from revenue_workforce_route_plan import build_route_plan


def digest(raw):
    return sha256(raw).hexdigest()


def fixture(now):
    scope = {
        "company_id": "ai_revenue", "recipient_scope": "ai_revenue",
        "task_id": "synthetic-owner-review", "role_id": "ar_engineering_worker",
        "classification": "SYNTHETIC_FIXTURE_ONLY", "allowed_tools": [],
    }
    scope_pin = digest(canonical(scope))
    pins = [
        {"adapter_id": "opencode", "build_sha256": "a" * 64},
        {"adapter_id": "qwen-code", "build_sha256": "b" * 64},
        {"adapter_id": "openhands", "build_sha256": "c" * 64},
    ]
    return {
        "schema": "aevora.offline-workforce-route-input.v1",
        "scope": scope,
        "grant": {"scope_sha256": scope_pin, "priority": pins, "starts_at": now - 1, "expires_at": now + 60},
        "health": [
            {"pin": pin, "scope_sha256": scope_pin, "observed_at": now, "status": status,
             "network_allowed": False, "cost_cad_cents": 0}
            for pin, status in zip(pins, ("UNAVAILABLE", "AVAILABLE", "AVAILABLE"), strict=True)
        ],
    }


def plan(document, *, now=100):
    raw = canonical(document)
    return json.loads(build_route_plan(raw, expected_sha256=digest(raw), now_epoch=now))


class WorkforceRoutePlanTests(unittest.TestCase):
    def test_operator_packet_carries_only_selected_reviewed_build_and_keeps_hold(self):
        report = plan(fixture(100))
        self.assertEqual(report["selected"]["adapter_id"], "qwen-code")
        self.assertEqual(report["unavailable_before_dispatch"], ["opencode"])
        self.assertEqual(report["scope"]["recipient_scope"], "ai_revenue")
        self.assertEqual(report["status"], "HOLD")
        self.assertFalse(report["execution_authorized"])
        self.assertFalse(report["release_authorized"])

    def test_changed_input_or_scope_and_missing_health_are_denied(self):
        raw = canonical(fixture(100))
        with self.assertRaisesRegex(ValueError, "retained digest"):
            build_route_plan(raw + b" ", expected_sha256=digest(raw), now_epoch=100)
        changed = fixture(100)
        changed["scope"]["recipient_scope"] = "trading_technology"
        with self.assertRaisesRegex(ValueError, "exact scope"):
            plan(changed)
        changed = fixture(100)
        changed["health"] = changed["health"][1:]
        with self.assertRaisesRegex(VerificationBlocked, "route_health_missing"):
            plan(changed)

    def test_cli_produces_one_private_plan_with_a_verified_digest(self):
        now = int(time.time()) - 1
        raw = canonical(fixture(now))
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "route.json", root / "route-plan.json"
            source.write_bytes(raw)
            source.chmod(0o600)
            args = [sys.executable, "-m", "revenue_workforce_route_plan", str(source),
                    "--expected-sha256", digest(raw), "--output", str(output)]
            result = subprocess.run(args, check=True, capture_output=True, timeout=5)
            self.assertEqual(result.stdout.decode().strip(), digest(output.read_bytes()))
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
            self.assertEqual(json.loads(output.read_bytes())["selected"]["adapter_id"], "qwen-code")
            second = subprocess.run(args, check=False, capture_output=True, timeout=5)
            self.assertEqual(second.returncode, 2)
