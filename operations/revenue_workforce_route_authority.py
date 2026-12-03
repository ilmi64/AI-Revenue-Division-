"""Authenticate delegated, company-local route selection evidence."""

from collections.abc import Mapping
from hashlib import sha256
import json
import re

from evidence_verifier import VerificationBlocked
from revenue_coding_review_packet import _unique_keys
from revenue_fixture_dispatch import canonical
from revenue_fixture_reservation_recovery import CurrentRecoveryTrust, _fresh_window
from signed_audit_continuity import ContinuityKey, _verify_signature


_PARENT_PURPOSE = "workforce_parent_route"
_HEALTH_PURPOSE = "workforce_route_health"
_COMPANIES = {"ai_revenue", "trading_technology"}
_MAX_FILE = 32 * 1024
_PIN = re.compile(r"[0-9a-f]{64}")
_ID = re.compile(r"[a-zA-Z0-9_.:-]{1,128}")


def _shape(value, fields):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise VerificationBlocked("invalid_workforce_authority_fields")
    return value


def _token(value, pattern=_ID):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _exact(raw, expected_sha256):
    if type(raw) is not bytes or not 0 < len(raw) <= _MAX_FILE or sha256(raw).hexdigest() != expected_sha256:
        raise VerificationBlocked("workforce_authority_input_pin_mismatch")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys)


def _hex(value, count):
    if not isinstance(value, str) or re.fullmatch(rf"[0-9a-f]{{{count * 2}}}", value) is None:
        raise VerificationBlocked("workforce_authority_hex_invalid")
    return bytes.fromhex(value)


def read_route_authority(raw: bytes, *, expected_sha256: str) -> CurrentRecoveryTrust:
    """Read externally retained current trust from an explicitly pinned private file."""
    record = _shape(_exact(raw, expected_sha256), ("schema", "company_id", "trust_epoch", "observed_at", "expires_at", "keys"))
    if record["schema"] != "aevora.current-workforce-route-authority.v1" or not isinstance(record["keys"], dict):
        raise VerificationBlocked("workforce_authority_schema_invalid")
    keys = {}
    for key_id, item in record["keys"].items():
        data = _shape(item, ("principal_id", "purpose", "public_key", "expires_at", "revoked"))
        if not _token(key_id):
            raise VerificationBlocked("workforce_authority_key_id_invalid")
        keys[key_id] = ContinuityKey(record["company_id"], data["principal_id"], data["purpose"],
                                     _hex(data["public_key"], 32), data["expires_at"], data["revoked"])
    return CurrentRecoveryTrust(record["company_id"], record["trust_epoch"],
                                record["observed_at"], record["expires_at"], keys)


def parent_route_payload(parent, scope, grant, *, epoch, key_id):
    return canonical({
        "purpose": _PARENT_PURPOSE, "key_id": key_id, "trust_epoch": epoch,
        "parent": parent, "child_scope": scope, "grant": grant,
    })


def route_health_payload(route_input, parent_payload, *, epoch, key_id):
    return canonical({
        "purpose": _HEALTH_PURPOSE, "key_id": key_id, "trust_epoch": epoch,
        "parent_delegation_sha256": sha256(parent_payload).hexdigest(),
        "route_input_sha256": sha256(canonical(route_input)).hexdigest(),
    })


def _attestation_key(trust, signature, purpose, now_epoch):
    proof = _shape(signature, ("key_id", "signature"))
    key_id = proof["key_id"]
    key = trust.keys.get(key_id) if _token(key_id) else None
    if (
        not isinstance(key, ContinuityKey) or key.company_id != trust.company_id
        or key.purpose != purpose or key.revoked is not False or not _token(key.principal_id)
        or type(key.expires_at) is not int or not now_epoch < key.expires_at
    ):
        raise VerificationBlocked("workforce_route_signer_denied")
    return key_id, key, _hex(proof["signature"], 64)


def _labels(values):
    return isinstance(values, list) and all(_token(value) for value in values) and len(set(values)) == len(values)


