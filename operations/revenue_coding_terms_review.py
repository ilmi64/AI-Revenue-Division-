"""Bind proposed fixed-scope coding terms to the exact private intake."""

import argparse
import json
from pathlib import Path

from revenue_coding_review_packet import (
    _MAX_BYTES, _unique_keys, _write_owner_private, prepare_coding_review_packet,
)
from revenue_coding_scope_evidence import _prepare_scope, _read_regular
from revenue_fixture_dispatch import canonical
from synthetic_delivery_rehearsal import _sha


_FIELDS = {"schema", "company_id", "request_reference", "deliverable",
           "acceptance_criteria", "exclusions"}


def _plain_text(value):
    return (
        type(value) is str and 0 < len(value) <= 500 and value == value.strip()
        and all(character.isprintable() for character in value)
    )


def build_coding_terms_review(
    intake: bytes, terms: bytes, *, expected_intake_sha256: str, expected_terms_sha256: str,
    scope: bytes | None = None,
) -> bytes:
    """Build the private operator checklist for proposed terms, with approvals pending."""
    intake_packet = json.loads(prepare_coding_review_packet(
        intake, expected_sha256=expected_intake_sha256,
    ))
    request = intake_packet["intake"]
    if (
        type(terms) is not bytes or not 0 < len(terms) <= _MAX_BYTES
        or _sha(terms) != expected_terms_sha256
    ):
        raise ValueError("coding terms differ from the retained digest")
    try:
        document = json.loads(terms.decode("utf-8"), object_pairs_hook=_unique_keys)
    except (UnicodeError, RecursionError) as error:
        raise ValueError("coding terms encoding invalid") from error
    if type(document) is not dict:
        raise ValueError("coding terms must be an object")
    schema = document.get("schema")
    scope_evidence = {}
    if schema == "aevora.first-coding-proposed-terms.v1" and set(document) == _FIELDS:
        if scope is not None or expected_terms_sha256 != request["scope_sha256"]:
            raise ValueError("coding terms differ from the retained and intake scope digests")
    elif schema == "aevora.first-coding-proposed-terms.v2" and set(document) == _FIELDS | {"scope_sha256"}:
        if document["scope_sha256"] != request["scope_sha256"]:
            raise ValueError("coding terms refer to a different intake scope")
        _prepare_scope(intake, scope, expected_intake_sha256=expected_intake_sha256)
        scope_evidence["synthetic_scope_sha256"] = request["scope_sha256"]
    else:
        raise ValueError("unsupported coding terms schema or fields")
    if (
        document["company_id"] != request["company_id"]
        or document["request_reference"] != request["request_reference"]
        or document["deliverable"] != "human_reviewed_patch_proposal_with_test_evidence"
    ):
        raise ValueError("coding terms identity or deliverable invalid")
    criteria = document["acceptance_criteria"]
    if (
        type(criteria) is not dict or set(criteria) != set(request["checks"])
        or not all(_plain_text(criterion) for criterion in criteria.values())
    ):
        raise ValueError("each scoped check needs one bounded acceptance criterion")
    exclusions = document["exclusions"]
    if (
        type(exclusions) is not list or not 1 <= len(exclusions) <= 8
        or not all(_plain_text(exclusion) for exclusion in exclusions)
        or len(set(exclusions)) != len(exclusions)
    ):
        raise ValueError("coding terms need explicit, distinct scope exclusions")
    return canonical({
        "schema": "aevora.first-coding-private-terms-review.v1",
        "audience": "internal_owner_review_only",
        "company_id": request["company_id"],
        "request_reference": request["request_reference"],
        "status": "HOLD",
        "intake_sha256": expected_intake_sha256,
        "terms_sha256": expected_terms_sha256,
        **scope_evidence,
        "declared_source_revision": request["source_revision"],
        "proposed_quote_cad_cents": request["quote_cad_cents"],
        "upfront_cost_cad_cents": request["upfront_cost_cad_cents"],
        "scoped_files": request["files"],
        "proposed_deliverable": document["deliverable"],
        "proposed_acceptance_criteria": criteria,
        "proposed_exclusions": exclusions,
        "customer_identity_verified": False,
        "scope_signature_verified": False,
        "source_revision_verified": False,
        "customer_contact_authorized": False,
        "worker_execution_authorized": False,
        "delivery_authorized": False,
        "release_authorized": False,
        "billing_authorized": False,
        "spending_authorized": False,
    }) + b"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake", type=Path, required=True)
    parser.add_argument("--terms", type=Path, required=True)
    parser.add_argument("--scope", type=Path, help="exact separate synthetic scope declaration for v2 terms")
    parser.add_argument("--intake-sha256", required=True)
    parser.add_argument("--terms-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        review = build_coding_terms_review(
            _read_regular(args.intake, limit=_MAX_BYTES, owner_private=True),
            _read_regular(args.terms, limit=_MAX_BYTES, owner_private=True),
            expected_intake_sha256=args.intake_sha256,
            expected_terms_sha256=args.terms_sha256,
            scope=_read_regular(args.scope, limit=_MAX_BYTES, owner_private=True) if args.scope else None,
        )
        _write_owner_private(args.output, review)
    except (OSError, ValueError):
        parser.exit(2, "Private coding terms review refused. Check custody, pins and terms format.\n")
    print(_sha(review))


if __name__ == "__main__":
    main()
