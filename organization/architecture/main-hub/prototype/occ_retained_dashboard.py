"""Render the existing OCC dashboard from private, enrolled retained reports."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3

from occ_decision_records import project_decision_counts
from occ_divisional_telemetry import RESOURCE_STATUSES
from occ_durable_receipt_anchor import DurableReceiptAnchor
from occ_mobile_visibility import render_mobile_visibility
from occ_protected_custody import preflight_protected_custody, read_protected_bytes
from occ_readonly import VALID_SUBSYSTEM, _strict_object
from occ_retained_report_files import read_retained_report_files
from occ_signed_visibility import PublisherTrust, ReceiptJournal


_COMPANIES = ("ai_revenue", "trading_technology")
_PROFILE_FIELDS = {"company_id", "wire_path", "journal_path", "authority_path", "owner_uids",
                   "custodian_public_key", "enrollment_pin", "publisher"}
_PUBLISHER_FIELDS = {"publisher_id", "key_id", "public_key", "source_revision", "valid_from", "valid_until"}
_PUBLISHER_OPTIONAL = {"revoked", "payload_source_revision", "divisional_telemetry"}
_MAX_PROFILE_BYTES = 8192


def _hex(value, size):
    if not isinstance(value, str) or not re.fullmatch(rf"[0-9a-f]{{{size * 2}}}", value):
        raise ValueError("invalid public profile pin")
    return bytes.fromhex(value)


def _read_profile(path, company, now):
    raw = read_protected_bytes(path, os.geteuid(), maximum_bytes=_MAX_PROFILE_BYTES)
    profile = json.loads(raw.decode("utf-8"), object_pairs_hook=_strict_object)
    if not isinstance(profile, dict) or set(profile) != _PROFILE_FIELDS or profile["company_id"] != company:
        raise ValueError("invalid company profile")
    publisher = profile["publisher"]
    owners = profile["owner_uids"]
    if (
        not isinstance(publisher, dict) or not _PUBLISHER_FIELDS <= publisher.keys()
        or publisher.keys() - (_PUBLISHER_FIELDS | _PUBLISHER_OPTIONAL)
        or not isinstance(owners, dict) or set(owners) != {"wire", "journal", "authority"}
        or any(type(value) is not int or value < 0 for value in owners.values())
    ):
        raise ValueError("invalid publisher configuration")
    paths = (profile["wire_path"], profile["journal_path"], profile["authority_path"])
    if any(not isinstance(value, str) or not Path(value).is_absolute() for value in paths):
        raise ValueError("retained dashboard paths must be explicit absolute paths")
    wire_path, journal_path, authority_path = map(Path, paths)
    pin = _hex(profile["enrollment_pin"], 32).hex()
    custodian = _hex(profile["custodian_public_key"], 32)
    trust = PublisherTrust(company, **{
        **publisher, "public_key": _hex(publisher["public_key"], 32),
        "valid_from": datetime.fromisoformat(publisher["valid_from"]),
        "valid_until": datetime.fromisoformat(publisher["valid_until"]),
    })
    authority = DurableReceiptAnchor(authority_path, {company: custodian}, {company: pin})
    journal = ReceiptJournal(journal_path, company, authority)
    preflight_protected_custody(journal, trust=trust, now=now, expected_enrollment=pin,
                               journal_uid=owners["journal"], authority_uid=owners["authority"])
    return wire_path, owners["wire"], trust, journal, pin


def review_retained_dashboard(*, aevora_profile=None, trading_profile=None, now=None):
    """Review independently configured companies; never write inputs or stores."""
    now = datetime.now(timezone.utc) if now is None else now
    if not isinstance(now, datetime) or now.utcoffset() is None or now.utcoffset().total_seconds() != 0:
        raise ValueError("retained dashboard requires a UTC clock")
    profiles = {}
    rejected = set()
    for company, profile in zip(_COMPANIES, (aevora_profile, trading_profile), strict=True):
        if profile is None:
            continue
        try:
            profiles[company] = _read_profile(profile, company, now)
        except (KeyError, OSError, OverflowError, RecursionError, TypeError, ValueError, sqlite3.Error):
            rejected.add(company)

    report = read_retained_report_files(
        ai_revenue_path=profiles.get("ai_revenue", (None,))[0],
        trading_path=profiles.get("trading_technology", (None,))[0],
        file_owner_uids={company: profile[1] for company, profile in profiles.items()},
        trust_by_company={company: profile[2] for company, profile in profiles.items()},
        journal_by_company={company: profile[3] for company, profile in profiles.items()},
        witnessed_enrollment_pins={company: profile[4] for company, profile in profiles.items()},
        now=now,
        include_receipt_window=True,
    )
    for company in rejected:
        report["companies"][company] = {"input_status": "REJECTED", "authentication": "UNVERIFIED"}
    return report



def _mapping(value):
    return value if isinstance(value, dict) else {}


def _reported_status(value, allowed):
    return value if isinstance(value, str) and value in allowed else "UNKNOWN"


def project_governance_review(report):
    """Build a minimal council follow-up from the in-process retained projection."""
    if (
        not isinstance(report, dict) or report.get("mode") != "offline_read_only"
        or report.get("operational_claim") is not False
        or set(_mapping(report.get("companies"))) != set(_COMPANIES)
    ):
        raise ValueError("review requires a company-scoped read-only dashboard projection")

    review = {}
    for company in _COMPANIES:
        current = _mapping(report["companies"][company])
        entry = {"retained_report": "UNAVAILABLE", "council_review": {"state": "NOT_REPORTED"},
                 "workforce_subsystem": "UNKNOWN", "recovery_subsystem": "UNKNOWN"}
        review[company] = entry
        if (
            current.get("input_status") not in ("UNVERIFIED", "UNVERIFIED_UNTIMED")
            or current.get("authentication") != "AUTHENTICATED_OFFLINE"
            or current.get("verified_retained_receipt") is not True
            or current.get("verified_witnessed_enrollment") is not True
        ):
            continue
        entry["retained_report"] = "VERIFIED"
        subsystems = _mapping(current.get("reported_subsystem_statuses"))
        entry["workforce_subsystem"] = _reported_status(subsystems.get("ai_workforce"), VALID_SUBSYSTEM)
        entry["recovery_subsystem"] = _reported_status(subsystems.get("recovery"), VALID_SUBSYSTEM)
        telemetry = _mapping(current.get("reported_divisional_telemetry"))
        if company == "ai_revenue":
            resources = _mapping(telemetry.get("resource_qualification"))
            entry["workforce_resource_qualification"] = _reported_status(
                resources.get("native_workforce"), RESOURCE_STATUSES,
            )
        try:
            records = project_decision_counts(telemetry.get("decision_register"), company)
        except ValueError:
            continue
        pending = records["pending_owner_review_count"]
        entry["council_review"] = {
            "state": "PENDING_OWNER_REVIEW" if pending else "NONE_REPORTED",
            "pending_owner_review_count": pending,
        }
    return {"mode": "offline_read_only", "operational_claim": False, "companies": review}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aevora-profile", type=Path)
    parser.add_argument("--trading-profile", type=Path)
    parser.add_argument("--format", choices=("json", "mobile-html", "review-json"), default="mobile-html")
    args = parser.parse_args()
    if args.aevora_profile is None and args.trading_profile is None:
        parser.error("supply at least one company profile")
    now = datetime.now(timezone.utc)
    report = review_retained_dashboard(aevora_profile=args.aevora_profile,
                                       trading_profile=args.trading_profile, now=now)
    if args.format == "mobile-html":
        print(render_mobile_visibility(report, assessed_at=now))
    else:
        if args.format == "review-json":
            report = project_governance_review(report)
        print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
