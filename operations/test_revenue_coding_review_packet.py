import hashlib
import json
from pathlib import Path
import stat
import tempfile
import unittest

from revenue_coding_review_packet import _write_owner_private, prepare_coding_review_packet


def fixture():
    return {
        "schema_version": 1, "company_id": "ai_revenue", "request_reference": "synthetic-review-1",
        "source_revision": "a" * 40, "scope_sha256": "b" * 64,
        "files": [{"path": "billing/invoice.py", "sha256": "c" * 64}],
        "checks": ["invoice_rounding"], "quote_cad_cents": 12500, "upfront_cost_cad_cents": 0,
    }


def prepare(request):
    raw = json.dumps(request).encode()
    return prepare_coding_review_packet(raw, expected_sha256=hashlib.sha256(raw).hexdigest())


class CodingReviewPacketTests(unittest.TestCase):
    def test_exact_review_packet_cannot_authorize_work(self):
        request = fixture()
        packet = prepare(request)
        self.assertEqual(packet, prepare(request))
        record = json.loads(packet)
        self.assertEqual(record["intake"], request)
        self.assertEqual(record["status"], "HOLD")
        self.assertEqual(record["audience"], "internal_owner_review_only")
        for key in ("worker_execution", "customer_contact", "delivery", "billing", "spending"):
            self.assertIs(record[f"{key}_authorized"], False)

    def test_wrong_exact_byte_pin_and_duplicate_field_fail(self):
        raw = json.dumps(fixture()).encode()
        with self.assertRaisesRegex(ValueError, "retained digest"):
            prepare_coding_review_packet(raw + b" ", expected_sha256=hashlib.sha256(raw).hexdigest())
        duplicate = b'{"company_id":"ai_revenue",' + raw[1:]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            prepare_coding_review_packet(
                duplicate, expected_sha256=hashlib.sha256(duplicate).hexdigest(),
            )

    def test_cross_company_script_and_cost_values_fail(self):
        for changes in (
            {"company_id": "trading_technology"}, {"upfront_cost_cad_cents": False},
            {"upfront_cost_cad_cents": 1}, {"quote_cad_cents": True},
            {"checks": ["python -m unittest"]}, {"checks": ["https://example.invalid/"]},
            {"model_route": "claude"}, {"delivery_authorized": True},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                prepare({**fixture(), **changes})

    def test_file_scope_rejects_traversal_wildcards_and_case_aliases(self):
        for path in ("../invoice.py", "/tmp/input", "billing/*.py", "billing/invoice.py\n",
                     "billing\\invoice.py", "billing//invoice.py"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                prepare({**fixture(), "files": [{"path": path, "sha256": "b" * 64}]})
        request = fixture()
        request["files"].append({"path": "BILLING/Invoice.py", "sha256": "d" * 64})
        with self.assertRaisesRegex(ValueError, "case-aliased"):
            prepare(request)

    def test_output_private_exclusive_and_alias_resistant(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "review.json"
            packet = prepare(fixture())
            _write_owner_private(output, packet)
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
            with self.assertRaises(FileExistsError):
                _write_owner_private(output, b"replaced")
            self.assertEqual(output.read_bytes(), packet)
            alias = root / "alias"
            alias.symlink_to(root, target_is_directory=True)
            with self.assertRaises(OSError):
                _write_owner_private(alias / "another.json", packet)
            root.chmod(0o750)
            with self.assertRaisesRegex(ValueError, "0700"):
                _write_owner_private(root / "another.json", packet)
