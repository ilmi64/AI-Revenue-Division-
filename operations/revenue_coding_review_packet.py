"""Bind first-service intake metadata for private owner review, without dispatch."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat

from revenue_fixture_dispatch import canonical


_MAX_BYTES = 64 * 1024
_FIELDS = {
    "schema_version", "company_id", "request_reference", "source_revision",
    "scope_sha256", "files", "checks", "quote_cad_cents", "upfront_cost_cad_cents",
}
_DIGEST = re.compile(r"[0-9a-f]{64}")
_REVISION = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
_LABEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}")


def _unique_keys(entries):
    result = {}
    for key, value in entries:
        if key in result:
            raise ValueError("duplicate intake field")
        result[key] = value
    return result


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _safe_relative_path(value):
    return (isinstance(value, str) and len(value) <= 240
            and all(_matches(_LABEL, part) for part in value.split("/")))


def prepare_coding_review_packet(intake: bytes, *, expected_sha256: str) -> bytes:
    """Validate a bounded metadata packet against a separately retained exact-byte pin."""
    if type(intake) is not bytes or not 0 < len(intake) <= _MAX_BYTES:
        raise ValueError("intake metadata exceeds the permitted size")
    actual = hashlib.sha256(intake).hexdigest()
    if not _matches(_DIGEST, expected_sha256) or actual != expected_sha256:
        raise ValueError("intake metadata does not match the retained digest")
    try:
        request = json.loads(intake.decode("utf-8"), object_pairs_hook=_unique_keys)
    except (UnicodeError, RecursionError, json.JSONDecodeError) as error:
        raise ValueError("invalid intake metadata encoding") from error
    if (
        not isinstance(request, dict) or set(request) != _FIELDS
        or type(request["schema_version"]) is not int or request["schema_version"] != 1
        or request["company_id"] != "ai_revenue"
        or not _matches(_LABEL, request["request_reference"])
        or not _matches(_REVISION, request["source_revision"])
        or not _matches(_DIGEST, request["scope_sha256"])
    ):
        raise ValueError("invalid first coding review identity or scope")

    files, checks = request["files"], request["checks"]
    if not isinstance(files, list) or not 1 <= len(files) <= 8:
        raise ValueError("one to eight explicitly scoped files are required")
    paths = set()
    for item in files:
        if (
            not isinstance(item, dict) or set(item) != {"path", "sha256"}
            or not _safe_relative_path(item["path"]) or not _matches(_DIGEST, item["sha256"])
        ):
            raise ValueError("invalid file path or pin in first coding review")
        path = item["path"].casefold()
        if path in paths:
            raise ValueError("duplicate or case-aliased file")
        paths.add(path)

    if not isinstance(checks, list) or not 1 <= len(checks) <= 8:
        raise ValueError("one to eight local check identifiers are required")
    if not all(_matches(_LABEL, check) for check in checks) or len(set(checks)) != len(checks):
        raise ValueError("check identifiers must be unique labels")
    quote, cost = request["quote_cad_cents"], request["upfront_cost_cad_cents"]
    if type(quote) is not int or quote <= 0 or type(cost) is not int or cost != 0:
        raise ValueError("require a positive fixed CAD quote and exact zero upfront cost")

    return canonical({
        "schema": "aevora.first-coding-review.v1",
        "company_id": "ai_revenue",
        "audience": "internal_owner_review_only",
        "status": "HOLD",
        "intake_sha256": actual,
        "intake": request,
        "proposed_deliverable": "reviewed_patch_proposal_and_test_evidence",
        "review_mode": "offline_metadata_only",
        "required_review": ("verify_inbound_authority", "confirm_scope_and_input_bytes",
                            "approve_worker_and_checks", "independent_artifact_qa",
                            "separate_delivery_and_billing"),
        "worker_execution_authorized": False,
        "customer_contact_authorized": False,
        "delivery_authorized": False,
        "billing_authorized": False,
        "spending_authorized": False,
    }) + b"\n"


def _write_owner_private(output: Path, packet: bytes):
    directory = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parent = os.fstat(directory)
        if parent.st_uid != os.getuid() or stat.S_IMODE(parent.st_mode) != 0o700:
            raise ValueError("output parent must belong to the operator with mode 0700")
        temporary = ".review-" + secrets.token_hex(16)
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=directory)
        try:
            with os.fdopen(descriptor, "wb") as result:
                result.write(packet)
                result.flush()
                os.fsync(result.fileno())
            os.link(temporary, output.name, src_dir_fd=directory, dst_dir_fd=directory)
        finally:
            os.unlink(temporary, dir_fd=directory)
    finally:
        os.close(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("intake", type=Path)
    parser.add_argument("--expected-intake-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        descriptor = os.open(args.intake, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ValueError("intake must be a regular file")
            intake = source.read(_MAX_BYTES + 1)
        packet = prepare_coding_review_packet(intake, expected_sha256=args.expected_intake_sha256)
        _write_owner_private(args.output, packet)
    except (ValueError, OSError) as error:
        parser.exit(2, f"First coding review packet refused: {error}\n")
    print(hashlib.sha256(packet).hexdigest())


if __name__ == "__main__":
    main()
