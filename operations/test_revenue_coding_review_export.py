from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import stat
import subprocess
import sys
import unittest
from zipfile import ZipFile

from evidence_verifier import VerificationBlocked
from revenue_coding_handoff import CodingHandoffStore
from revenue_coding_review_export import build_owner_review_export
import test_revenue_coding_handoff as fixtures


def digest(data):
    return sha256(data).hexdigest()


@unittest.skipIf(fixtures.Ed25519PrivateKey is None, "Ed25519 fixture unavailable")
class RevenueOwnerReviewExportTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.CodingHandoffTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.auth = self.fixture.sign()
        self.inputs = self.fixture.inputs
        self.receipt = self.fixture.store().record(self.inputs, self.auth)
        self.store = CodingHandoffStore(database=self.fixture.path, authority=None)
        self.options = {
            "request_reference": self.auth.claim.request_reference,
            "expected_receipt_sha256": digest(self.receipt),
        }

    def test_operator_export_keeps_exact_private_evidence_and_database_unchanged(self):
        before = self.fixture.path.read_bytes()
        export = build_owner_review_export(self.store, self.inputs, **self.options)
        self.assertEqual(build_owner_review_export(self.store, self.inputs, **self.options), export)
        with ZipFile(BytesIO(export)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["audience"], "internal_owner_review_only")
            self.assertEqual(manifest["status"], "HOLD")
            self.assertFalse(manifest["release_authorized"])
            self.assertFalse(manifest["delivery_authorized"])
            self.assertFalse(manifest["worker_execution_authorized"])
            self.assertEqual(archive.read("signed-review-receipt.json"), self.receipt)
            self.assertEqual(archive.read("candidate.txt"), self.inputs.candidate)
            self.assertEqual(archive.read("sealed-input.zip"), self.inputs.bundle)
            for path, pin in manifest["members_sha256"].items():
                self.assertEqual(digest(archive.read(path)), pin)
        self.assertEqual(self.fixture.path.read_bytes(), before)

    def test_independent_receipt_pin_and_exact_validated_candidate_are_required(self):
        for pin, reason in (("", "receipt_pin_required"), ("a" * 64, "receipt_pin_mismatch")):
            with self.subTest(pin=pin), self.assertRaisesRegex(VerificationBlocked, reason):
                build_owner_review_export(self.store, self.inputs, **{**self.options, "expected_receipt_sha256": pin})
        other = b"def add(a, b):\n    return b + a\n"
        candidate = replace(self.inputs, candidate=other, expected_output_sha256=digest(other))
        with self.assertRaisesRegex(VerificationBlocked, "retained_inputs_mismatch"):
            build_owner_review_export(self.store, candidate, **self.options)

    def test_cli_uses_private_inputs_and_writes_once(self):
        root = self.fixture.fixture.root
        output = root / "owner-review.zip"
        arguments = [
            sys.executable, "-m", "revenue_coding_review_export", "--database", str(self.fixture.path),
            "--request-reference", self.options["request_reference"], "--output", str(output),
            "--receipt-sha256", self.options["expected_receipt_sha256"],
            "--bundle-sha256", self.inputs.expected_bundle_sha256,
            "--intake-sha256", self.inputs.expected_intake_sha256,
            "--candidate-sha256", self.inputs.expected_output_sha256,
        ]
        for name in ("bundle", "intake", "scope", "candidate"):
            path = root / name
            path.write_bytes(getattr(self.inputs, name))
            path.chmod(0o600)
            arguments += ["--" + name, str(path)]
        (root / "candidate").chmod(0o644)
        refused = subprocess.run(arguments, capture_output=True, check=False, timeout=5)
        self.assertEqual(refused.returncode, 2)
        self.assertFalse(output.exists())
        (root / "candidate").chmod(0o600)
        created = subprocess.run(arguments, capture_output=True, check=True, timeout=5)
        exact = output.read_bytes()
        self.assertEqual(created.stdout.decode().strip(), digest(exact))
        self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
        repeated = subprocess.run(arguments, capture_output=True, check=False, timeout=5)
        self.assertEqual(repeated.returncode, 2)
        self.assertEqual(output.read_bytes(), exact)
