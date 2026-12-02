"""Private company-scoped custody of a signed synthetic coding review handoff."""

from contextlib import closing
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from typing import Callable

from evidence_verifier import VerificationBlocked
from revenue_coding_scope_custody import _private_qa_handoff, verify_sealed_inputs
from revenue_fixture_dispatch import canonical
from revenue_fixture_reservation_recovery import RecoveryAuthority, _fresh_window, _read_authority
from signed_audit_continuity import ContinuityKey, _verify_signature
from synthetic_delivery_rehearsal import _sha


_COMPANY = "ai_revenue"
_AUDIENCE = "internal_owner_review_only"
_INTAKE_ROLE = "ar_product_delivery"
_QA_ROLE = "ar_engineering_reviewer"
_LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


@dataclass(frozen=True)
class CodingHandoffInputs:
    bundle: bytes
    intake: bytes
    scope: bytes
    candidate: bytes
    expected_bundle_sha256: str
    expected_intake_sha256: str
    expected_output_sha256: str


@dataclass(frozen=True)
class CodingHandoffClaim:
    company_id: str
    audience: str
    request_reference: str
    intake_sha256: str
    scope_sha256: str
    bundle_sha256: str
    output_sha256: str
    handoff_sha256: str


@dataclass(frozen=True)
class ReviewSignature:
    key_id: str
    signature: bytes


@dataclass(frozen=True)
class CodingHandoffAuthorization:
    claim: CodingHandoffClaim
    trust_epoch: int
    observed_at: int
    expires_at: int
    nonce: str
    intake_review: ReviewSignature
    independent_qa: ReviewSignature


def _prepare(inputs: CodingHandoffInputs) -> tuple[CodingHandoffClaim, bytes]:
    if not isinstance(inputs, CodingHandoffInputs):
        raise VerificationBlocked("coding_handoff_inputs_invalid")
    custody = verify_sealed_inputs(
        inputs.bundle, inputs.intake, inputs.scope,
        expected_bundle_sha256=inputs.expected_bundle_sha256,
        expected_intake_sha256=inputs.expected_intake_sha256,
    )
    handoff = _private_qa_handoff(custody, inputs.candidate, expected_output_sha256=inputs.expected_output_sha256)
    verified = json.loads(handoff)
    qa, scope = verified["fixed_prompt_qa"], verified["sealed_input_custody"]
    if (
        verified["company_id"] != _COMPANY or verified["audience"] != _AUDIENCE
        or qa["status"] != "READY_FOR_INDEPENDENT_REVIEW"
        or qa["candidate_executed"] is not False or verified["release_authorized"] is not False
        or verified["input_to_output_lineage_verified"] is not False
    ):
        raise VerificationBlocked("coding_handoff_qa_or_scope_held")
    return CodingHandoffClaim(
        _COMPANY, _AUDIENCE, scope["request_reference"], scope["intake_sha256"],
        scope["scope_sha256"], scope["bundle_sha256"], qa["output_sha256"], _sha(handoff),
    ), handoff


def handoff_claim(inputs: CodingHandoffInputs) -> CodingHandoffClaim:
    """Prepare the exact private claim for two independent company roles."""
    return _prepare(inputs)[0]


def handoff_payload(authorization: CodingHandoffAuthorization, role: str, key_id: str) -> bytes:
    return canonical({
        "purpose": "aevora-private-first-coding-handoff-v1",
        "claim": asdict(authorization.claim),
        "trust_epoch": authorization.trust_epoch,
        "observed_at": authorization.observed_at,
        "expires_at": authorization.expires_at,
        "nonce": authorization.nonce,
        "role": role,
        "key_id": key_id,
        "release_authorized": False,
    })


