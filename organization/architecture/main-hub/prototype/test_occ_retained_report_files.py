"""Protected file-backed continuity for exact already accepted receipts."""

import json
import os
import unittest

import test_occ_retained_visibility as fixture
from occ_retained_report_files import read_retained_report_files


AI, TRADING, NOW = fixture.AI, fixture.TRADING, fixture.NOW


class RetainedReportFileTests(unittest.TestCase):
    def setUp(self):
        fixture.RetainedVisibilityTests.setUp(self)
        self.inputs = self.path / "operator-private"
        self.inputs.mkdir(mode=0o700)
        self.ai_path = self.inputs / "private-ai-reference"
        self.trading_path = self.inputs / "private-trading-reference"
        self.ai_wire, self.trading_wire = self.sign(AI, 1), self.sign(TRADING, 1)
        self.accept(ai_revenue_wire=self.ai_wire, trading_wire=self.trading_wire)
        self.stage(self.ai_path, self.ai_wire)
        self.stage(self.trading_path, self.trading_wire)
        self.files = {"ai_revenue_path": self.ai_path, "trading_path": self.trading_path,
                      "file_owner_uids": {AI: os.getuid(), TRADING: os.getuid()}}

    prove = fixture.RetainedVisibilityTests.prove
    initialize = fixture.RetainedVisibilityTests.initialize
    sign = fixture.RetainedVisibilityTests.sign
    accept = fixture.RetainedVisibilityTests.accept
    state_bytes = fixture.RetainedVisibilityTests.state_bytes

    @staticmethod
    def stage(path, wire):
        path.touch(mode=0o600, exist_ok=False)
        path.write_bytes(wire)

    def view_files(self, **changes):
        return read_retained_report_files(**{**self.options, **self.files, **changes})

    def test_private_exact_files_resume_read_only_without_path_or_wire_exposure(self):
        before = self.state_bytes()
        report = self.view_files()
        for company in (AI, TRADING):
            self.assertTrue(report["companies"][company]["verified_retained_receipt"])
            self.assertEqual(self.anchor.read(company).count, 1)
        self.assertEqual(self.state_bytes(), before)
        self.assertEqual(self.ai_path.read_bytes(), self.ai_wire)
        self.assertNotIn("private-ai-reference", json.dumps(report))
        self.assertNotIn("signature_hex", json.dumps(report))

    def test_missing_or_wrong_owner_is_scope_local(self):
        absent = self.inputs / "does-not-exist"
        report = self.view_files(ai_revenue_path=absent)
        self.assertEqual(report["companies"][AI]["input_status"], "MISSING")
        self.assertFalse(absent.exists())
        self.assertTrue(report["companies"][TRADING]["verified_retained_receipt"])
        report = self.view_files(file_owner_uids={AI: os.getuid() + 1, TRADING: os.getuid()})
        self.assertEqual(report["companies"][AI]["input_status"], "REJECTED")
        self.assertTrue(report["companies"][TRADING]["verified_retained_receipt"])

    def test_symlink_hardlink_oversize_and_widened_access_are_denied(self):
        link = self.inputs / "same-wire-link"
        link.symlink_to(self.ai_path)
        self.assertEqual(self.view_files(ai_revenue_path=link)["companies"][AI]["input_status"], "REJECTED")
        link.unlink()
        os.link(self.ai_path, link)
        self.assertEqual(self.view_files()["companies"][AI]["input_status"], "REJECTED")
        link.unlink()
        oversize = self.inputs / "too-large"
        self.stage(oversize, b"x" * 65537)
        self.assertEqual(self.view_files(ai_revenue_path=oversize)["companies"][AI]["input_status"], "REJECTED")
        self.ai_path.chmod(0o640)
        self.assertEqual(self.view_files()["companies"][AI]["input_status"], "REJECTED")

    def test_file_scope_and_exact_accepted_digest_are_still_verified(self):
        result = self.view_files(ai_revenue_path=self.trading_path)
        self.assertEqual(result["companies"][AI]["input_status"], "REJECTED")
        self.assertTrue(result["companies"][TRADING]["verified_retained_receipt"])
        newer = self.inputs / "signed-but-unaccepted"
        self.stage(newer, self.sign(AI, 2))
        self.assertEqual(self.view_files(ai_revenue_path=newer)["companies"][AI]["input_status"], "REJECTED")
