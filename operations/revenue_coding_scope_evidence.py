"""Verify only pinned files from an authorized synthetic first-coding share."""

import argparse
from contextlib import ExitStack
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import stat
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from revenue_coding_review_packet import _MAX_BYTES, _unique_keys, _write_owner_private, prepare_coding_review_packet
from revenue_fixture_dispatch import canonical


_FILE_LIMIT = 256 * 1024
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def _read_regular(path: Path, *, limit: int = _MAX_BYTES, owner_private: bool = False) -> bytes:
    fd = os.open(path, _FILE_FLAGS)
    with os.fdopen(fd, "rb", buffering=0) as source:
        return _stable_read(source, limit, owner_private=owner_private)


def _identity(file_stat):
    return (
        file_stat.st_dev, file_stat.st_ino, file_stat.st_size,
        file_stat.st_mtime_ns, file_stat.st_ctime_ns, file_stat.st_nlink, file_stat.st_mode, file_stat.st_uid,
    )


def _stable_read(source, limit: int, *, owner_private: bool = False) -> bytes:
    before = os.fstat(source.fileno())
    if (
        not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
        or not 0 <= before.st_size <= limit
    ):
        raise ValueError("verify only bounded regular files with no aliases")
    if owner_private and (before.st_uid != os.getuid() or stat.S_IMODE(before.st_mode) != 0o600):
        raise ValueError("sealed input must belong to the operator with mode 0600")
    payload = source.read(limit + 1)
    if len(payload) != before.st_size or _identity(os.fstat(source.fileno())) != _identity(before):
        raise ValueError("scoped file changed during read")
    return payload


def _open_named_directory(path: Path, stack: ExitStack) -> int:
    if not path.is_absolute() or path.anchor != "/" or len(path.parts) <= 1 or ".." in path.parts:
        raise ValueError("a named absolute synthetic share directory is required")
    directory = os.open("/", _DIR_FLAGS)
    stack.callback(os.close, directory)
    for part in path.parts[1:]:
        directory = os.open(part, _DIR_FLAGS, dir_fd=directory)
        stack.callback(os.close, directory)
    return directory


def _scoped_file(share_fd: int, relative_path: str, expected_digest: str) -> dict:
    parts = relative_path.split("/")
    with ExitStack() as stack:
        directory = share_fd
        for part in parts[:-1]:
            directory = os.open(part, _DIR_FLAGS, dir_fd=directory)
            stack.callback(os.close, directory)
        fd = os.open(parts[-1], _FILE_FLAGS, dir_fd=directory)
        with os.fdopen(fd, "rb", buffering=0) as source:
            payload = _stable_read(source, _FILE_LIMIT)
    digest = hashlib.sha256(payload).hexdigest()
    if digest != expected_digest:
        raise ValueError("scoped file digest mismatch")
    return {"path": relative_path, "sha256": digest, "size_bytes": len(payload)}, payload


def _prepare_scope(intake: bytes, scope: bytes, *, expected_intake_sha256: str):
    prepared = prepare_coding_review_packet(intake, expected_sha256=expected_intake_sha256)
    packet = json.loads(prepared)
    request = packet["intake"]
    if (
        type(scope) is not bytes or not 0 < len(scope) <= _MAX_BYTES
        or hashlib.sha256(scope).hexdigest() != request["scope_sha256"]
    ):
        raise ValueError("scope declaration does not match the retained intake pin")
    try:
        declaration = json.loads(scope.decode("utf-8"), object_pairs_hook=_unique_keys)
        expected = {
            "schema_version": 1,
            "classification": "AUTHORIZED_SYNTHETIC_FIXTURE",
            "company_id": request["company_id"],
            "request_reference": request["request_reference"],
            "source_revision": request["source_revision"],
            "files": request["files"],
            "checks": request["checks"],
        }
        if canonical(declaration) != canonical(expected):
            raise ValueError("scope declaration differs from the retained intake")
    except (UnicodeError, RecursionError, json.JSONDecodeError) as error:
        raise ValueError("invalid scope declaration encoding") from error

    return prepared, packet, request, expected["classification"]


def _scope_evidence(prepared: bytes, packet: dict, request: dict, classification: str, verified) -> bytes:
    return canonical({
        "schema": "aevora.first-coding-scope-evidence.v1",
        "classification": classification,
        "company_id": request["company_id"],
        "audience": packet["audience"],
        "status": "HOLD",
        "request_reference": request["request_reference"],
        "intake_sha256": packet["intake_sha256"],
        "packet_sha256": hashlib.sha256(prepared).hexdigest(),
        "scope_sha256": request["scope_sha256"],
        "declared_source_revision": request["source_revision"],
        "vcs_revision_verified": False,
        "scoped_file_digests_verified": True,
        "files": [record for record, _ in verified],
        "checks": list(request["checks"]),
        "checks_executed": False,
        "worker_execution_authorized": False,
        "customer_contact_authorized": False,
        "delivery_authorized": False,
        "billing_authorized": False,
        "spending_authorized": False,
    }) + b"\n"


def _read_coding_scope(
    intake: bytes, scope: bytes, *, expected_intake_sha256: str, synthetic_share: Path,
):
    """Return evidence and the same verified input bytes, with release denied."""
    prepared, packet, request, classification = _prepare_scope(
        intake, scope, expected_intake_sha256=expected_intake_sha256,
    )
    with ExitStack() as stack:
        share_fd = _open_named_directory(synthetic_share, stack)
        verified = [_scoped_file(share_fd, item["path"], item["sha256"]) for item in request["files"]]
    return _scope_evidence(prepared, packet, request, classification, verified), verified


def verify_coding_scope(
    intake: bytes, scope: bytes, *, expected_intake_sha256: str, synthetic_share: Path,
) -> bytes:
    """Bind exact retained intake and scope to named file bytes, with release denied."""
    evidence, _ = _read_coding_scope(
        intake, scope, expected_intake_sha256=expected_intake_sha256, synthetic_share=synthetic_share,
    )
    return evidence


def seal_coding_scope(
    intake: bytes, scope: bytes, *, expected_intake_sha256: str, synthetic_share: Path,
) -> bytes:
    """Package the checked bytes without opening the scope or input files again."""
    evidence, verified = _read_coding_scope(
        intake, scope, expected_intake_sha256=expected_intake_sha256, synthetic_share=synthetic_share,
    )
    return _sealed_bundle(evidence, verified)


def _sealed_bundle(evidence: bytes, verified) -> bytes:
    bundle = BytesIO()
    with ZipFile(bundle, "w", compression=ZIP_STORED) as archive:
        members = [("scope-evidence.json", evidence)]
        members.extend((f"inputs/{record['path']}", payload) for record, payload in verified)
        for name, content in members:
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, content)
    return bundle.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("intake", type=Path)
    parser.add_argument("--scope", type=Path, required=True)
    parser.add_argument("--expected-intake-sha256", required=True)
    parser.add_argument("--synthetic-share", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sealed-input-zip", action="store_true",
                        help="Write a private ZIP with the validated evidence and named bytes")
    args = parser.parse_args()
    try:
        prepare = seal_coding_scope if args.sealed_input_zip else verify_coding_scope
        evidence = prepare(
            _read_regular(args.intake), _read_regular(args.scope),
            expected_intake_sha256=args.expected_intake_sha256, synthetic_share=args.synthetic_share,
        )
        _write_owner_private(args.output, evidence)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"First coding scope evidence refused: {exc}\n")
    print(hashlib.sha256(evidence).hexdigest())


if __name__ == "__main__":
    main()