def verify_workforce_route_envelope(
    raw: bytes, *, expected_sha256: str, trust: CurrentRecoveryTrust, now_epoch: int,
):
    """Validate parent and observer evidence, returning the existing route-plan input."""
    packet = _shape(_exact(raw, expected_sha256), (
        "schema", "trust_epoch", "parent", "parent_signature", "health_signature", "route_input",
    ))
    schema = packet["schema"]
    if schema not in ("aevora.authenticated-workforce-route.v1", "aevora.authenticated-workforce-route.v2"):
        raise VerificationBlocked("workforce_route_envelope_schema_invalid")
    input_bound = schema == "aevora.authenticated-workforce-route.v2"
    parent_fields = (
        "company_id", "recipient_scope", "parent_task_id", "classification", "allowed_tools",
        "allowed_child_roles", "starts_at", "expires_at", "cost_cad_cents", "policy_revision",
    )
    parent = _shape(packet["parent"], (*parent_fields, "sealed_input") if input_bound else parent_fields)
    if input_bound:
        sealed = _shape(parent["sealed_input"], ("request_reference", "bundle_sha256", "intake_sha256", "scope_sha256"))
        if (
            parent["classification"] != "SYNTHETIC_FIXTURE_ONLY" or not _token(sealed["request_reference"])
            or not all(_token(sealed[field], _PIN) for field in ("bundle_sha256", "intake_sha256", "scope_sha256"))
        ):
            raise VerificationBlocked("workforce_route_sealed_scope_invalid")
    route = _shape(packet["route_input"], ("schema", "scope", "grant", "health"))
    scope = _shape(route["scope"], (
        "company_id", "recipient_scope", "task_id", "role_id", "classification", "allowed_tools",
    ))
    grant = _shape(route["grant"], ("scope_sha256", "priority", "starts_at", "expires_at"))
    if (
        not isinstance(trust, CurrentRecoveryTrust) or not isinstance(trust.keys, Mapping)
        or not isinstance(trust.company_id, str) or trust.company_id not in _COMPANIES
        or type(now_epoch) is not int or type(trust.trust_epoch) is not int or trust.trust_epoch <= 0
        or type(packet["trust_epoch"]) is not int or packet["trust_epoch"] != trust.trust_epoch
        or not _fresh_window(trust.observed_at, trust.expires_at, now_epoch)
    ):
        raise VerificationBlocked("workforce_route_current_authority_unavailable")
    if (
        any(scope[name] != parent[name] for name in ("company_id", "recipient_scope", "classification"))
        or parent["company_id"] != trust.company_id or parent["recipient_scope"] != trust.company_id
        or not all(_token(value) for value in (scope["task_id"], scope["role_id"], parent["parent_task_id"], parent["classification"]))
        or scope["task_id"] == parent["parent_task_id"] or not _token(parent["policy_revision"], _PIN)
        or not _labels(scope["allowed_tools"]) or not _labels(parent["allowed_tools"])
        or not _labels(parent["allowed_child_roles"]) or scope["role_id"] not in parent["allowed_child_roles"]
        or not set(scope["allowed_tools"]).issubset(parent["allowed_tools"])
        or type(parent["cost_cad_cents"]) is not int or parent["cost_cad_cents"] != 0
        or any(type(value) is not int for value in (
            parent["starts_at"], parent["expires_at"], grant["starts_at"], grant["expires_at"],
        ))
        or not 0 <= parent["starts_at"] <= grant["starts_at"] <= now_epoch < grant["expires_at"] <= parent["expires_at"]
    ):
        raise VerificationBlocked("workforce_route_parent_scope_denied")

    issuer_id, issuer, delegated_signature = _attestation_key(trust, packet["parent_signature"], _PARENT_PURPOSE, now_epoch)
    reporter_id, reporter, observed_signature = _attestation_key(trust, packet["health_signature"], _HEALTH_PURPOSE, now_epoch)
    if (
        issuer.principal_id.casefold() == reporter.principal_id.casefold()
        or issuer.public_key == reporter.public_key
        or grant["expires_at"] > min(trust.expires_at, issuer.expires_at, reporter.expires_at)
    ):
        raise VerificationBlocked("workforce_route_independence_or_expiry_denied")
    binding = parent_route_payload(parent, scope, grant, epoch=trust.trust_epoch, key_id=issuer_id)
    _verify_signature(issuer.public_key, delegated_signature, binding)
    _verify_signature(reporter.public_key, observed_signature,
                      route_health_payload(route, binding, epoch=trust.trust_epoch, key_id=reporter_id))
    return canonical(route), parent, packet["trust_epoch"]
