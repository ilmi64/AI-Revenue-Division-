"""Read back a private first-coding owner package without extraction or dispatch."""

import argparse
from dataclasses import asdict
from io import BytesIO
import json
from pathlib import Path
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from evidence_verifier import VerificationBlocked
from revenue_coding_handoff import CodingHandoffInputs, _prepare
from revenue_coding_review_export import _owner_review_archive
from revenue_coding_review_packet import _MAX_BYTES, _write_owner_private, prepare_coding_review_packet
from revenue_coding_scope_custody import _DIGEST, _MAX_CANDIDATE_BYTES, _MAX_ZIP_BYTES
from revenue_coding_scope_evidence import _read_regular
from revenue_fixture_dispatch import canonical
from synthetic_delivery_rehearsal import _sha


_LIMITS = {
    "manifest.json": _MAX_BYTES,
    "signed-review-receipt.json": _MAX_BYTES,
    "sealed-input.zip": _MAX_ZIP_BYTES,
    "intake.json": _MAX_BYTES,
    "scope.json": _MAX_BYTES,
    "candidate.txt": _MAX_CANDIDATE_BYTES,
}
_MAX_EXPORT_BYTES = sum(_LIMITS.values()) + 4096


def _pins(export, expected_export_sha256, expected_receipt_sha256):
    if type(export) is not bytes or not 0 < len(export) <= _MAX_EXPORT_BYTES:
        raise VerificationBlocked("coding_owner_export_size_invalid")
    if (
        type(expected_export_sha256) is not str or not _DIGEST.fullmatch(expected_export_sha256)
        or _sha(export) != expected_export_sha256
    ):
        raise VerificationBlocked("coding_owner_export_pin_mismatch")
    if type(expected_receipt_sha256) is not str or not _DIGEST.fullmatch(expected_receipt_sha256):
        raise VerificationBlocked("coding_owner_receipt_pin_required")


def _members(export: bytes) -> dict[str, bytes]:
    try:
        with ZipFile(BytesIO(export)) as archive:
            entries = archive.infolist()
            if [entry.filename for entry in entries] != list(_LIMITS):
                raise VerificationBlocked("coding_owner_export_member_set_invalid")
            if any(
                entry.compress_type != ZIP_STORED or entry.flag_bits
                or not 0 < entry.file_size <= _LIMITS[entry.filename]
                or entry.compress_size != entry.file_size
                for entry in entries
            ):
                raise VerificationBlocked("coding_owner_export_member_metadata_invalid")
            return {entry.filename: archive.read(entry) for entry in entries}
    except (BadZipFile, RuntimeError, UnicodeError, NotImplementedError) as exc:
        raise VerificationBlocked("coding_owner_export_zip_invalid") from exc


