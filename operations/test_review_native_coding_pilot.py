from hashlib import sha256
import json
from pathlib import Path
import unittest

from review_native_coding_pilot import review_pilot_output


def read_review(candidate):
    return json.loads(review_pilot_output(candidate, expected_output_sha256=sha256(candidate).hexdigest()))


class NativeCodingPilotReviewTests(unittest.TestCase):
    def test_correct_candidate_satisfies_seven_checks_with_all_authority_false(self):
        review = read_review(b"def add(x: int, y: int) -> int:\n    return y + x\n")
        self.assertEqual(review["status"], "READY_FOR_INDEPENDENT_REVIEW")
        self.assertEqual(len(review["checks"]), 7)
        self.assertTrue(all(case["passed"] for case in review["checks"]))
        prompt = Path(__file__).parent / "fixtures" / "native-pilot-prompt.txt"
        self.assertEqual(review["prompt_sha256"], sha256(prompt.read_bytes()).hexdigest())
        self.assertEqual(review["commissioning_status"], "HOLD")
        for field in ("candidate_executed", "native_execution_verified", "worker_execution_authorized",
                      "delivery_authorized", "release_authorized"):
            self.assertIs(review[field], False)

    def test_known_arithmetic_defect_is_reported_then_corrected_candidate_passes(self):
        incorrect = read_review(b"def add(a, b):\n    return a - b\n")
        self.assertEqual(incorrect["reason"], "arithmetic_check_failed")
        self.assertEqual(incorrect["status"], "HOLD")
        self.assertIn({"case": "negative", "passed": False}, incorrect["checks"])
        self.assertEqual(read_review(b"def add(a, b):\n    return a + b\n")["status"],
                         "READY_FOR_INDEPENDENT_REVIEW")

    def test_rejects_execution_shapes_even_in_unreached_branches(self):
        for candidate in (
            b"import sys\ndef add(a, b):\n    return a + b",
            b"@other\ndef add(a, b):\n    return a + b",
            b"def add(a, b=print('bad')):\n    return a + b",
            b"def add(a, b):\n    return a + b if True else print('bad')",
            b"def add(a, b):\n    return open('out')",
            b"def add(a, b):\n    return a + b\nprint('bad')",
            b"def add(a, b):\n    return unknown + b",
            b"```python\ndef add(a, b):\n    return a + b\n```",
        ):
            with self.subTest(candidate=candidate):
                review = read_review(candidate)
                self.assertEqual(review["reason"], "candidate_outside_fixture_grammar")
                self.assertEqual(review["checks"], [])
                self.assertIs(review["candidate_executed"], False)

    def test_exact_byte_pin_and_size_are_required(self):
        sample = b"def add(a,b): return a+b"
        with self.assertRaisesRegex(ValueError, "retained digest"):
            review_pilot_output(sample + b" ", expected_output_sha256=sha256(sample).hexdigest())
        for invalid in (b"", b" " * 4097):
            with self.subTest(length=len(invalid)), self.assertRaisesRegex(ValueError, "exceeds 4096"):
                read_review(invalid)
