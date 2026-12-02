"""Turn an exact private workforce grant and health snapshot into a local route plan."""

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import time

from evidence_verifier import VerificationBlocked
from revenue_coding_review_packet import _unique_keys, _write_owner_private
from revenue_coding_scope_evidence import _read_regular
from revenue_fixture_dispatch import canonical
from revenue_workforce_route_authority import read_route_authority, verify_workforce_route_envelope
from revenue_workforce_routing import RouteGrant, RouteHealth, RoutePin, RouteScope, select_offline_route


_MAX_INPUT = 32 * 1024


def _shape(value, fields):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ValueError("workforce route input has unexpected fields")
    return value


def _pin(value):
    return RoutePin(**_shape(value, ("adapter_id", "build_sha256")))


def build_route_plan(raw: bytes, *, expected_sha256: str, now_epoch: int) -> bytes:
    """Reuse existing selection rules without starting or contacting an adapter."""
    if type(raw) is not bytes or not 0 < len(raw) <= _MAX_INPUT:
        raise ValueError("workforce route input is empty or exceeds the size limit")
    actual = sha256(raw).hexdigest()
    if type(expected_sha256) is not str or expected_sha256 != actual:
        raise ValueError("workforce route input differs from the retained digest")
    document = _shape(
        json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys),
        ("schema", "scope", "grant", "health"),
    )
    if document["schema"] != "aevora.offline-workforce-route-input.v1":
        raise ValueError("unsupported workforce route input schema")

    fields = _shape(document["scope"], (
        "company_id", "recipient_scope", "task_id", "role_id", "classification", "allowed_tools",
    ))
    if not isinstance(fields["allowed_tools"], list):
        raise ValueError("workforce scope tool list is invalid")
    scope = RouteScope(**{**fields, "allowed_tools": tuple(fields["allowed_tools"])})
    scope_pin = sha256(canonical(fields)).hexdigest()
    grant_fields = _shape(document["grant"], ("scope_sha256", "priority", "starts_at", "expires_at"))
    if (
        grant_fields["scope_sha256"] != scope_pin or not isinstance(grant_fields["priority"], list)
        or not isinstance(document["health"], list)
    ):
        raise ValueError("workforce grant or health inventory does not match the exact scope")
    grant = RouteGrant(scope, tuple(_pin(pin) for pin in grant_fields["priority"]),
                       grant_fields["starts_at"], grant_fields["expires_at"])
    health = []
    for item in document["health"]:
        entry = _shape(item, ("pin", "scope_sha256", "observed_at", "status",
                              "network_allowed", "cost_cad_cents"))
        if entry["scope_sha256"] != scope_pin:
            raise ValueError("workforce route health is outside the exact scope")
        health.append(RouteHealth(_pin(entry["pin"]), scope, entry["observed_at"], entry["status"],
                                  entry["network_allowed"], entry["cost_cad_cents"]))
    decision = select_offline_route(scope, grant, tuple(health), now_epoch=now_epoch)
    return canonical({
        "schema": "aevora.offline-workforce-route-plan.v1",
        "status": "HOLD",
        "route_input_sha256": actual,
        "scope_sha256": scope_pin,
        "scope": fields,
        "evaluated_at": now_epoch,
        "expires_at": grant.expires_at,
        "selected": asdict(decision.selected),
        "unavailable_before_dispatch": decision.unavailable,
        "execution_authorized": False,
        "release_authorized": False,
    }) + b"\n"


def build_authenticated_route_plan(raw, *, expected_sha256, trust, now_epoch):
    route, parent, epoch = verify_workforce_route_envelope(
        raw, expected_sha256=expected_sha256, trust=trust, now_epoch=now_epoch,
    )
    plan = json.loads(build_route_plan(route, expected_sha256=sha256(route).hexdigest(), now_epoch=now_epoch))
    plan.update({
        "schema": "aevora.authenticated-workforce-route-plan.v1",
        "authority_envelope_sha256": expected_sha256,
        "parent_task_id": parent["parent_task_id"],
        "policy_revision": parent["policy_revision"],
        "trust_epoch": epoch,
        "council_review": {
            "company_id": parent["company_id"], "authenticated_route_evidence": True,
            "pre_dispatch_fallback_used": bool(plan["unavailable_before_dispatch"]),
            "operational_claim": False, "release_authorized": False,
        },
    })
    return canonical(plan) + b"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private_input", type=Path)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--authority", type=Path, help="independently retained private current authority")
    parser.add_argument("--authority-sha256", help="the separately retained digest of current authority")
    args = parser.parse_args()
    if (args.authority is None) != (args.authority_sha256 is None):
        parser.error("supply the current authority and its retained digest together")
    try:
        raw = _read_regular(args.private_input, limit=_MAX_INPUT, owner_private=True)
        options = {"expected_sha256": args.expected_sha256, "now_epoch": int(time.time())}
        if args.authority is None:
            plan = build_route_plan(raw, **options)
        else:
            trust = read_route_authority(
                _read_regular(args.authority, limit=_MAX_INPUT, owner_private=True),
                expected_sha256=args.authority_sha256,
            )
            plan = build_authenticated_route_plan(raw, trust=trust, **options)
        _write_owner_private(args.output, plan)
    except (OSError, ValueError, RecursionError, VerificationBlocked) as error:
        parser.exit(2, f"Offline workforce route plan refused: {error}\n")
    print(sha256(plan).hexdigest())


if __name__ == "__main__":
    main()
