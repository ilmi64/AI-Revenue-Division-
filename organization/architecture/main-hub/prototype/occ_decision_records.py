"""Company-local decision register projection for signed read-only reporting."""

from datetime import datetime

from m2_envelope_semantics import COMPANIES
from occ_readonly import _enforce_json_resource_limits


DECISION_STATUSES = ("proposed", "active", "superseded", "withdrawn")
_MAX_COUNT = (1 << 53) - 1


def project_decision_counts(value, company):
    """Validate summaries entering OCC; never carry raw decisions or authority."""
    if (
        company not in COMPANIES or not isinstance(value, dict)
        or set(value) != {"company_id", "status_counts", "pending_owner_review_count"}
        or value["company_id"] != company
    ):
        raise ValueError("decision register summary is outside company scope")
    counts, pending = value["status_counts"], value["pending_owner_review_count"]
    if (
        not isinstance(counts, dict) or set(counts) != set(DECISION_STATUSES)
        or any(type(count) is not int or not 0 <= count <= _MAX_COUNT for count in counts.values())
        or sum(counts.values()) > _MAX_COUNT
        or type(pending) is not int or not 0 <= pending <= counts["proposed"] + counts["active"]
    ):
        raise ValueError("decision register counters are invalid")
    return {"company_id": company, "status_counts": {status: counts[status] for status in DECISION_STATUSES},
            "pending_owner_review_count": pending}


def summarize_company_decisions(fixture, *, company, workstreams, now):
    """Reduce the company's local M2-format history to publisher-safe counts."""
    from validate_m2_schema import pinned_record_validator

    if (
        company not in COMPANIES or not isinstance(fixture, dict)
        or set(fixture) != {"schema_version", "decisions"}
        or fixture["schema_version"] != "0.1" or not isinstance(fixture["decisions"], list)
        or not isinstance(workstreams, list)
        or not isinstance(now, datetime) or now.utcoffset() is None
    ):
        raise ValueError("company decision input is invalid or unavailable")
    _enforce_json_resource_limits(fixture)
    _enforce_json_resource_limits(workstreams)
    check_workstreams = pinned_record_validator("workstream")
    identifiers = set()
    for stream in workstreams:
        if (
            not check_workstreams.is_valid(stream) or stream["company_scope"] != [company]
            or stream["workstream_id"] in identifiers
        ):
            raise ValueError("decision workstream is invalid or outside company scope")
        identifiers.add(stream["workstream_id"])

    check_decisions = pinned_record_validator("decision")
    prior = {}
    superseded = set()
    counts = dict.fromkeys(DECISION_STATUSES, 0)
    pending = 0
    for record in fixture["decisions"]:
        if (
            not check_decisions.is_valid(record) or record["scope"] != company
            or record["affected_companies"] != [company] or record["decision_id"] in prior
            or set(record["workstream_ids"]) - identifiers
        ):
            raise ValueError("decision record is invalid or outside company scope")
        recorded = datetime.fromisoformat(record["recorded_at"])
        if recorded > now:
            raise ValueError("decision record timestamp is in the future")
        predecessor = record.get("supersedes")
        if predecessor is not None:
            if (
                predecessor in superseded or predecessor not in prior
                or prior[predecessor][0] != "superseded" or prior[predecessor][1] >= recorded
            ):
                raise ValueError("decision supersession is not an ordered company-local history")
            superseded.add(predecessor)
        status = record["status"]
        counts[status] += 1
        if record["approval_state"] == "pending_owner" and status in ("proposed", "active"):
            pending += 1
        prior[record["decision_id"]] = (status, recorded)
    return project_decision_counts(
        {"company_id": company, "status_counts": counts, "pending_owner_review_count": pending}, company,
    )
