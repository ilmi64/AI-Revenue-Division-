"""Project explicitly assigned, operator-retained OCC wire files read-only."""

from collections.abc import Mapping

from occ_protected_custody import read_protected_bytes
from occ_signed_visibility import _MAX_WIRE, read_accepted_visibility


_COMPANIES = ("ai_revenue", "trading_technology")


def _read_wire(path, uid):
    if path is None:
        return None
    try:
        return read_protected_bytes(path, uid, maximum_bytes=_MAX_WIRE)
    except FileNotFoundError:
        return None
    except (OSError, TypeError, ValueError):
        # Reject the scope without exposing a path, permission detail or raw wire.
        return b""


def read_retained_report_files(*, ai_revenue_path=None, trading_path=None, file_owner_uids,
                               trust_by_company, journal_by_company, witnessed_enrollment_pins,
                               now, include_receipt_window=False):
    """Load the latest retained company reports from protected local files."""
    if not isinstance(file_owner_uids, Mapping) or set(file_owner_uids).difference(_COMPANIES):
        raise ValueError("retained file owner configuration must be company-scoped")
    ai, trading = (_read_wire(path, file_owner_uids.get(company)) for company, path in zip(
        _COMPANIES, (ai_revenue_path, trading_path), strict=True,
    ))
    return read_accepted_visibility(
        ai_revenue_wire=ai, trading_wire=trading, trust_by_company=trust_by_company,
        journal_by_company=journal_by_company, witnessed_enrollment_pins=witnessed_enrollment_pins,
        now=now, include_receipt_window=include_receipt_window,
    )
