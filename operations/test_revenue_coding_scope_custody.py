"""Check private synthetic ZIP custody against independently retained pins."""

import hashlib
from io import BytesIO
import json
from pathlib import Path
import stat
import subprocess
import sys
import unittest
from unittest.mock import patch
import warnings
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from revenue_coding_scope_custody import verify_sealed_inputs
from revenue_coding_scope_evidence import seal_coding_scope
from revenue_fixture_dispatch import canonical
import test_revenue_coding_scope_evidence as scope_fixtures


def sha(data):
    return hashlib.sha256(data).hexdigest()


class CodingScopeCustodyTests(unittest.TestCase):
    def setUp(self):
        fixture = scope_fixtures.CodingScopeEvidenceTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.intake, self.scope, self.intake_pin = fixture.inputs()
        self.bundle = seal_coding_scope(
            self.intake, self.scope, expected_intake_sha256=self.intake_pin, synthetic_share=fixture.share,
        )

    def verify(self, bundle=None, pin=None):
        bundle = self.bundle if bundle is None else bundle
        return verify_sealed_inputs(
            bundle, self.intake, self.scope, expected_bundle_sha256=sha(bundle) if pin is None else pin,
            expected_intake_sha256=self.intake_pin,
        )

    def members(self):
        with ZipFile(BytesIO(self.bundle)) as archive:
            return [(entry.filename, archive.read(entry)) for entry in archive.infolist()]

    @staticmethod
    def archive(entries, *, compression=ZIP_STORED, private_metadata=True):
        result = BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with ZipFile(result, "w") as archive:
                for name, content in entries:
                    entry = ZipInfo(name)
                    if private_metadata:
                        entry.create_system = 3
                        entry.external_attr = 0o100600 << 16
                    archive.writestr(entry, content, compress_type=compression)
        return result.getvalue()

    def test_exact_closed_archive_is_verified_without_extraction_or_source_reopen(self):
        self.fixture.path.unlink()
        with patch.object(ZipFile, "extract") as extract, patch.object(ZipFile, "extractall") as extract_all:
            evidence = self.verify()
            extract.assert_not_called()
            extract_all.assert_not_called()
        report = json.loads(evidence)
        self.assertEqual(evidence, self.verify())
        self.assertEqual(report["bundle_sha256"], sha(self.bundle))
        self.assertEqual(report["verified_member_count"], 1)
        self.assertEqual(report["status"], "HOLD")
        for field in (
            "vcs_revision_verified", "inputs_extracted", "checks_executed", "worker_execution_authorized",
            "customer_contact_authorized", "delivery_authorized", "release_authorized", "billing_authorized",
            "spending_authorized",
        ):
            self.assertIs(report[field], False)
        self.assertNotIn(self.fixture.source, evidence)

    def test_retained_bundle_and_intake_pins_fail_before_zip_parsing(self):
        with patch("revenue_coding_scope_custody.ZipFile") as archive:
            with self.assertRaisesRegex(ValueError, "retained digest"):
                self.verify(self.bundle + b"modified", pin=sha(self.bundle))
            with self.assertRaisesRegex(ValueError, "retained digest"):
                verify_sealed_inputs(
                    self.bundle, self.intake + b" ", self.scope,
                    expected_bundle_sha256=sha(self.bundle), expected_intake_sha256=self.intake_pin,
                )
            archive.assert_not_called()

    def test_missing_extra_reordered_duplicate_or_traversing_members_block(self):
        entries = self.members()
        for altered in (
            entries[:1], [*entries, ("../outside", b"synthetic")], [*entries, entries[-1]],
            list(reversed(entries)), [entries[0], ("inputs/../outside.py", entries[1][1])],
        ):
            with self.subTest(altered=[name for name, _ in altered]), self.assertRaisesRegex(
                ValueError, "unexpected or missing",
            ):
                self.verify(self.archive(altered))

    def test_altered_sources_evidence_metadata_or_suffix_block_even_with_new_pin(self):
        entries = self.members()
        corrupted_evidence = json.loads(entries[0][1])
        corrupted_evidence["delivery_authorized"] = True
        for archive, reason in (
            (self.archive([entries[0], (entries[1][0], b"changed source")]), "scope pin"),
            (self.archive([(entries[0][0], canonical(corrupted_evidence) + b"\n"), entries[1]]), "canonical"),
            (self.archive(entries, private_metadata=False), "canonical"),
            (self.archive(entries, compression=ZIP_DEFLATED), "unsupported member"),
            (self.bundle + b"appended", "canonical"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                self.verify(archive)

    def test_cli_private_qa_handoff_denies_lineage_and_preserves_fixed_qa_hold(self):
        root = self.fixture.root
        bundle = root / "sealed-inputs.zip"
        intake = root / "intake.json"
        scope = root / "scope.json"
        candidate = root / "synthetic-candidate.py"
        for path, value in ((bundle, self.bundle), (intake, self.intake), (scope, self.scope)):
            path.write_bytes(value)
        bundle.chmod(0o600)
        for expression, expected_return, qa_state in (
            (b"left + right", 0, "READY_FOR_INDEPENDENT_REVIEW"), (b"left - right", 3, "HOLD"),
        ):
            with self.subTest(expression=expression):
                source = b"def add(left, right):\n    return " + expression + b"\n"
                candidate.write_bytes(source)
                output = root / f"handoff-{expected_return}.json"
                ran = subprocess.run([
                    sys.executable, "-m", "revenue_coding_scope_custody", str(bundle),
                    "--expected-bundle-sha256", sha(self.bundle), "--intake", str(intake),
                    "--expected-intake-sha256", self.intake_pin, "--scope", str(scope),
                    "--candidate", str(candidate), "--expected-output-sha256", sha(source),
                    "--output", str(output),
                ], check=False, capture_output=True, timeout=10)
                self.assertEqual(ran.returncode, expected_return, ran.stderr)
                self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
                self.assertEqual(ran.stdout.decode().strip(), sha(output.read_bytes()))
                report = json.loads(output.read_bytes())
                self.assertEqual(report["status"], "HOLD")
                self.assertEqual(report["fixed_prompt_qa"]["status"], qa_state)
                self.assertEqual(report["fixed_prompt_qa"]["output_sha256"], sha(source))
                self.assertEqual(report["sealed_input_custody"]["bundle_sha256"], sha(self.bundle))
                self.assertIs(report["fixed_prompt_qa"]["candidate_executed"], False)
                self.assertIs(report["input_to_output_lineage_verified"], False)
                self.assertIs(report["release_authorized"], False)

    def test_cli_refuses_nonprivate_bundle_without_writing_evidence(self):
        root = self.fixture.root
        bundle, intake, scope, output = (root / name for name in (
            "share.zip", "intake.json", "scope.json", "output.json",
        ))
        for path, data in ((bundle, self.bundle), (intake, self.intake), (scope, self.scope)):
            path.write_bytes(data)
        bundle.chmod(0o644)
        result = subprocess.run([
            sys.executable, "-m", "revenue_coding_scope_custody", str(bundle),
            "--expected-bundle-sha256", sha(self.bundle), "--intake", str(intake),
            "--expected-intake-sha256", self.intake_pin, "--scope", str(scope), "--output", str(output),
        ], check=False, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"mode 0600", result.stderr)
        self.assertFalse(output.exists())
