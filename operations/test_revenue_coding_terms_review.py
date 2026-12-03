import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

from revenue_coding_terms_review import build_coding_terms_review
from synthetic_delivery_rehearsal import _sha
from test_revenue_coding_review_packet import fixture
import test_revenue_sealed_workforce_plan as workforce_fixtures


def terms_fixture():
    return {
        "schema": "aevora.first-coding-proposed-terms.v1",
        "company_id": "ai_revenue",
        "request_reference": "synthetic-review-1",
        "deliverable": "human_reviewed_patch_proposal_with_test_evidence",
        "acceptance_criteria": {"invoice_rounding": "Fixture total rounds to the expected CAD cents."},
        "exclusions": ["Deployment and additional files are excluded."],
    }


def materials(document, *, scope=None):
    terms = document if isinstance(document, bytes) else json.dumps(document).encode()
    intake = json.dumps({**fixture(), "scope_sha256": scope or _sha(terms)}).encode()
    return intake, terms


def review(intake, terms):
    return build_coding_terms_review(
        intake, terms, expected_intake_sha256=_sha(intake), expected_terms_sha256=_sha(terms),
    )


class CodingTermsReviewTests(unittest.TestCase):
    @unittest.skipIf(workforce_fixtures.route_fixtures.Ed25519PrivateKey is None, "Ed25519 fixture unavailable")
    def test_separate_terms_and_authenticated_workforce_can_share_exact_synthetic_intake(self):
        fixture_case = workforce_fixtures.SealedWorkforcePlanTests()
        fixture_case.setUp()
        self.addCleanup(fixture_case.doCleanups)
        inputs = fixture_case.inputs
        intake = json.loads(inputs.intake)
        document = {
            **terms_fixture(), "schema": "aevora.first-coding-proposed-terms.v2",
            "request_reference": intake["request_reference"], "scope_sha256": _sha(inputs.scope),
            "acceptance_criteria": {check: "Synthetic review has a recorded expected outcome."
                                    for check in intake["checks"]},
        }
        terms = json.dumps(document).encode()

        def build(record, scope):
            return json.loads(build_coding_terms_review(
                inputs.intake, record, expected_intake_sha256=_sha(inputs.intake),
                expected_terms_sha256=_sha(record), scope=scope,
            ))

        review = build(terms, inputs.scope)
        envelope, authority = fixture_case.envelope()
        plan = fixture_case.plan(envelope, authority, inputs)
        self.assertEqual(review["intake_sha256"], plan["sealed_worker_input"]["intake_sha256"])
        self.assertEqual(review["synthetic_scope_sha256"], plan["sealed_worker_input"]["scope_sha256"])
        self.assertEqual((review["status"], plan["status"]), ("HOLD", "HOLD"))
        self.assertFalse(review["worker_execution_authorized"])
        self.assertFalse(plan["execution_authorized"])
        for changed in (None, inputs.scope + b" "):
            with self.subTest(scope=changed), self.assertRaisesRegex(ValueError, "scope declaration"):
                build(terms, changed)
        wrong = json.dumps({**document, "scope_sha256": "0" * 64}).encode()
        with self.assertRaisesRegex(ValueError, "different intake scope"):
            build(wrong, inputs.scope)

    def test_operator_receives_exact_scope_quote_and_criteria_with_approval_pending(self):
        intake, terms = materials(terms_fixture())
        result = json.loads(review(intake, terms))
        self.assertEqual(result["status"], "HOLD")
        self.assertEqual(result["terms_sha256"], _sha(terms))
        self.assertEqual(result["intake_sha256"], _sha(intake))
        self.assertEqual(result["proposed_quote_cad_cents"], 12500)
        self.assertEqual(result["upfront_cost_cad_cents"], 0)
        self.assertEqual(result["proposed_acceptance_criteria"], terms_fixture()["acceptance_criteria"])
        self.assertEqual(result["proposed_exclusions"], terms_fixture()["exclusions"])
        self.assertTrue(all(value is False for key, value in result.items()
                            if key.endswith(("_authorized", "_verified"))))

    def test_scope_pin_mismatch_and_duplicate_terms_fail(self):
        intake, terms = materials(terms_fixture(), scope="d" * 64)
        with self.assertRaisesRegex(ValueError, "scope digests"):
            review(intake, terms)
        duplicate = b'{"company_id":"ai_revenue",' + terms[1:]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            review(*materials(duplicate))

    def test_wrong_company_request_check_or_exclusions_fail_even_when_repinned(self):
        alterations = (
            {"company_id": "trading_technology"}, {"request_reference": "other"},
            {"acceptance_criteria": {"unknown": "Bounded outcome."}},
            {"acceptance_criteria": {"invoice_rounding": "bad\nvalue"}},
            {"exclusions": []}, {"exclusions": ["Duplicate", "Duplicate"]},
        )
        for alteration in alterations:
            with self.subTest(alteration=alteration), self.assertRaises(ValueError):
                review(*materials({**terms_fixture(), **alteration}))

    def test_cli_requires_private_input_and_never_overwrites(self):
        intake, terms = materials(terms_fixture())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            intake_path, terms_path, output = (root / name for name in ("intake", "terms", "review"))
            intake_path.write_bytes(intake)
            intake_path.chmod(0o600)
            terms_path.write_bytes(terms)
            terms_path.chmod(0o644)
            command = [
                sys.executable, "-m", "revenue_coding_terms_review", "--intake", str(intake_path),
                "--terms", str(terms_path), "--intake-sha256", _sha(intake), "--terms-sha256",
                _sha(terms), "--output", str(output),
            ]
            refused = subprocess.run(command, capture_output=True, check=False, timeout=5)
            self.assertEqual(refused.returncode, 2)
            self.assertFalse(output.exists())
            terms_path.chmod(0o600)
            accepted = subprocess.run(command, capture_output=True, check=True, timeout=5)
            record = output.read_bytes()
            self.assertEqual(record, review(intake, terms))
            self.assertEqual(accepted.stdout.decode().strip(), _sha(record))
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
            refused = subprocess.run(command, capture_output=True, check=False, timeout=5)
            self.assertEqual(refused.returncode, 2)
            self.assertEqual(output.read_bytes(), record)
