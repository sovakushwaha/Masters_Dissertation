"""Build the preliminary candidate screening register.

This step copies the existing lifecycle-linkage review and labels each
candidate for the next screening stage. It does not recalculate links,
verify Day 0, or decide final eligibility.
"""

from __future__ import annotations

import csv
import hashlib
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIRECTORY = PROJECT_ROOT / "04_Clean_Data" / "Takeover_Panel_Candidates"
LINKAGE_CSV = OUTPUT_DIRECTORY / "candidate_lifecycle_linkage_review.csv"
REGISTER_CSV = OUTPUT_DIRECTORY / "candidate_screening_register.csv"
SUMMARY_PATH = OUTPUT_DIRECTORY / "SCREENING_REGISTER_SUMMARY.md"
MASTER_CSV = PROJECT_ROOT / "02_Takeover_Events" / "takeover_events_master.csv"

# One CSV row as csv.DictReader returns it, or one register row to write.
Row = dict[str, str]

CAPITAL_REDUCTION_COMMENCEMENT = "Capital reduction and tender offer"
HYDROGEN_REVIEW_CANDIDATE_ID = "CAND0070"
HYDROGEN_SCREENING_NOTE = (
    "The source Offer Period Start falls outside the stated 2020-21 reporting "
    "period and requires independent verification."
)

CARRY_FORWARD_STATUSES = {
    "CLEAR_PROGRESSION",
    "MULTIPLE_LIFECYCLE_RECORDS",
    "FIRM_OFFER_NO_RESOLUTION",
}
REVIEW_STATUSES = {"SOURCE_RECORD_REVIEW", "NAME_MATCH_REVIEW"}

PRELIMINARY_REASONS = {
    "CLEAR_PROGRESSION": "At least one firm offer identified; clear lifecycle progression.",
    "MULTIPLE_LIFECYCLE_RECORDS": "Multiple firm-offer/resolution records; retained for detailed event review.",
    "FIRM_OFFER_NO_RESOLUTION": "Firm offer identified; absence of linked resolution does not prevent pre-announcement screening.",
    "NO_FIRM_OFFER": "No linked Firm Offers Announced record within the candidate episode.",
    "SOURCE_RECORD_REVIEW": "Source record contains an unresolved data-quality issue.",
    "NAME_MATCH_REVIEW": "Lifecycle-name relationship requires manual review.",
}

NOT_STARTED_FIELDS = [
    "uk_listing_check_status",
    "historical_ticker_check_status",
    "day0_verification_status",
    "market_data_check_status",
    "pre_event_history_check_status",
    "feature_constructability_check_status",
    "overlap_duplicate_check_status",
]

COPIED_FIELDS = [
    "candidate_id",
    "source_period",
    "offeree",
    "isin",
    "offer_period_start_clean",
    "commencement_type",
    "lifecycle_review_status",
    "firm_offer_match_count",
    "firm_offer_ids",
    "firm_offer_dates",
    "firm_offer_offerors",
    "firm_offer_categories",
    "resolution_match_count",
    "resolution_ids",
    "resolution_dates",
    "resolution_offerors",
    "resolution_outcomes",
]

REGISTER_COLUMNS = COPIED_FIELDS + [
    "preliminary_screening_status",
    "preliminary_screening_reason",
    "special_event_type_review",
    "source_record_review",
    *NOT_STARTED_FIELDS,
    "final_eligibility_status",
    "final_exclusion_reason",
    "screening_notes",
]

PROTECTED_INPUTS = [
    LINKAGE_CSV,
    MASTER_CSV,
    OUTPUT_DIRECTORY / "takeover_panel_candidate_population.csv",
    OUTPUT_DIRECTORY / "firm_offers_announced.csv",
    OUTPUT_DIRECTORY / "offers_resolved.csv",
    OUTPUT_DIRECTORY / "unmatched_lifecycle_names.csv",
]


def sha256_checksum(file_path: Path) -> str:
    """Return the SHA-256 checksum of a file without changing it."""
    digest = hashlib.sha256()
    with file_path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def checksums_for_inputs() -> dict[Path, str]:
    """Checksum the linkage input and the other files that must stay unchanged."""
    return {path: sha256_checksum(path) for path in PROTECTED_INPUTS}


def read_linkage_rows() -> list[Row]:
    """Read the completed linkage review. Do not recalculate it."""
    with LINKAGE_CSV.open(newline="", encoding="utf-8") as csv_file:
        return list(csv.DictReader(csv_file))


