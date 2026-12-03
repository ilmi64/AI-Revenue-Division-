"""Verify a sealed synthetic coding share at handoff without extraction."""

import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from revenue_coding_review_packet import _MAX_BYTES, _write_owner_private
from revenue_coding_scope_evidence import (
    _FILE_LIMIT, _prepare_scope, _read_regular, _scope_evidence, _sealed_bundle,
)
from revenue_fixture_dispatch import canonical
from review_native_coding_pilot import _MAX_BYTES as _MAX_CANDIDATE_BYTES, review_pilot_output


_MAX_ZIP_BYTES = 3 * 1024**2
_DIGEST = re.compile(r"[0-9a-f]{64}")


def verify_sealed_inputs(
    bundle: bytes, intake: bytes, scope: bytes, *, expected_bundle_sha256: str, expected_intake_sha256: str,
) -> bytes:
    """Check the exact archive, scope and member bytes before private handoff."""
    if type(bundle) is not bytes or not 0 < len(bundle) <= _MAX_ZIP_BYTES:
        raise ValueError("sealed input ZIP empty or exceeds permitted size")
    digest = hashlib.sha256(bundle).hexdigest()
    if type(expected_bundle_sha256) is not str or not _DIGEST.fullmatch(expected_bundle_sha256) or digest != expected_bundle_sha256:
        raise ValueError("sealed input ZIP differs from retained digest")
    prepared, packet, request, classification = _prepare_scope(
        intake, scope, expected_intake_sha256=expected_intake_sha256,
    )
    expected_names = ["scope-evidence.json", *(f"inputs/{item['path']}" for item in request["files"])]
    verified = []
    try:
        with ZipFile(BytesIO(bundle), "r") as archive:
            members = archive.infolist()
            if [member.filename for member in members] != expected_names:
                raise ValueError("sealed input ZIP has unexpected or missing members")
            for index, member in enumerate(members):
                limit = _MAX_BYTES if index == 0 else _FILE_LIMIT
                if (
                    member.compress_type != ZIP_STORED or member.flag_bits
                    or not 0 <= member.file_size <= limit or member.compress_size != member.file_size
                ):
                    raise ValueError("sealed input ZIP has unsupported member metadata")
            evidence = archive.read(members[0])
            for item, member in zip(request["files"], members[1:], strict=True):
                data = archive.read(member)
                actual = hashlib.sha256(data).hexdigest()
                if actual != item["sha256"]:
                    raise ValueError("sealed member differs from retained scope pin")
                verified.append(({"path": item["path"], "sha256": actual, "size_bytes": len(data)}, data))
    except (BadZipFile, RuntimeError, UnicodeError, NotImplementedError) as error:
        raise ValueError("invalid sealed input ZIP") from error
    exact_evidence = _scope_evidence(prepared, packet, request, classification, verified)
    if exact_evidence != evidence or _sealed_bundle(exact_evidence, verified) != bundle:
        raise ValueError("sealed input ZIP differs from canonical scope packaging")
    return canonical({
        "schema": "aevora.first-coding-sealed-input-custody.v1",
        "company_id": request["company_id"],
        "audience": packet["audience"],
        "classification": classification,
        "status": "HOLD",
        "request_reference": request["request_reference"],
        "bundle_sha256": digest,
        "scope_evidence_sha256": hashlib.sha256(evidence).hexdigest(),
        "intake_sha256": packet["intake_sha256"],
        "scope_sha256": request["scope_sha256"],
        "verified_member_count": len(verified),
        "vcs_revision_verified": False,
        "inputs_extracted": False,
        "checks_executed": False,
        "worker_execution_authorized": False,
        "customer_contact_authorized": False,
        "delivery_authorized": False,
        "release_authorized": False,
        "billing_authorized": False,
        "spending_authorized": False,
    }) + b"\n"


def _private_qa_handoff(custody: bytes, candidate: bytes, *, expected_output_sha256: str) -> bytes:
    qa = review_pilot_output(candidate, expected_output_sha256=expected_output_sha256)
    return canonical({
        "schema": "aevora.first-coding-private-qa-handoff.v1",
        "company_id": "ai_revenue",
        "audience": "internal_owner_review_only",
        "status": "HOLD",
        "sealed_input_custody": json.loads(custody),
        "fixed_prompt_qa": json.loads(qa),
        "input_to_output_lineage_verified": False,
        "native_execution_verified": False,
        "worker_execution_authorized": False,
        "customer_contact_authorized": False,
        "spending_authorized": False,
        "delivery_authorized": False,
        "billing_authorized": False,
        "release_authorized": False,
    }) + b"\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--expected-bundle-sha256", required=True)
    parser.add_argument("--intake", type=Path, required=True)
    parser.add_argument("--scope", type=Path, required=True)
    parser.add_argument("--expected-intake-sha256", required=True)
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--expected-output-sha256")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if (args.candidate is None) != (args.expected_output_sha256 is None):
        parser.error("provide candidate and its retained digest together")
    try:
        custody = verify_sealed_inputs(
            _read_regular(args.bundle, limit=_MAX_ZIP_BYTES, owner_private=True),
            _read_regular(args.intake), _read_regular(args.scope),
            expected_bundle_sha256=args.expected_bundle_sha256,
            expected_intake_sha256=args.expected_intake_sha256,
        )
        qa_held = False
        if args.candidate is not None:
            custody = _private_qa_handoff(
                custody, _read_regular(args.candidate, limit=_MAX_CANDIDATE_BYTES),
                expected_output_sha256=args.expected_output_sha256,
            )
            qa_held = json.loads(custody)["fixed_prompt_qa"]["status"] == "HOLD"
        _write_owner_private(args.output, custody)
    except (OSError, ValueError) as error:
        parser.exit(2, f"First coding custody refused: {error}\n")
    print(hashlib.sha256(custody).hexdigest())
    if qa_held:
        parser.exit(3)


if __name__ == "__main__":
    main()
