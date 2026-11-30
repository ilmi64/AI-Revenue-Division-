"""Select an offline route within an already reviewed company task grant.

This is a routing decision. A company gateway must still authenticate the grant,
bind the actual adapter to its reviewed build, and enforce the runtime sandbox.
"""

from dataclasses import dataclass
import re

from evidence_verifier import VerificationBlocked


_COMPANIES = {"ai_revenue", "trading_technology"}
_DIGEST = re.compile(r"[a-f0-9]{64}")
_ROUTE = re.compile(r"[a-z][a-z0-9_-]{0,63}")
_MAX_ROUTES = 4
_MAX_HEALTH_AGE_SECONDS = 60


@dataclass(frozen=True)
class RouteScope:
    company_id: str
    recipient_scope: str
    task_id: str
    role_id: str
    classification: str
    allowed_tools: tuple[str, ...]


@dataclass(frozen=True)
class RoutePin:
    adapter_id: str
    build_sha256: str


@dataclass(frozen=True)
class RouteGrant:
    scope: RouteScope
    priority: tuple[RoutePin, ...]
    starts_at: int
    expires_at: int


@dataclass(frozen=True)
class RouteHealth:
    pin: RoutePin
    scope: RouteScope
    observed_at: int
    status: str
    network_allowed: bool
    cost_cad_cents: int


@dataclass(frozen=True)
class RouteDecision:
    selected: RoutePin
    unavailable: tuple[str, ...]
    execution_authorized: bool = False


def _known_pin(pin):
    return (
        type(pin) is RoutePin
        and isinstance(pin.adapter_id, str) and _ROUTE.fullmatch(pin.adapter_id) is not None
        and isinstance(pin.build_sha256, str) and _DIGEST.fullmatch(pin.build_sha256) is not None
    )


def select_offline_route(scope: RouteScope, grant: RouteGrant, health: tuple[RouteHealth, ...],
                         *, now_epoch: int) -> RouteDecision:
    """Skip only current, explicitly unavailable routes before any dispatch."""
    if (
        type(scope) is not RouteScope or type(scope.company_id) is not str
        or scope.company_id not in _COMPANIES or type(scope.recipient_scope) is not str
        or scope.recipient_scope != scope.company_id
        or any(type(value) is not str or not value for value in (
            scope.task_id, scope.role_id, scope.classification,
        ))
        or type(scope.allowed_tools) is not tuple
        or any(type(tool) is not str or not tool for tool in scope.allowed_tools)
        or len(set(scope.allowed_tools)) != len(scope.allowed_tools)
        or type(grant) is not RouteGrant or type(grant.scope) is not RouteScope or grant.scope != scope
        or any(type(value) is not int for value in (grant.starts_at, grant.expires_at, now_epoch))
        or not grant.starts_at <= now_epoch < grant.expires_at
    ):
        raise VerificationBlocked("route_grant_absent_stale_or_out_of_scope")

    if (
        type(grant.priority) is not tuple or not 0 < len(grant.priority) <= _MAX_ROUTES
        or not all(_known_pin(pin) for pin in grant.priority)
        or len({pin.adapter_id for pin in grant.priority}) != len(grant.priority)
        or type(health) is not tuple or len(health) > len(grant.priority)
    ):
        raise VerificationBlocked("route_pins_invalid")

    by_pin = {}
    for observation in health:
        if (
            type(observation) is not RouteHealth or not _known_pin(observation.pin)
            or observation.pin not in grant.priority or observation.pin in by_pin
            or type(observation.scope) is not RouteScope or observation.scope != scope
            or observation.network_allowed is not False
            or type(observation.cost_cad_cents) is not int or observation.cost_cad_cents != 0
            or type(observation.observed_at) is not int
            or not max(grant.starts_at, now_epoch - _MAX_HEALTH_AGE_SECONDS) <= observation.observed_at <= now_epoch
            or type(observation.status) is not str or observation.status not in ("AVAILABLE", "UNAVAILABLE")
        ):
            raise VerificationBlocked("route_health_invalid_or_unqualified")
        by_pin[observation.pin] = observation

    unavailable = []
    for pin in grant.priority:
        observation = by_pin.get(pin)
        if observation is None:
            raise VerificationBlocked("route_health_missing")
        if observation.status == "AVAILABLE":
            return RouteDecision(pin, tuple(unavailable))
        unavailable.append(pin.adapter_id)
    raise VerificationBlocked("approved_routes_unavailable")
