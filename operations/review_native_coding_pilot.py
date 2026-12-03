"""Check the pinned synthetic coding prompt's output without executing candidate code."""

import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import re

from revenue_coding_review_packet import _write_owner_private
from revenue_coding_scope_evidence import _read_regular
from revenue_fixture_dispatch import canonical


_MAX_BYTES = 4096
_PROMPT_SHA256 = "05e35b5b43dbda72f293b70b796878d169f3e5f64187d7f59eb72d56ac471e42"
_SHA256 = re.compile(r"[a-f0-9]{64}")
_CASES = (
    ("positive", 7, 5), ("mixed_sign_left", -3, 5), ("mixed_sign_right", 6, -8),
    ("negative", -3, -5), ("zero", 0, 5), ("both_zero", 0, 0),
    ("large_integer", 2**128, -1),
)


class CandidateShapeError(ValueError):
    """The candidate is outside the approved grammar for this fixture."""


def _int_annotation(node):
    return node is None or isinstance(node, ast.Name) and node.id == "int"


def _parse_add(source):
    module = ast.parse(source.decode("utf-8"))
    if len(module.body) != 1 or not isinstance(module.body[0], ast.FunctionDef):
        raise CandidateShapeError
    function = module.body[0]
    args = function.args
    if (
        function.name != "add" or function.decorator_list or getattr(function, "type_params", ())
        or not _int_annotation(function.returns)
        or args.posonlyargs or args.vararg or args.kwonlyargs or args.kwarg or args.defaults
        or len(args.args) != 2 or len({arg.arg for arg in args.args}) != 2
        or not all(_int_annotation(arg.annotation) for arg in args.args)
        or len(function.body) != 1 or not isinstance(function.body[0], ast.Return)
    ):
        raise CandidateShapeError
    return [arg.arg for arg in args.args], function.body[0].value


def _arithmetic(node, values, *, depth=0):
    if depth > 4:
        raise CandidateShapeError
    if isinstance(node, ast.Name) and node.id in values:
        return values[node.id]
    if isinstance(node, ast.Constant) and type(node.value) is int and abs(node.value) <= 65536:
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in (ast.Add, ast.Sub):
        left = _arithmetic(node.left, values, depth=depth + 1)
        right = _arithmetic(node.right, values, depth=depth + 1)
        return left + right if isinstance(node.op, ast.Add) else left - right
    raise CandidateShapeError


def review_pilot_output(source: bytes, *, expected_output_sha256: str) -> bytes:
    """Verify exact bytes and calculate fixed checks using a small arithmetic interpreter."""
    if type(source) is not bytes or not 0 < len(source) <= _MAX_BYTES:
        raise ValueError("coding pilot output is empty or exceeds 4096 bytes")
    actual = sha256(source).hexdigest()
    if (
        type(expected_output_sha256) is not str or not _SHA256.fullmatch(expected_output_sha256)
        or actual != expected_output_sha256
    ):
        raise ValueError("coding pilot output differs from the independently retained digest")
    cases = []
    try:
        parameters, expression = _parse_add(source)
        for case, left, right in _CASES:
            result = _arithmetic(expression, dict(zip(parameters, (left, right))))
            cases.append({"case": case, "passed": result == left + right})
    except (SyntaxError, UnicodeError, RecursionError, CandidateShapeError):
        reason = "candidate_outside_fixture_grammar"
    else:
        reason = None if all(case["passed"] for case in cases) else "arithmetic_check_failed"

    return canonical({
        "schema": "aevora.synthetic-coding-pilot-qa.v1",
        "company_id": "ai_revenue",
        "audience": "internal_owner_review_only",
        "status": "READY_FOR_INDEPENDENT_REVIEW" if reason is None else "HOLD",
        "reason": reason,
        "prompt_sha256": _PROMPT_SHA256,
        "output_sha256": actual,
        "checks": cases,
        "commissioning_status": "HOLD",
        "candidate_executed": False,
        "native_execution_verified": False,
        "worker_execution_authorized": False,
        "delivery_authorized": False,
        "release_authorized": False,
    }) + b"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--expected-output-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = review_pilot_output(
            _read_regular(args.candidate), expected_output_sha256=args.expected_output_sha256,
        )
        _write_owner_private(args.output, report)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Coding pilot QA refused: {error}\n")
    print(sha256(report).hexdigest())
    if json.loads(report)["status"] == "HOLD":
        parser.exit(3)


if __name__ == "__main__":
    main()
