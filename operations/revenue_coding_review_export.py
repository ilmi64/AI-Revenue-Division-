"""Export a recorded first-coding review for the Revenue owner, in private only."""

import argparse
from dataclasses import asdict
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from evidence_verifier import VerificationBlocked
from revenue_coding_handoff import CodingHandoffInputs, CodingHandoffStore, _prepare
from revenue_coding_review_packet import _write_owner_private
from revenue_coding_scope_custody import _DIGEST, _MAX_ZIP_BYTES, _MAX_CANDIDATE_BYTES
from revenue_coding_scope_evidence import _read_regular
from revenue_fixture_dispatch import canonical
from synthetic_delivery_rehearsal import _sha


def build_owner_review_export(
    store: CodingHandoffStore, inputs: CodingHandoffInputs, *, request_reference: str,
    expected_receipt_sha256: str,
) -> bytes:
    """Rejoin exactly the evidence already recorded and the retained private inputs."""
    if type(expected_receipt_sha256) is not str or not _DIGEST.fullmatch(expected_receipt_sha256):
        raise VerificationBlocked("coding_review_receipt_pin_required")
    receipt = store.private_record(request_reference)
    if _sha(receipt) != expected_receipt_sha256:
        raise VerificationBlocked("coding_review_receipt_pin_mismatch")
    handoff = json.loads(receipt)["claim"]
    claim, _ = _prepare(inputs)
    if handoff != asdict(claim):
        raise VerificationBlocked("coding_review_retained_inputs_mismatch")

    members = {
        "signed-review-receipt.json": receipt,
        "sealed-input.zip": inputs.bundle,
        "intake.json": inputs.intake,
        "scope.json": inputs.scope,
        "candidate.txt": inputs.candidate,
    }
    return _owner_review_archive(request_reference, members)


def _owner_review_archive(request_reference: str, members: dict[str, bytes]) -> bytes:
    manifest = canonical({
        "schema": "aevora.first-coding-owner-review-export.v1",
        "company_id": "ai_revenue",
        "audience": "internal_owner_review_only",
        "request_reference": request_reference,
        "status": "HOLD",
        "members_sha256": {path: _sha(data) for path, data in members.items()},
        "worker_execution_authorized": False,
        "customer_contact_authorized": False,
        "delivery_authorized": False,
        "billing_authorized": False,
        "spending_authorized": False,
        "release_authorized": False,
    }) + b"\n"
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_STORED) as archive:
        for path, data in {"manifest.json": manifest, **members}.items():
            info = ZipInfo(path)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            archive.writestr(info, data)
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for path in ("database", "bundle", "intake", "scope", "candidate", "output"):
        parser.add_argument("--" + path, type=Path, required=True)
    for field in ("request-reference", "receipt-sha256", "bundle-sha256", "intake-sha256", "candidate-sha256"):
        parser.add_argument("--" + field, required=True)
    args = parser.parse_args()
    try:
        inputs = CodingHandoffInputs(
            _read_regular(args.bundle, limit=_MAX_ZIP_BYTES, owner_private=True),
            _read_regular(args.intake, owner_private=True),
            _read_regular(args.scope, owner_private=True),
            _read_regular(args.candidate, limit=_MAX_CANDIDATE_BYTES, owner_private=True),
            args.bundle_sha256, args.intake_sha256, args.candidate_sha256,
        )
        store = CodingHandoffStore(database=args.database, authority=None)
        packet = build_owner_review_export(
            store, inputs, request_reference=args.request_reference, expected_receipt_sha256=args.receipt_sha256,
        )
        _write_owner_private(args.output, packet)
    except (OSError, ValueError, VerificationBlocked) as error:
        parser.exit(2, f"Coding owner review export refused: {error}\n")
    print(_sha(packet))


if __name__ == "__main__":
    main()
