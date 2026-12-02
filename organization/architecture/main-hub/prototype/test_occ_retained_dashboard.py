"""End-to-end review of enrolled company files through the local dashboard."""

from contextlib import redirect_stdout
from datetime import datetime
from hashlib import sha256
from io import StringIO
import json
import os
import unittest
from unittest.mock import patch

import test_occ_publisher_enrollment as fixture
from occ_retained_dashboard import main, review_retained_dashboard
from occ_retained_report_files import stage_retained_report_file
from occ_signed_visibility import ReceiptJournal, build_authenticated_visibility


AI, TRADING, NOW = fixture.AI, fixture.TRADING, fixture.NOW


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls.fromisoformat(NOW.isoformat())


class RetainedDashboardTests(unittest.TestCase):
    def setUp(self):
        fixture.PublisherEnrollmentTests.setUp(self)
        authority_dir = self.path / "independent"
        authority_dir.mkdir(mode=0o700)
        self.enrollment_path = authority_dir / "private-authority"
        anchor = self.initialize()
        self.files = {}
        self.configs = {}
        journals = {}
        for company in self.trust:
            directory = self.path / f"private-{company}"
            directory.mkdir(mode=0o700)
            journals[company] = ReceiptJournal.initialize(directory / "private-receipts",
                                                          company_id=company, anchor=anchor)
            self.files[company] = directory / "private-profile"
            trust = self.trust[company]
            self.configs[company] = {
                "company_id": company, "wire_path": str(directory / "private-retained-wire"),
                "journal_path": str(journals[company].path), "authority_path": str(anchor.path),
                "owner_uids": dict.fromkeys(("wire", "journal", "authority"), os.geteuid()),
                "custodian_public_key": self.approval_keys[company].hex(),
                "enrollment_pin": anchor.enrollment_pins[company],
                "publisher": {
                    "publisher_id": trust.publisher_id, "key_id": trust.key_id,
                    "public_key": trust.public_key.hex(), "source_revision": trust.source_revision,
                    "valid_from": trust.valid_from.isoformat(), "valid_until": trust.valid_until.isoformat(),
                },
            }
        wires = {company: self.sign(company, 1) for company in self.trust}
        build_authenticated_visibility(
            ai_revenue_wire=wires[AI], trading_wire=wires[TRADING],
            trust_by_company=self.trust, journal_by_company=journals,
            witnessed_enrollment_pins=anchor.enrollment_pins, now=NOW,
        )
        self.state = [anchor.path]
        for company, config in self.configs.items():
            stage_retained_report_file(
                company=company, path=config["wire_path"], file_owner_uid=os.geteuid(), wire=wires[company],
                trust=self.trust[company], journal=journals[company],
                witnessed_enrollment_pin=config["enrollment_pin"], now=NOW,
            )
            self.files[company].touch(mode=0o600)
            self.files[company].write_text(json.dumps(config))
            self.state.extend((journals[company].path, self.files[company]))

    prove = fixture.PublisherEnrollmentTests.prove
    initialize = fixture.PublisherEnrollmentTests.initialize
    sign = fixture.PublisherEnrollmentTests.sign

    def review(self):
        return review_retained_dashboard(aevora_profile=self.files[AI], trading_profile=self.files[TRADING], now=NOW)

    def test_cli_renders_existing_html_and_remains_read_only(self):
        before = [sha256(path.read_bytes()).digest() for path in self.state]
        options = ["occ_retained_dashboard", "--aevora-profile", str(self.files[AI]),
                   "--trading-profile", str(self.files[TRADING])]
        with patch("sys.argv", options), patch("occ_retained_dashboard.datetime", FixedClock):
            with redirect_stdout(StringIO()) as output:
                main()
        html = output.getvalue()
        self.assertEqual(html.count("Latest retained receipt matched"), 2)
        self.assertNotIn("private-", html)
        self.assertNotIn(self.configs[AI]["enrollment_pin"], html)
        self.assertEqual(before, [sha256(path.read_bytes()).digest() for path in self.state])

    def test_corrupt_or_peer_profile_does_not_hide_peer(self):
        for raw in (json.dumps(self.configs[TRADING]), '{"company_id":"x","company_id":"y"}'):
            with self.subTest(raw=raw):
                self.files[AI].write_text(raw)
                report = self.review()
                self.assertEqual(report["companies"][AI]["input_status"], "REJECTED")
                self.assertTrue(report["companies"][TRADING]["verified_retained_receipt"])

    def test_bad_protected_config_and_absent_wire_remain_distinct(self):
        config = self.configs[AI]
        config["wire_path"] = str(self.files[AI].with_name("absent-wire"))
        self.files[AI].write_text(json.dumps(config))
        self.assertEqual(self.review()["companies"][AI]["input_status"], "MISSING")
        self.files[AI].chmod(0o640)
        self.assertEqual(self.review()["companies"][AI]["input_status"], "REJECTED")
        self.assertTrue(self.review()["companies"][TRADING]["verified_retained_receipt"])

    def test_cli_review_json_omits_unreported_council_data_and_private_configuration(self):
        options = ["occ_retained_dashboard", "--aevora-profile", str(self.files[AI]), "--format", "review-json"]
        with patch("sys.argv", options), patch("occ_retained_dashboard.datetime", FixedClock):
            with redirect_stdout(StringIO()) as output:
                main()
        raw = output.getvalue()
        report = json.loads(raw)
        self.assertEqual(report["companies"][AI]["retained_report"], "VERIFIED")
        self.assertEqual(report["companies"][AI]["council_review"], {"state": "NOT_REPORTED"})
        self.assertEqual(report["companies"][TRADING]["retained_report"], "UNAVAILABLE")
        self.assertNotIn("private-", raw)
