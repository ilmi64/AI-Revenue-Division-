from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

from evidence_verifier import VerificationBlocked
from revenue_coding_scope_evidence import seal_coding_scope
from revenue_fixture_dispatch import canonical
from revenue_workforce_route_authority import read_route_authority
from revenue_workforce_route_plan import SealedRouteInputs, build_authenticated_route_plan
import test_revenue_coding_scope_evidence as scope_fixtures
import test_revenue_workforce_route_authority as route_fixtures


def digest(raw):
    return sha256(raw).hexdigest()


@unittest.skipIf(route_fixtures.Ed25519PrivateKey is None, "Ed25519 fixture unavailable")
class SealedWorkforcePlanTests(unittest.TestCase):
    def setUp(self):
        self.signing = route_fixtures.AuthenticatedWorkforceRoutingTests()
        self.signing.setUp()
        self.share = scope_fixtures.CodingScopeEvidenceTests()
        self.share.setUp()
        self.addCleanup(self.share.doCleanups)
        intake, scope, intake_pin = self.share.inputs()
        bundle = seal_coding_scope(
            intake, scope, expected_intake_sha256=intake_pin, synthetic_share=self.share.share,
        )
        self.inputs = SealedRouteInputs(bundle, intake, scope)
        self.binding = {
            "request_reference": json.loads(intake)["request_reference"],
            "bundle_sha256": digest(bundle),
            "intake_sha256": intake_pin,
            "scope_sha256": digest(scope),
        }

    def envelope(self, now=100):
        packet, trust = self.signing.fixture(now)
        packet["schema"] = "aevora.authenticated-workforce-route.v2"
        packet["parent"]["sealed_input"] = dict(self.binding)
        self.signing.sign(packet)
        return packet, trust

    def plan(self, packet, trust, inputs):
        raw, authority = canonical(packet), canonical(trust)
        return json.loads(build_authenticated_route_plan(
            raw, expected_sha256=digest(raw), trust=read_route_authority(authority, expected_sha256=digest(authority)),
            now_epoch=100, sealed_inputs=inputs,
        ))

    def test_exact_parent_signed_input_is_validated_without_extraction(self):
        packet, trust = self.envelope()
        plan = self.plan(packet, trust, self.inputs)
        self.assertEqual(plan["sealed_worker_input"], {
            **self.binding, "verified_member_count": 1, "inputs_extracted": False,
        })
        self.assertEqual(plan["selected"]["adapter_id"], "qwen-code")
        self.assertFalse(plan["execution_authorized"])
        self.assertEqual(plan["status"], "HOLD")
        self.assertNotIn(self.binding["bundle_sha256"], str(plan["council_review"]))

    def test_missing_and_altered_inputs_and_unbound_v1_refuse(self):
        packet, trust = self.envelope()
        with self.assertRaisesRegex(VerificationBlocked, "requires_sealed_inputs"):
            self.plan(packet, trust, None)
        with self.assertRaisesRegex(ValueError, "differs from retained digest"):
            self.plan(packet, trust, SealedRouteInputs(self.inputs.bundle + b" ", self.inputs.intake, self.inputs.scope))
        old, old_trust = self.signing.fixture()
        with self.assertRaisesRegex(VerificationBlocked, "no_signed_input_binding"):
            self.plan(old, old_trust, self.inputs)

    def test_altered_binding_cannot_reuse_signature_and_signed_wrong_scope_still_fails(self):
        packet, trust = self.envelope()
        packet["parent"]["sealed_input"]["request_reference"] = "different-request"
        with self.assertRaisesRegex(VerificationBlocked, "invalid_continuity_signature"):
            self.plan(packet, trust, self.inputs)
        self.signing.sign(packet)
        with self.assertRaisesRegex(VerificationBlocked, "signed_input_binding_mismatch"):
            self.plan(packet, trust, self.inputs)

    def test_cli_writes_private_bound_plan(self):
        packet, trust = self.envelope(int(time.time()) - 1)
        raw, authority = canonical(packet), canonical(trust)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "worker-plan.json"
            for name, data in (
                ("route.json", raw), ("authority.json", authority), ("input.zip", self.inputs.bundle),
                ("intake.json", self.inputs.intake), ("scope.json", self.inputs.scope),
            ):
                path = root / name
                path.write_bytes(data)
                path.chmod(0o600)
            command = [
                sys.executable, "-m", "revenue_workforce_route_plan", str(root / "route.json"),
                "--expected-sha256", digest(raw), "--authority", str(root / "authority.json"),
                "--authority-sha256", digest(authority), "--sealed-input", str(root / "input.zip"),
                "--intake", str(root / "intake.json"), "--scope", str(root / "scope.json"),
                "--output", str(output),
            ]
            result = subprocess.run(command, capture_output=True, check=True, timeout=5)
            self.assertEqual(result.stdout.decode().strip(), digest(output.read_bytes()))
            self.assertEqual(json.loads(output.read_bytes())["sealed_worker_input"]["bundle_sha256"],
                             self.binding["bundle_sha256"])
