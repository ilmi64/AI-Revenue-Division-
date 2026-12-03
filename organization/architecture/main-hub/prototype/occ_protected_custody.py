"""Read-only filesystem and enrollment checks for local OCC commissioning."""

import os
from pathlib import Path
from stat import S_ISDIR, S_ISREG, S_ISVTX

from occ_durable_receipt_anchor import DurableReceiptAnchor
from occ_signed_visibility import ReceiptJournal


def _identity(info):
    return info.st_dev, info.st_ino


def _file_state(info):
    return _identity(info), info.st_mode, info.st_uid, info.st_nlink, info.st_size, info.st_ctime_ns


def private_target_directory(path, expected_uid):
    if type(expected_uid) is not int or expected_uid < 0:
        raise ValueError("custody owner UID must be explicitly configured")
    path = Path(path).absolute()
    if ".." in path.parts:
        raise ValueError("custody paths may not use parent traversal")
    filesystem_owner = Path(path.anchor).stat().st_uid
    for parent in reversed(path.parent.parents):
        info = parent.lstat()
        if not S_ISDIR(info.st_mode):
            raise ValueError("custody path traverses a link or non-directory")
        if (
            info.st_uid not in (filesystem_owner, expected_uid)
            or info.st_mode & 0o022 and not (info.st_uid == filesystem_owner and info.st_mode & S_ISVTX)
        ):
            raise ValueError("custody path traverses a shared or untrusted directory")
    parent = path.parent.lstat()
    if not S_ISDIR(parent.st_mode) or parent.st_uid != expected_uid or parent.st_mode & 0o077:
        raise ValueError("custody path's directory must be owner-private and unaliased")
    return path, _file_state(parent)


def _private_state(path, expected_uid):
    path, parent_state = private_target_directory(path, expected_uid)
    item = path.lstat()
    if (
        not S_ISREG(item.st_mode) or item.st_uid != expected_uid
        or item.st_mode & 0o077 or item.st_nlink != 1
    ):
        raise ValueError("custody file must be owner-private and unaliased")
    return path, (parent_state, _file_state(item))


def read_protected_bytes(path, expected_uid, *, maximum_bytes):
    """Read bounded private bytes without accepting aliased or changing files."""
    if type(maximum_bytes) is not int or maximum_bytes <= 0:
        raise ValueError("protected read requires a positive byte limit")
    path, before = _private_state(path, expected_uid)
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as handle:
        if _file_state(os.fstat(descriptor)) != before[1]:
            raise ValueError("protected file changed before read")
        raw = handle.read(maximum_bytes + 1)
        if _file_state(os.fstat(descriptor)) != before[1]:
            raise ValueError("protected file changed during read")
    if _private_state(path, expected_uid)[1] != before or not 0 < len(raw) <= maximum_bytes:
        raise ValueError("protected file changed or exceeded its byte limit")
    return raw


def _protected_state(path, expected_uid):
    path, state = _private_state(path, expected_uid)
    for suffix in ("-journal", "-wal", "-shm"):
        try:
            path.with_name(path.name + suffix).lstat()
        except FileNotFoundError:
            continue
        raise ValueError("custody database has a SQLite sidecar")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if _file_state(os.fstat(descriptor)) != state[1]:
            raise ValueError("custody database changed during header verification")
        header = os.read(descriptor, 20)
        if not header.startswith(b"SQLite format 3\x00") or header[18:20] != b"\x01\x01":
            raise ValueError("custody database must use the rollback journal format")
    finally:
        os.close(descriptor)
    return state


def protected_custody_file_state(journal, *, journal_uid, authority_uid):
    """Check quiescent protected files and return their local identities for comparison."""
    if not isinstance(journal, ReceiptJournal) or not isinstance(journal.anchor, DurableReceiptAnchor):
        raise ValueError("a durable company custody journal is required")
    state = (_protected_state(journal.path, journal_uid), _protected_state(journal.anchor.path, authority_uid))
    (journal_dir, journal_file), (authority_dir, authority_file) = state
    if journal_dir[0] == authority_dir[0] or journal_file[0] == authority_file[0]:
        raise ValueError("custody authority and receipt journal need distinct directories and files")
    return state


def preflight_protected_custody(
    journal, *, trust, now, expected_enrollment, journal_uid, authority_uid,
):
    """Check protected, quiescent files and aligned enrolled custody, without a write."""
    owners = {"journal_uid": journal_uid, "authority_uid": authority_uid}
    before = protected_custody_file_state(journal, **owners)
    view = journal.preflight_witnessed_custody(
        trust=trust, now=now, expected_enrollment=expected_enrollment,
    )
    if protected_custody_file_state(journal, **owners) != before:
        raise ValueError("custody files changed during read-only verification")
    return {**view, "local_file_protection_verified": True}