class CodingHandoffStore:
    """One-shot local custody, with trusted authority provided outside the request."""

    def __init__(self, *, database: Path, authority: RecoveryAuthority | None, clock: Callable[[], int] | None = None):
        self._database = database
        self._authority = authority
        self._clock = clock

    def _open(self, *, read_only=False):
        parent, database = self._database.parent.lstat(), self._database.lstat()
        if (
            not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) != 0o700
            or not stat.S_ISREG(database.st_mode) or stat.S_IMODE(database.st_mode) != 0o600
            or database.st_nlink != 1 or parent.st_uid != os.getuid() or database.st_uid != os.getuid()
        ):
            raise VerificationBlocked("coding_handoff_store_not_private")
        mode = "ro" if read_only else "rw"
        return sqlite3.connect(self._database.resolve().as_uri() + f"?mode={mode}", uri=True, timeout=1)

    def record(self, inputs: CodingHandoffInputs, authorization: CodingHandoffAuthorization) -> bytes:
        if self._authority is None or self._clock is None:
            raise VerificationBlocked("coding_handoff_authority_unavailable")
        claim, handoff = _prepare(inputs)
        if (
            not isinstance(authorization, CodingHandoffAuthorization) or authorization.claim != claim
            or not isinstance(authorization.nonce, str) or not _LABEL.fullmatch(authorization.nonce)
        ):
            raise VerificationBlocked("coding_handoff_claim_mismatch")
        try:
            with closing(self._open()) as db, db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE")
                stored_clock = db.execute("SELECT company_id, last_seen FROM coding_handoff_clock").fetchall()
                now = self._clock()
                if (
                    len(stored_clock) != 1 or stored_clock[0][0] != _COMPANY
                    or type(now) is not int or not stored_clock[0][1] <= now < 2**63
                ):
                    raise VerificationBlocked("coding_handoff_company_or_clock_invalid")
                current = _read_authority(self._authority)
                if (
                    current.company_id != _COMPANY or type(current.trust_epoch) is not int or current.trust_epoch <= 0
                    or type(authorization.trust_epoch) is not int or authorization.trust_epoch != current.trust_epoch
                    or not _fresh_window(current.observed_at, current.expires_at, now)
                    or not _fresh_window(authorization.observed_at, authorization.expires_at, now)
                ):
                    raise VerificationBlocked("coding_handoff_trust_stale_or_out_of_scope")
                signers = []
                proof = []
                for role, attestation in (
                    (_INTAKE_ROLE, authorization.intake_review), (_QA_ROLE, authorization.independent_qa),
                ):
                    if not isinstance(attestation, ReviewSignature) or not isinstance(attestation.key_id, str):
                        raise VerificationBlocked("coding_handoff_signature_invalid")
                    key = current.keys.get(attestation.key_id)
                    if (
                        not isinstance(key, ContinuityKey) or key.company_id != _COMPANY or key.purpose != role
                        or not isinstance(key.principal_id, str) or not key.principal_id.strip()
                        or key.revoked is not False or type(key.expires_at) is not int
                        or authorization.expires_at > min(current.expires_at, key.expires_at)
                    ):
                        raise VerificationBlocked("coding_handoff_signer_untrusted")
                    payload = handoff_payload(authorization, role, attestation.key_id)
                    _verify_signature(key.public_key, attestation.signature, payload)
                    signers.append(key)
                    proof.append({
                        "principal_id": key.principal_id,
                        "payload": json.loads(payload),
                        "signature": attestation.signature.hex(),
                    })
                if (
                    len({key.principal_id.strip().casefold() for key in signers}) != 2
                    or len({key.public_key for key in signers}) != 2
                ):
                    raise VerificationBlocked("coding_handoff_review_roles_not_independent")
                if _read_authority(self._authority) != current:
                    raise VerificationBlocked("coding_handoff_authority_changed")
                recorded_at = self._clock()
                if type(recorded_at) is not int or not now <= recorded_at < min(authorization.expires_at, 2**63):
                    raise VerificationBlocked("coding_handoff_expired_before_record")
                result = canonical({
                    "schema": "aevora.signed-first-coding-review-handoff.v1",
                    "company_id": _COMPANY,
                    "audience": _AUDIENCE,
                    "status": "HOLD",
                    "review_evidence_recorded": True,
                    "claim": asdict(claim),
                    "private_handoff": json.loads(handoff),
                    "signed_reviews": proof,
                    "recorded_at": recorded_at,
                    "worker_execution_authorized": False,
                    "customer_contact_authorized": False,
                    "delivery_authorized": False,
                    "release_authorized": False,
                    "billing_authorized": False,
                    "spending_authorized": False,
                }) + b"\n"
                db.execute("UPDATE coding_handoff_clock SET last_seen=?", (recorded_at,))
                inserted = db.execute(
                    "INSERT INTO coding_handoff_receipt VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
                    (claim.request_reference, authorization.nonce, result, _sha(result)),
                )
                if inserted.rowcount != 1:
                    raise VerificationBlocked("coding_handoff_already_recorded")
                readback = db.execute(
                    "SELECT nonce, evidence, evidence_sha256 FROM coding_handoff_receipt WHERE request_reference=?",
                    (claim.request_reference,),
                ).fetchone()
                if readback != (authorization.nonce, result, _sha(result)):
                    raise VerificationBlocked("coding_handoff_record_changed")
                return result
        except (OSError, sqlite3.Error, RuntimeError) as exc:
            raise VerificationBlocked("coding_handoff_store_unavailable") from exc

    def private_record(self, request_reference: str) -> bytes:
        """Return intact historical evidence for the company-local operator."""
        try:
            with closing(self._open(read_only=True)) as db:
                company = db.execute("SELECT company_id FROM coding_handoff_clock").fetchall()
                record = db.execute(
                    "SELECT evidence, evidence_sha256 FROM coding_handoff_receipt WHERE request_reference=?",
                    (request_reference,),
                ).fetchone()
                if company != [(_COMPANY,)] or record is None or not isinstance(record[0], bytes) or _sha(record[0]) != record[1]:
                    raise VerificationBlocked("coding_handoff_record_unavailable")
                payload = json.loads(record[0])
                if (
                    payload["company_id"] != _COMPANY or payload["audience"] != _AUDIENCE
                    or payload["claim"]["request_reference"] != request_reference
                    or payload["status"] != "HOLD" or payload["release_authorized"] is not False
                    or _sha(canonical(payload["private_handoff"]) + b"\n") != payload["claim"]["handoff_sha256"]
                    or canonical(payload) + b"\n" != record[0]
                ):
                    raise VerificationBlocked("coding_handoff_record_invalid")
                return record[0]
        except (OSError, sqlite3.Error, TypeError, KeyError, json.JSONDecodeError) as exc:
            raise VerificationBlocked("coding_handoff_record_unavailable") from exc
