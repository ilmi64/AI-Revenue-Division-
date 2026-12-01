"""Protected once-only local handoff for previously accepted OCC wire."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from stat import S_IMODE
import unittest
from unittest.mock import patch

import test_occ_retained_report_files as fixture
from occ_retained_report_files import stage_retained_report_file


AI, TRADING, NOW = fixture.AI, fixture.TRADING, fixture.NOW


class RetainedReportStagingTests(unittest.TestCase):
    def setUp(self):
        fixture.RetainedReportFileTests.setUp(self)
        self.destination = self.inputs / "private-retention-destination"
        self.stage_options = {
            "company": AI, "path": self.destination, "file_owner_uid": os.geteuid(),
            "wire": self.ai_wire, "trust": self.trust[AI], "journal": self.journals[AI],
            "witnessed_enrollment_pin": self.anchor.enrollment_pins[AI], "now": NOW,
        }

    prove = fixture.RetainedReportFileTests.prove
    initialize = fixture.RetainedReportFileTests.initialize
    sign = fixture.RetainedReportFileTests.sign
    accept = fixture.RetainedReportFileTests.accept
    state_bytes = fixture.RetainedReportFileTests.state_bytes
    stage = staticmethod(fixture.RetainedReportFileTests.stage)
    view_files = fixture.RetainedReportFileTests.view_files

    def retain(self, **changes):
        return stage_retained_report_file(**{**self.stage_options, **changes})

    def test_exact_bytes_staged_once_and_read_back_without_changing_custody(self):
        custody = self.state_bytes()
        self.assertIsNone(self.retain())
        self.assertEqual(self.destination.read_bytes(), self.ai_wire)
        info = self.destination.stat()
        self.assertEqual(S_IMODE(info.st_mode), 0o600)
        self.assertEqual(info.st_nlink, 1)
        self.assertTrue(self.view_files(ai_revenue_path=self.destination)["companies"][AI]["verified_retained_receipt"])
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.retain()
        self.assertEqual(self.destination.read_bytes(), self.ai_wire)
        self.assertEqual(self.state_bytes(), custody)
        self.assertEqual(list(self.inputs.glob(".occ-retained-*")), [])

    def test_unaccepted_expired_wrong_company_and_wrong_pin_never_write(self):
        for wrong in (
            {"wire": self.sign(AI, 2)}, {"now": NOW + timedelta(seconds=31)},
            {"wire": self.trading_wire},
            {"witnessed_enrollment_pin": self.anchor.enrollment_pins[TRADING]},
            {"file_owner_uid": os.geteuid() + 1},
        ):
            with self.subTest(wrong=set(wrong)), self.assertRaises(ValueError):
                self.retain(**wrong)
            self.assertFalse(self.destination.exists())
            self.assertEqual(list(self.inputs.glob(".occ-retained-*")), [])

    def test_private_directory_and_no_clobber_symlink_guards(self):
        alias = self.path / "same-dir-alias"
        alias.symlink_to(self.inputs, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "owner-private"):
            self.retain(path=alias / self.destination.name)
        self.assertFalse(self.destination.exists())
        self.destination.symlink_to(self.trading_path)
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.retain()
        self.assertTrue(self.destination.is_symlink())
        self.assertEqual(self.trading_path.read_bytes(), self.trading_wire)

    def test_failed_link_and_concurrent_no_clobber_leave_no_temp_files(self):
        with patch("occ_retained_report_files.os.link", side_effect=OSError("synthetic link failure")):
            with self.assertRaisesRegex(OSError, "synthetic"):
                self.retain()
        self.assertFalse(self.destination.exists())
        self.assertEqual(list(self.inputs.glob(".occ-retained-*")), [])

        def attempt(_):
            try:
                self.retain()
            except ValueError:
                return False
            return True

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(attempt, range(2)), (True, False))
        self.assertEqual(self.destination.read_bytes(), self.ai_wire)
        self.assertEqual(list(self.inputs.glob(".occ-retained-*")), [])
