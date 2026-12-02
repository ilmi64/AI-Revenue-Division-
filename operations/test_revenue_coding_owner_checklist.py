import json
import stat
import subprocess
import sys
import unittest

from evidence_verifier import VerificationBlocked
from revenue_coding_owner_checklist import build_owner_checklist
from revenue_coding_review_export import build_owner_review_export
import test_revenue_coding_review_export as fixtures


@unittest.skipIf(fixtures.fixtures.Ed25519PrivateKey is None, "Ed25519 fixture unavailable")
class OwnerChecklistTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.RevenueOwnerReviewExportTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.export = build_owner_review_export(
            self.fixture.store, self.fixture.inputs, **self.fixture.options,
        )
        self.pins = {
            "expected_export_sha256": fixtures.digest(self.export),
            "expected_receipt_sha256": fixtures.digest(self.fixture.receipt),
        }

    def test_exact_packet_produces_private_pending_owner_checklist_without_store(self):
        self.fixture.fixture.path.unlink()
        checklist = build_owner_checklist(self.export, **self.pins)
        self.assertEqual(checklist, build_owner_checklist(self.export, **self.pins))
        result = json.loads(checklist)
        intake = json.loads(self.fixture.inputs.intake)
        self.assertEqual(result["status"], "HOLD")
        self.assertEqual(result["audience"], "internal_owner_review_only")
        self.assertEqual(result["proposed_quote_cad_cents"], intake["quote_cad_cents"])
        self.assertEqual(result["scoped_files"], intake["files"])
        self.assertEqual(result["proposed_check_labels"], intake["checks"])
        self.assertTrue(all(value in {"PENDING", "NOT_GRANTED"}
                            for value in result["pending_owner_decisions"].values()))
        self.assertTrue(all(value is False for key, value in result.items()
                            if key.endswith(("_authorized", "_verified"))))
        self.assertNotIn(self.fixture.inputs.candidate, checklist)

    def test_rejects_mismatched_pins_and_noncanonical_zip_even_if_repinned(self):
        for pin, reason in (
            ("expected_export_sha256", "export_pin_mismatch"),
            ("expected_receipt_sha256", "receipt_pin_mismatch"),
        ):
            with self.subTest(pin=pin), self.assertRaisesRegex(VerificationBlocked, reason):
                build_owner_checklist(self.export, **{**self.pins, pin: "a" * 64})
        changed = self.export + b"trailing bytes"
        with self.assertRaisesRegex(VerificationBlocked, "export_not_canonical"):
            build_owner_checklist(
                changed, **{**self.pins, "expected_export_sha256": fixtures.digest(changed)},
            )

    def test_cli_requires_private_input_and_writes_only_once(self):
        root = self.fixture.fixture.fixture.root
        source, target = root / "owner-export.zip", root / "owner-checklist.json"
        source.write_bytes(self.export)
        source.chmod(0o644)
        arguments = [
            sys.executable, "-m", "revenue_coding_owner_checklist", str(source),
            "--export-sha256", self.pins["expected_export_sha256"],
            "--receipt-sha256", self.pins["expected_receipt_sha256"], "--output", str(target),
        ]
        refused = subprocess.run(arguments, capture_output=True, check=False, timeout=5)
        self.assertEqual(refused.returncode, 2)
        self.assertFalse(target.exists())
        source.chmod(0o600)
        created = subprocess.run(arguments, capture_output=True, check=True, timeout=5)
        original = target.read_bytes()
        self.assertEqual(created.stdout.decode().strip(), fixtures.digest(original))
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        refused = subprocess.run(arguments, capture_output=True, check=False, timeout=5)
        self.assertEqual(refused.returncode, 2)
        self.assertEqual(target.read_bytes(), original)
