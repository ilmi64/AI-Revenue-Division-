from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

from evidence_verifier import VerificationBlocked
from revenue_fixture_dispatch import canonical
from revenue_workforce_route_authority import (
    parent_route_payload, read_route_authority, route_health_payload,
)
from revenue_workforce_route_plan import build_authenticated_route_plan
from test_revenue_workforce_route_plan import fixture

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:
    Ed25519PrivateKey = None


def digest(raw):
    return sha256(raw).hexdigest()


@unittest.skipIf(Ed25519PrivateKey is None, "Ed25519 fixture unavailable")
class AuthenticatedWorkforceRoutingTests(unittest.TestCase):
    def setUp(self):
        self.private = {
            "issuer": Ed25519PrivateKey.from_private_bytes(b"p" * 32),
            "observer": Ed25519PrivateKey.from_private_bytes(b"o" * 32),
        }

    def fixture(self, now=100):
        route = fixture(now)
        route["grant"]["expires_at"] = now + 30
        trust = {
            "schema": "aevora.current-workforce-route-authority.v1",
            "company_id": "ai_revenue", "trust_epoch": 3, "observed_at": now - 1, "expires_at": now + 40,
            "keys": {
                key_id: {
                    "principal_id": key_id + "-principal", "purpose": purpose,
                    "public_key": self.private[key_id].public_key().public_bytes_raw().hex(),
                    "expires_at": now + 40, "revoked": False,
                }
                for key_id, purpose in (("issuer", "workforce_parent_route"), ("observer", "workforce_route_health"))
            },
        }
        parent = {
            "company_id": "ai_revenue", "recipient_scope": "ai_revenue",
            "parent_task_id": "private-reviewed-parent", "classification": "SYNTHETIC_FIXTURE_ONLY",
            "allowed_tools": [], "allowed_child_roles": ["ar_engineering_worker"],
            "starts_at": now - 1, "expires_at": now + 40, "cost_cad_cents": 0,
            "policy_revision": "c" * 64,
        }
        packet = {
            "schema": "aevora.authenticated-workforce-route.v1", "trust_epoch": 3,
            "parent": parent, "route_input": route,
        }
        self.sign(packet)
        return packet, trust

    def sign(self, packet):
        route = packet["route_input"]
        parent = parent_route_payload(
            packet["parent"], route["scope"], route["grant"], epoch=packet["trust_epoch"], key_id="issuer",
        )
        health = route_health_payload(route, parent, epoch=packet["trust_epoch"], key_id="observer")
        for key_id, field, signing_bytes in (
            ("issuer", "parent_signature", parent), ("observer", "health_signature", health),
        ):
            packet[field] = {"key_id": key_id, "signature": self.private[key_id].sign(signing_bytes).hex()}

    def plan(self, packet, trust):
        raw, authority = canonical(packet), canonical(trust)
        return json.loads(build_authenticated_route_plan(
            raw, expected_sha256=digest(raw), trust=read_route_authority(authority, expected_sha256=digest(authority)),
            now_epoch=100,
        ))

    def test_authenticated_parent_and_health_select_same_company_fallback(self):
        packet, trust = self.fixture()
        report = self.plan(packet, trust)
        self.assertEqual(report["parent_task_id"], "private-reviewed-parent")
        self.assertEqual(report["selected"]["adapter_id"], "qwen-code")
        self.assertEqual(report["status"], "HOLD")
        self.assertFalse(report["execution_authorized"])
        summary = report["council_review"]
        self.assertTrue(summary["authenticated_route_evidence"])
        self.assertTrue(summary["pre_dispatch_fallback_used"])
        self.assertEqual(summary["company_id"], "ai_revenue")
        self.assertFalse(summary["release_authorized"])
        self.assertNotIn("qwen-code", str(summary))
        self.assertNotIn("private-reviewed-parent", str(summary))

    def test_observer_signature_cannot_be_copied_to_another_observation(self):
        packet, trust = self.fixture()
        packet["route_input"]["health"][0]["status"] = "AVAILABLE"
        with self.assertRaisesRegex(VerificationBlocked, "invalid_continuity_signature"):
            self.plan(packet, trust)

    def test_independently_signed_scope_expansion_and_cross_company_requests_fail(self):
        for change in (
            {"allowed_tools": ["shell"]}, {"recipient_scope": "trading_technology"},
            {"role_id": "ar_cto"}, {"classification": "CUSTOMER_CONFIDENTIAL"},
        ):
            packet, trust = self.fixture()
            packet["route_input"]["scope"].update(change)
            packet["route_input"]["grant"]["scope_sha256"] = digest(canonical(packet["route_input"]["scope"]))
            self.sign(packet)
            with self.subTest(change=change), self.assertRaisesRegex(VerificationBlocked, "parent_scope_denied"):
                self.plan(packet, trust)

    def test_revoked_stale_or_non_independent_trust_and_missing_health_deny(self):
        packet, original = self.fixture()
        revoked = deepcopy(original)
        revoked["keys"]["observer"]["revoked"] = True
        collapsed = deepcopy(original)
        collapsed["keys"]["observer"]["principal_id"] = "issuer-principal"
        for trust, reason in (
            (revoked, "signer_denied"), (collapsed, "independence"),
            ({**original, "trust_epoch": 4}, "current_authority"),
            ({**original, "expires_at": 100}, "current_authority"),
            ({**original, "company_id": "trading_technology"}, "parent_scope_denied"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(VerificationBlocked, reason):
                self.plan(packet, trust)
        packet["route_input"]["health"].pop(0)
        self.sign(packet)
        with self.assertRaisesRegex(VerificationBlocked, "route_health_missing"):
            self.plan(packet, original)

    def test_actual_operator_cli_reads_private_signature_and_authority_inputs(self):
        packet, trust = self.fixture(int(time.time()) - 1)
        raw, authority = canonical(packet), canonical(trust)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            plan, trusted, output = root / "input.json", root / "trusted.json", root / "output.json"
            for path, data in ((plan, raw), (trusted, authority)):
                path.write_bytes(data)
                path.chmod(0o600)
            command = [
                sys.executable, "-m", "revenue_workforce_route_plan", str(plan),
                "--expected-sha256", digest(raw), "--authority", str(trusted),
                "--authority-sha256", digest(authority), "--output", str(output),
            ]
            completed = subprocess.run(command, capture_output=True, check=True, timeout=5)
            self.assertEqual(completed.stdout.decode().strip(), digest(output.read_bytes()))
            self.assertEqual(json.loads(output.read_bytes())["schema"], "aevora.authenticated-workforce-route-plan.v1")