def build_owner_checklist(
    export: bytes, *, expected_export_sha256: str, expected_receipt_sha256: str,
) -> bytes:
    """Verify the exact retained package and provide pending owner-review gates."""
    _pins(export, expected_export_sha256, expected_receipt_sha256)
    contents = _members(export)
    del contents["manifest.json"]
    receipt_bytes = contents["signed-review-receipt.json"]
    if _sha(receipt_bytes) != expected_receipt_sha256:
        raise VerificationBlocked("coding_owner_receipt_pin_mismatch")
    try:
        receipt = json.loads(receipt_bytes)
        claim = receipt["claim"]
        inputs = CodingHandoffInputs(
            contents["sealed-input.zip"], contents["intake.json"], contents["scope.json"], contents["candidate.txt"],
            claim["bundle_sha256"], claim["intake_sha256"], claim["output_sha256"],
        )
        checked_claim, handoff = _prepare(inputs)
        if (
            claim != asdict(checked_claim)
            or receipt["schema"] != "aevora.signed-first-coding-review-handoff.v1"
            or receipt["company_id"] != "ai_revenue" or receipt["audience"] != "internal_owner_review_only"
            or receipt["status"] != "HOLD" or receipt["review_evidence_recorded"] is not True
            or canonical(receipt["private_handoff"]) + b"\n" != handoff
            or canonical(receipt) + b"\n" != receipt_bytes
            or any(receipt.get(field) is not False for field in (
                "worker_execution_authorized", "customer_contact_authorized",
                "delivery_authorized", "billing_authorized", "spending_authorized", "release_authorized",
            ))
        ):
            raise VerificationBlocked("coding_owner_receipt_or_handoff_invalid")
        if _owner_review_archive(checked_claim.request_reference, contents) != export:
            raise VerificationBlocked("coding_owner_export_not_canonical")
        intake = json.loads(prepare_coding_review_packet(
            inputs.intake, expected_sha256=checked_claim.intake_sha256,
        ))["intake"]
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        if isinstance(exc, VerificationBlocked):
            raise
        raise VerificationBlocked("coding_owner_checklist_inputs_invalid") from exc
    validated_handoff = json.loads(handoff)
    custody = validated_handoff["sealed_input_custody"]
    fixture_qa = validated_handoff["fixed_prompt_qa"]
    return canonical({
        "schema": "aevora.first-coding-private-owner-checklist.v2",
        "company_id": "ai_revenue",
        "audience": "internal_owner_review_only",
        "status": "HOLD",
        "request_reference": checked_claim.request_reference,
        "export_sha256": expected_export_sha256,
        "historical_receipt_sha256": expected_receipt_sha256,
        "reviewed_handoff_sha256": checked_claim.handoff_sha256,
        "scope_sha256": checked_claim.scope_sha256,
        "declared_source_revision": intake["source_revision"],
        "scoped_files": intake["files"],
        "proposed_check_labels": intake["checks"],
        "technical_evidence": {
            "input_classification": custody["classification"],
            "sealed_input_sha256": custody["bundle_sha256"],
            "sealed_member_count": custody["verified_member_count"],
            "candidate_sha256": fixture_qa["output_sha256"],
            "fixture_prompt_sha256": fixture_qa["prompt_sha256"],
            "fixture_static_checks": fixture_qa["checks"],
            "candidate_executed": fixture_qa["candidate_executed"],
            "commercial_checks_executed": custody["checks_executed"],
            "vcs_revision_verified": custody["vcs_revision_verified"],
        },
        "proposed_quote_cad_cents": intake["quote_cad_cents"],
        "upfront_cost_cad_cents": intake["upfront_cost_cad_cents"],
        "pending_owner_decisions": {
            "verify_inbound_identity_and_signed_scope": "PENDING",
            "verify_vcs_revision_and_input_custody": "PENDING",
            "bind_approved_commercial_scope_to_worker_grant": "PENDING",
            "approve_worker_and_exact_checks": "NOT_GRANTED",
            "confirm_scope_price_and_acceptance_criteria": "NOT_GRANTED",
            "review_independent_artifact_qa": "PENDING",
            "approve_delivery_recipient_and_channel": "NOT_GRANTED",
            "confirm_customer_acceptance_and_approve_billing": "NOT_GRANTED",
        },
        "live_signer_revocation_verified": False,
        "input_to_output_lineage_verified": False,
        "worker_execution_authorized": False,
        "customer_contact_authorized": False,
        "delivery_authorized": False,
        "billing_authorized": False,
        "spending_authorized": False,
        "release_authorized": False,
    }) + b"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("owner_export", type=Path)
    parser.add_argument("--export-sha256", required=True)
    parser.add_argument("--receipt-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        checklist = build_owner_checklist(
            _read_regular(args.owner_export, limit=_MAX_EXPORT_BYTES, owner_private=True),
            expected_export_sha256=args.export_sha256, expected_receipt_sha256=args.receipt_sha256,
        )
        _write_owner_private(args.output, checklist)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"First coding owner checklist refused: {exc}\n")
    print(_sha(checklist))


if __name__ == "__main__":
    main()