def preliminary_screening_status(lifecycle_status: str) -> str:
    """Map one lifecycle label to the preliminary screening label."""
    if lifecycle_status in CARRY_FORWARD_STATUSES:
        return "CARRY_FORWARD"
    if lifecycle_status == "NO_FIRM_OFFER":
        return "NOT_PRIMARY_POOL"
    if lifecycle_status in REVIEW_STATUSES:
        return "REVIEW_REQUIRED"
    raise ValueError(f"Unrecognised lifecycle review status: {lifecycle_status}")


def build_register_row(linkage_row: Row) -> Row:
    """Copy one linkage row and add the preliminary screening fields."""
    lifecycle_status = linkage_row["lifecycle_review_status"]
    register_row: Row = {field_name: linkage_row[field_name] for field_name in COPIED_FIELDS}
    register_row["preliminary_screening_status"] = preliminary_screening_status(lifecycle_status)
    register_row["preliminary_screening_reason"] = PRELIMINARY_REASONS[lifecycle_status]
    register_row["special_event_type_review"] = (
        "YES" if linkage_row["commencement_type"] == CAPITAL_REDUCTION_COMMENCEMENT else "NO"
    )
    register_row["source_record_review"] = (
        "YES" if lifecycle_status == "SOURCE_RECORD_REVIEW" else "NO"
    )
    for field_name in NOT_STARTED_FIELDS:
        register_row[field_name] = "NOT_STARTED"
    register_row["final_eligibility_status"] = "NOT_DECIDED"
    register_row["final_exclusion_reason"] = ""
    if linkage_row["candidate_id"] == HYDROGEN_REVIEW_CANDIDATE_ID:
        register_row["screening_notes"] = HYDROGEN_SCREENING_NOTE
    else:
        register_row["screening_notes"] = ""
    return register_row


def validate_register(linkage_rows: list[Row], register_rows: list[Row]) -> list[str]:
    """Check the required counts and the fields that must remain undecided."""
    errors: list[str] = []
    if len(register_rows) != 477:
        errors.append(f"Expected 477 register rows, found {len(register_rows)}.")

    linkage_ids = [row["candidate_id"] for row in linkage_rows]
    register_ids = [row["candidate_id"] for row in register_rows]
    if len(register_ids) != len(set(register_ids)):
        errors.append("candidate_id values are not unique.")
    if set(register_ids) != set(linkage_ids):
        errors.append("The register does not contain every linkage candidate exactly once.")

    status_counts = Counter(row["preliminary_screening_status"] for row in register_rows)
    expected_counts = {
        "CARRY_FORWARD": 310,
        "NOT_PRIMARY_POOL": 166,
        "REVIEW_REQUIRED": 1,
    }
    for status, expected_count in expected_counts.items():
        if status_counts[status] != expected_count:
            errors.append(
                f"{status} count is {status_counts[status]}, expected {expected_count}."
            )

    for row in register_rows:
        lifecycle_status = row["lifecycle_review_status"]
        screening_status = row["preliminary_screening_status"]
        if lifecycle_status == "NO_FIRM_OFFER" and screening_status != "NOT_PRIMARY_POOL":
            errors.append(f"{row['candidate_id']} is NO_FIRM_OFFER but not NOT_PRIMARY_POOL.")
        if lifecycle_status in CARRY_FORWARD_STATUSES and screening_status != "CARRY_FORWARD":
            errors.append(f"{row['candidate_id']} was not carried forward.")
        if row["candidate_id"] == HYDROGEN_REVIEW_CANDIDATE_ID and screening_status != "REVIEW_REQUIRED":
            errors.append("CAND0070 is not REVIEW_REQUIRED.")
        if row["final_eligibility_status"] != "NOT_DECIDED":
            errors.append(f"{row['candidate_id']} has a final eligibility decision.")
        if row["final_exclusion_reason"] != "":
            errors.append(f"{row['candidate_id']} has a final exclusion reason.")
        for field_name in NOT_STARTED_FIELDS:
            if row[field_name] != "NOT_STARTED":
                errors.append(f"{row['candidate_id']} has {field_name} other than NOT_STARTED.")
    return errors


def write_register(register_rows: list[Row]) -> None:
    """Write the new screening register."""
    with REGISTER_CSV.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=REGISTER_COLUMNS)
        writer.writeheader()
        for row in register_rows:
            writer.writerow(row)


def markdown_table(headers: list[str], rows: Sequence[Sequence[object]]) -> str:
    """Build a simple Markdown table."""
    header_line = "| " + " | ".join(headers) + " |"
    separator_line = "| " + " | ".join("---" for _ in headers) + " |"
    body = ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return "\n".join([header_line, separator_line, *body])


