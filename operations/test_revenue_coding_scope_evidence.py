"""First-coding scope evidence tests use only isolated, invented share bytes."""

import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from revenue_coding_scope_evidence import _FILE_LIMIT, seal_coding_scope, verify_coding_scope
from revenue_fixture_dispatch import canonical
import test_revenue_coding_review_packet as packet_fixtures


def sha(data):
    return hashlib.sha256(data).hexdigest()


class CodingScopeEvidenceTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.share = self.root / "synthetic-share"
        self.path = self.share / "billing" / "invoice.py"
        self.path.parent.mkdir(parents=True)
        # No execution. This content is evidence bytes only.
        self.source = b"# synthetic invoice fixture\nraise RuntimeError('do not run the share')\n"
        self.path.write_bytes(self.source)
        self.request = packet_fixtures.fixture()
        self.request["files"][0]["sha256"] = sha(self.source)

    def declaration(self):
        return {
            "schema_version": 1, "classification": "AUTHORIZED_SYNTHETIC_FIXTURE",
            **{name: self.request[name] for name in (
                "company_id", "request_reference", "source_revision", "files", "checks",
            )},
        }

    def inputs(self, declaration=None):
        scope = canonical(self.declaration() if declaration is None else declaration)
        intake = canonical({**self.request, "scope_sha256": sha(scope)})
        return intake, scope, sha(intake)

    def verify(self):
        intake, scope, pin = self.inputs()
        return verify_coding_scope(intake, scope, expected_intake_sha256=pin, synthetic_share=self.share)

    def test_exact_synthetic_share_emits_no_source_bytes_or_authority(self):
        ignored = self.share / "unlisted.txt"
        ignored.write_text("must not be scanned", encoding="utf-8")
        with patch("revenue_coding_scope_evidence.os.open", wraps=os.open) as opener:
            encoded = self.verify()
            self.assertFalse(any(call.args[0] == ignored.name for call in opener.call_args_list))
        evidence = json.loads(encoded)
        self.assertEqual(evidence["status"], "HOLD")
        self.assertEqual(evidence["files"], [{
            "path": "billing/invoice.py", "sha256": sha(self.source), "size_bytes": len(self.source),
        }])
        self.assertEqual(evidence["checks"], ["invoice_rounding"])
        self.assertTrue(evidence["scoped_file_digests_verified"])
        self.assertNotIn(b"raise RuntimeError", encoded)
        for field in (
            "vcs_revision_verified", "checks_executed", "worker_execution_authorized",
            "customer_contact_authorized", "delivery_authorized", "billing_authorized", "spending_authorized",
        ):
            self.assertIs(evidence[field], False)
        self.assertEqual(encoded, self.verify())

    def test_mismatched_pins_or_scope_never_open_share_files(self):
        intake, scope, pin = self.inputs()
        with patch("revenue_coding_scope_evidence.os.open") as opener:
            with self.assertRaisesRegex(ValueError, "retained intake pin"):
                verify_coding_scope(intake, scope + b" ", expected_intake_sha256=pin, synthetic_share=self.share)
            with self.assertRaisesRegex(ValueError, "retained digest"):
                verify_coding_scope(intake + b" ", scope, expected_intake_sha256=pin, synthetic_share=self.share)
            for change in (
                {"company_id": "trading_technology"}, {"classification": "CUSTOMER"},
                {"source_revision": "d" * 40}, {"schema_version": True}, {"checks": ["different-check"]},
                {"files": [{"path": "billing/unlisted.py", "sha256": "d" * 64}]},
            ):
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, "differs"):
                    mismatch = {**self.declaration(), **change}
                    new_intake, new_scope, new_pin = self.inputs(mismatch)
                    verify_coding_scope(
                        new_intake, new_scope, expected_intake_sha256=new_pin, synthetic_share=self.share,
                    )
            opener.assert_not_called()

    def test_leaf_parent_and_share_aliases_are_rejected(self):
        real = self.root / "same-bytes.py"
        real.write_bytes(self.source)
        self.path.unlink()
        self.path.symlink_to(real)
        with self.assertRaises(OSError):
            self.verify()
        self.path.unlink()
        self.path.parent.rmdir()
        elsewhere = self.root / "other"
        elsewhere.mkdir()
        (elsewhere / "invoice.py").write_bytes(self.source)
        self.path.parent.symlink_to(elsewhere, target_is_directory=True)
        with self.assertRaises(OSError):
            self.verify()
        alternate = self.root / "alias"
        alternate.symlink_to(self.root, target_is_directory=True)
        self.share = alternate / "synthetic-share"
        with self.assertRaises(OSError):
            self.verify()

    def test_unavailable_mismatched_broad_or_hardlinked_bytes_fail(self):
        self.path.write_bytes(b"different")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.verify()
        self.path.write_bytes(b"a" * (_FILE_LIMIT + 1))
        with self.assertRaisesRegex(ValueError, "bounded regular"):
            self.verify()
        self.path.write_bytes(self.source)
        os.link(self.path, self.root / "duplicate-link")
        with self.assertRaisesRegex(ValueError, "no aliases"):
            self.verify()
        self.path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.verify()

    def test_seal_keeps_exact_reviewed_bytes_after_source_changes(self):
        ignored = self.share / "unlisted.txt"
        ignored.write_text("out-of-scope", encoding="utf-8")
        intake, scope, pin = self.inputs()
        options = {"expected_intake_sha256": pin, "synthetic_share": self.share}
        sealed = seal_coding_scope(intake, scope, **options)
        self.assertEqual(seal_coding_scope(intake, scope, **options), sealed)
        self.path.write_bytes(b"replacement after seal")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            seal_coding_scope(intake, scope, **options)
        with ZipFile(BytesIO(sealed)) as archive:
            self.assertEqual(archive.namelist(), ["scope-evidence.json", "inputs/billing/invoice.py"])
            payload = archive.read("inputs/billing/invoice.py")
            evidence = json.loads(archive.read("scope-evidence.json"))
            self.assertEqual(payload, self.source)
            self.assertEqual(sha(payload), evidence["files"][0]["sha256"])
            self.assertFalse(evidence["worker_execution_authorized"])
            self.assertFalse(evidence["delivery_authorized"])

    def test_seal_cli_has_private_output_and_refuses_overwrite(self):
        intake, scope, pin = self.inputs()
        intake_path = self.root / "intake.json"
        scope_path = self.root / "scope.json"
        output_path = self.root / "sealed-input.zip"
        intake_path.write_bytes(intake)
        scope_path.write_bytes(scope)
        command = [
            sys.executable, "-m", "revenue_coding_scope_evidence", str(intake_path),
            "--scope", str(scope_path), "--expected-intake-sha256", pin, "--synthetic-share", str(self.share),
            "--output", str(output_path), "--sealed-input-zip",
        ]
        run = subprocess.run(command, check=True, capture_output=True, timeout=10)
        self.assertEqual(run.stdout.decode().strip(), sha(output_path.read_bytes()))
        self.assertEqual(stat.S_IMODE(output_path.stat().st_mode), 0o600)
        repeated = subprocess.run(command, capture_output=True, timeout=10)
        self.assertEqual(repeated.returncode, 2)
        self.assertEqual(sha(output_path.read_bytes()), run.stdout.decode().strip())

    def test_cli_writes_only_private_evidence_and_never_runs_share(self):
        intake, scope, pin = self.inputs()
        intake_path = self.root / "intake.json"
        scope_path = self.root / "scope.json"
        output_path = self.root / "private-evidence.json"
        intake_path.write_bytes(intake)
        scope_path.write_bytes(scope)
        command = [
            sys.executable, "-m", "revenue_coding_scope_evidence", str(intake_path),
            "--scope", str(scope_path), "--expected-intake-sha256", pin, "--synthetic-share", str(self.share),
            "--output", str(output_path),
        ]
        run = subprocess.run(command, check=True, capture_output=True, timeout=10)
        self.assertEqual(run.stdout.decode().strip(), sha(output_path.read_bytes()))
        self.assertEqual(stat.S_IMODE(output_path.stat().st_mode), 0o600)
        second = subprocess.run(command, check=False, capture_output=True, timeout=10)
        self.assertEqual(second.returncode, 2)
        self.assertEqual(second.stdout, b"")
        self.assertEqual(sha(output_path.read_bytes()), run.stdout.decode().strip())
