"""Project explicitly assigned, operator-retained OCC wire files read-only."""

from collections.abc import Mapping
import os
import secrets

from occ_protected_custody import _file_state, private_target_directory, read_protected_bytes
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


def stage_retained_report_file(*, company, path, file_owner_uid, wire, trust, journal,
                               witnessed_enrollment_pin, now):
    """Stage exact accepted bytes once at a protected local destination."""
    if company not in _COMPANIES or type(file_owner_uid) is not int or file_owner_uid != os.geteuid():
        raise ValueError("retained staging requires an explicit company and local file owner")
    lane = "ai_revenue_wire" if company == "ai_revenue" else "trading_wire"
    verified = read_accepted_visibility(
        **{lane: wire}, trust_by_company={company: trust}, journal_by_company={company: journal},
        witnessed_enrollment_pins={company: witnessed_enrollment_pin}, now=now,
    )["companies"][company]
    if verified.get("verified_retained_receipt") is not True:
        raise ValueError("only the latest accepted eligible company report may be staged")

    path, before = private_target_directory(path, file_owner_uid)
    if not path.name:
        raise ValueError("retained staging requires an explicit destination file")
    directory = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        if _file_state(os.fstat(directory)) != before:
            raise ValueError("retained staging directory changed before write")
        temporary = f".occ-retained-{secrets.token_hex(16)}"
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
                     dir_fd=directory)
        try:
            with os.fdopen(fd, "wb") as file:
                os.fchmod(file.fileno(), 0o600)
                file.write(wire)
                file.flush()
                os.fsync(file.fileno())
                staged = _file_state(os.fstat(file.fileno()))
            if _file_state(os.stat(temporary, dir_fd=directory, follow_symlinks=False)) != staged:
                raise ValueError("retained bytes changed before staging")
            try:
                os.link(temporary, path.name, src_dir_fd=directory, dst_dir_fd=directory,
                        follow_symlinks=False)
            except FileExistsError:
                raise ValueError("retained staging destination already exists") from None
        finally:
            os.unlink(temporary, dir_fd=directory)
        os.fsync(directory)
        if private_target_directory(path, file_owner_uid)[1][:3] != before[:3]:
            raise ValueError("retained staging directory changed during write")
    finally:
        os.close(directory)