def write_summary(register_rows: list[Row], checksums_match: bool) -> None:
    """Write the screening summary from the register just created."""
    status_counts = Counter(row["preliminary_screening_status"] for row in register_rows)
    carried_forward_counts = Counter(
        row["lifecycle_review_status"]
        for row in register_rows
        if row["preliminary_screening_status"] == "CARRY_FORWARD"
    )
    not_primary_pool_count = sum(
        1 for row in register_rows if row["lifecycle_review_status"] == "NO_FIRM_OFFER"
    )
    review_rows = [
        row for row in register_rows
        if row["preliminary_screening_status"] == "REVIEW_REQUIRED"
    ]
    special_rows = [
        row for row in register_rows if row["special_event_type_review"] == "YES"
    ]
    review_table = markdown_table(
        ["Candidate ID", "Offeree", "Lifecycle status", "Preliminary status", "Screening note"],
        [[
            row["candidate_id"],
            row["offeree"],
            row["lifecycle_review_status"],
            row["preliminary_screening_status"],
            row["screening_notes"],
        ] for row in review_rows],
    ) if review_rows else "No REVIEW_REQUIRED candidates were found."
    special_ids = ", ".join(row["candidate_id"] for row in special_rows) or "(none)"

    summary = f"""# Candidate Screening Register Summary

## Purpose

This register preserves the complete 477-candidate audit trail and identifies the preliminary detailed-screening pool.

It is not the final dissertation sample. No Day 0 has been verified, and no final inclusion or exclusion decision has been made.

## Population

- Total candidates: {len(register_rows)}
- CARRY_FORWARD: {status_counts["CARRY_FORWARD"]}
- NOT_PRIMARY_POOL: {status_counts["NOT_PRIMARY_POOL"]}
- REVIEW_REQUIRED: {status_counts["REVIEW_REQUIRED"]}

## Carried-Forward Population

- CLEAR_PROGRESSION: {carried_forward_counts["CLEAR_PROGRESSION"]}
- MULTIPLE_LIFECYCLE_RECORDS: {carried_forward_counts["MULTIPLE_LIFECYCLE_RECORDS"]}
- FIRM_OFFER_NO_RESOLUTION: {carried_forward_counts["FIRM_OFFER_NO_RESOLUTION"]}

## Not Primary Pool

{not_primary_pool_count} candidates have lifecycle status NO_FIRM_OFFER.

These records remain in the register. They have not been deleted.

## Review Cases

{review_table}

## Special Event-Type Review

{len(special_rows)} candidates have commencement type "Capital reduction and tender offer".

Candidate IDs: {special_ids}.

No eligibility decision has been made for these cases.

## Screening Checks Not Yet Started

The following checks have not yet been performed:

- UK listing verification;
- historical ticker verification;
- Day 0 verification;
- market-data availability;
- pre-event history assessment;
- feature constructability assessment;
- overlapping/duplicate event assessment.

Every corresponding status field is NOT_STARTED.

## Final Eligibility

No candidate has been finally included. No candidate has been finally excluded. Every final_eligibility_status value remains NOT_DECIDED.

## Next Step

Detailed screening will begin with the carried-forward population. Authoritative evidence will be used to verify event eligibility, UK listing status, the historical ticker, and Day 0 before market-data testing.

Input files remained unchanged: {"yes" if checksums_match else "NO"}.
"""
    SUMMARY_PATH.write_text(summary, encoding="utf-8")


def main() -> None:
    """Create the register only when the required counts are met."""
    checksum_before = checksums_for_inputs()
    linkage_rows = read_linkage_rows()
    register_rows = [build_register_row(row) for row in linkage_rows]
    validation_errors = validate_register(linkage_rows, register_rows)
    if validation_errors:
        print("ERROR: screening-register validation failed.")
        for error in validation_errors:
            print(f"ERROR: {error}")
        sys.exit(1)

    checksum_after_reading = checksums_for_inputs()
    if checksum_before != checksum_after_reading:
        print("ERROR: an input file checksum changed while the linkage file was being read.")
        sys.exit(1)

    write_register(register_rows)
    checksum_after_writing = checksums_for_inputs()
    checksums_match = checksum_before == checksum_after_writing
    if not checksums_match:
        print("ERROR: an input file checksum changed while the register was written.")
        sys.exit(1)

    write_summary(register_rows, checksums_match)
    print(f"Register rows: {len(register_rows)}")
    print(f"Register CSV: {REGISTER_CSV}")
    print(f"Summary: {SUMMARY_PATH}")
    print("Input checksums matched.")


if __name__ == "__main__":
    main()
