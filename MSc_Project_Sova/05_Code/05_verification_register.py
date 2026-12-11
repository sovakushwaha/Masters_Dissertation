"""Prepare the detailed event-verification register.

Copies the 310 CARRY_FORWARD candidates into an empty evidence register.
It does not research companies, verify listings, tickers or Day 0, or
decide final eligibility.
"""

from __future__ import annotations

import csv
import hashlib
import sys
from collections import Counter
from pathlib import Path


# One row of a CSV register: column name -> cell text.
Row = dict[str, str]

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CANDIDATE_DIRECTORY = PROJECT_ROOT / "04_Clean_Data" / "Takeover_Panel_Candidates"
OUTPUT_DIRECTORY = PROJECT_ROOT / "04_Clean_Data" / "Takeover_Event_Verification"
SCREENING_REGISTER_CSV = CANDIDATE_DIRECTORY / "candidate_screening_register.csv"
REGISTER_CSV = OUTPUT_DIRECTORY / "detailed_event_verification_register.csv"
SUMMARY_PATH = OUTPUT_DIRECTORY / "VERIFICATION_REGISTER_SUMMARY.md"
MASTER_CSV = PROJECT_ROOT / "02_Takeover_Events" / "takeover_events_master.csv"

PERIOD_ORDER = ["2020-21", "2021-22", "2022-23", "2023-24", "2024-25", "2025-26"]
LIFECYCLE_ORDER = [
    "CLEAR_PROGRESSION",
    "MULTIPLE_LIFECYCLE_RECORDS",
    "FIRM_OFFER_NO_RESOLUTION",
]
SPECIAL_EVENT_CANDIDATE_IDS = ("CAND0280", "CAND0304")
EXCLUDED_REVIEW_CANDIDATE_ID = "CAND0070"

NOT_STARTED_FIELDS = [
    "event_suitability_status",
    "uk_listing_status",
    "historical_ticker_status",
    "day0_status",
    "multiple_bidder_review_status",
    "verification_overall_status",
    "market_data_status",
    "pre_event_history_status",
    "feature_constructability_status",
    "overlap_duplicate_status",
]

BLANK_FIELDS = [
    "event_suitability_notes",
    "verified_market",
    "listing_evidence_source",
    "listing_evidence_url",
    "listing_evidence_notes",
    "historical_ticker",
    "ticker_evidence_source",
    "ticker_evidence_url",
    "ticker_evidence_notes",
    "verified_day0",
    "announcement_type",
    "day0_evidence_source",
    "day0_evidence_url",
    "day0_evidence_title",
    "day0_evidence_notes",
    "secondary_evidence_source",
    "secondary_evidence_url",
    "secondary_evidence_notes",
    "multiple_bidder_notes",
    "verification_notes",
    "final_exclusion_reason",
]

REGISTER_COLUMNS = [
    "candidate_id",
    "source_period",
    "offeree",
    "isin",
    "offer_period_start",
    "commencement_type",
    "lifecycle_review_status",
    "firm_offer_ids",
    "firm_offer_dates",
    "firm_offer_offerors",
    "firm_offer_categories",
    "resolution_ids",
    "resolution_dates",
    "resolution_offerors",
    "resolution_outcomes",
    "special_event_type_review",
    "event_suitability_status",
    "event_suitability_notes",
    "uk_listing_status",
    "verified_market",
    "listing_evidence_source",
    "listing_evidence_url",
    "listing_evidence_notes",
    "historical_ticker_status",
    "historical_ticker",
    "ticker_evidence_source",
    "ticker_evidence_url",
    "ticker_evidence_notes",
    "day0_status",
    "verified_day0",
    "announcement_type",
    "day0_evidence_source",
    "day0_evidence_url",
    "day0_evidence_title",
    "day0_evidence_notes",
    "secondary_evidence_source",
    "secondary_evidence_url",
    "secondary_evidence_notes",
    "multiple_bidder_review_status",
    "multiple_bidder_notes",
    "verification_overall_status",
    "verification_notes",
    "market_data_status",
    "pre_event_history_status",
    "feature_constructability_status",
    "overlap_duplicate_status",
    "final_eligibility_status",
    "final_exclusion_reason",
]

COPIED_FIELDS = [
    "candidate_id",
    "source_period",
    "offeree",
    "isin",
    "commencement_type",
    "lifecycle_review_status",
    "firm_offer_ids",
    "firm_offer_dates",
    "firm_offer_offerors",
    "firm_offer_categories",
    "resolution_ids",
    "resolution_dates",
    "resolution_offerors",
    "resolution_outcomes",
    "special_event_type_review",
]

PROTECTED_INPUTS = [
    SCREENING_REGISTER_CSV,
    MASTER_CSV,
    CANDIDATE_DIRECTORY / "takeover_panel_candidate_population.csv",
    CANDIDATE_DIRECTORY / "firm_offers_announced.csv",
    CANDIDATE_DIRECTORY / "offers_resolved.csv",
    CANDIDATE_DIRECTORY / "candidate_lifecycle_linkage_review.csv",
    CANDIDATE_DIRECTORY / "unmatched_lifecycle_names.csv",
]


def sha256_checksum(file_path: Path) -> str:
    """Return the SHA-256 checksum of a file without changing it."""
    digest = hashlib.sha256()
    with file_path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def checksums_for_inputs() -> dict[Path, str]:
    """Checksum the screening register and the other files that must stay unchanged."""
    return {path: sha256_checksum(path) for path in PROTECTED_INPUTS}


def read_screening_register() -> list[Row]:
    """Read the preliminary screening register."""
    with SCREENING_REGISTER_CSV.open(newline="", encoding="utf-8") as csv_file:
        return list(csv.DictReader(csv_file))


def build_verification_row(screening_row: Row) -> Row:
    """Copy one carried-forward candidate and leave the evidence fields empty."""
    verification_row: Row = {field_name: screening_row[field_name] for field_name in COPIED_FIELDS}
    verification_row["offer_period_start"] = screening_row["offer_period_start_clean"]
    for field_name in NOT_STARTED_FIELDS:
        verification_row[field_name] = "NOT_STARTED"
    for field_name in BLANK_FIELDS:
        verification_row[field_name] = ""
    verification_row["final_eligibility_status"] = "NOT_DECIDED"
    return verification_row


def validate_register(screening_rows: list[Row], verification_rows: list[Row]) -> list[str]:
    """Check that only the 310 carried-forward candidates were copied."""
    errors: list[str] = []
    if len(verification_rows) != 310:
        errors.append(f"Expected 310 verification rows, found {len(verification_rows)}.")

    verification_ids = [row["candidate_id"] for row in verification_rows]
    if len(verification_ids) != len(set(verification_ids)):
        errors.append("candidate_id values are not unique.")

    carry_forward_ids = {
        row["candidate_id"]
        for row in screening_rows
        if row["preliminary_screening_status"] == "CARRY_FORWARD"
    }
    if set(verification_ids) != carry_forward_ids:
        errors.append("The verification register does not match the CARRY_FORWARD candidates.")

    not_primary_ids = {
        row["candidate_id"]
        for row in screening_rows
        if row["preliminary_screening_status"] == "NOT_PRIMARY_POOL"
    }
    if not_primary_ids.intersection(verification_ids):
        errors.append("A NOT_PRIMARY_POOL candidate appears in the verification register.")
    if EXCLUDED_REVIEW_CANDIDATE_ID in verification_ids:
        errors.append("CAND0070 appears in the verification register.")

    verification_by_id = {row["candidate_id"]: row for row in verification_rows}
    for candidate_id in SPECIAL_EVENT_CANDIDATE_IDS:
        row = verification_by_id.get(candidate_id)
        if row is None:
            errors.append(f"{candidate_id} is missing from the verification register.")
        elif row["special_event_type_review"] != "YES":
            errors.append(f"{candidate_id} does not retain special_event_type_review = YES.")

    for row in verification_rows:
        for field_name in NOT_STARTED_FIELDS:
            if row[field_name] != "NOT_STARTED":
                errors.append(f"{row['candidate_id']} has {field_name} other than NOT_STARTED.")
        if row["final_eligibility_status"] != "NOT_DECIDED":
            errors.append(f"{row['candidate_id']} has a final eligibility decision.")
        for field_name in BLANK_FIELDS:
            if row[field_name] != "":
                errors.append(f"{row['candidate_id']} has a populated {field_name}.")
        if row["offer_period_start"] != next(
            source["offer_period_start_clean"]
            for source in screening_rows
            if source["candidate_id"] == row["candidate_id"]
        ):
            errors.append(f"{row['candidate_id']} offer-period start was altered.")
    return errors


def write_register(verification_rows: list[Row]) -> None:
    """Write the new verification register."""
    OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    with REGISTER_CSV.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=REGISTER_COLUMNS)
        writer.writeheader()
        for row in verification_rows:
            writer.writerow({field_name: row[field_name] for field_name in REGISTER_COLUMNS})


def markdown_table(headers: list[str], rows: list[list[object]]) -> str:
    """Build a simple Markdown table."""
    header_line = "| " + " | ".join(headers) + " |"
    separator_line = "| " + " | ".join("---" for _ in headers) + " |"
    body = ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return "\n".join([header_line, separator_line, *body])


def ordered_count_rows(counter: Counter[str], preferred_order: list[str]) -> list[list[object]]:
    """List known categories first, then any unexpected labels."""
    rows: list[list[object]] = [[label, counter[label]] for label in preferred_order if counter[label]]
    for label, count in sorted(counter.items()):
        if label not in preferred_order:
            rows.append([label, count])
    return rows


def write_summary(verification_rows: list[Row], checksums_match: bool) -> None:
    """Write the verification-register summary from the rows just created."""
    period_counts: Counter[str] = Counter(row["source_period"] for row in verification_rows)
    lifecycle_counts: Counter[str] = Counter(row["lifecycle_review_status"] for row in verification_rows)
    commencement_counts: Counter[str] = Counter(row["commencement_type"] for row in verification_rows)
    multiple_rows: list[Row] = [
        row for row in verification_rows
        if row["lifecycle_review_status"] == "MULTIPLE_LIFECYCLE_RECORDS"
    ]
    special_rows: list[Row] = [  # pyright: ignore[reportUnusedVariable]
        row for row in verification_rows
        if row["candidate_id"] in SPECIAL_EVENT_CANDIDATE_IDS
    ]
    commencement_rows: list[list[object]] = [
        [label, count]
        for label, count in sorted(commencement_counts.items(), key=lambda item: (-item[1], item[0]))
    ]

    summary = f"""# Detailed Event Verification Register Summary

## Purpose

This register contains the 310 candidates carried forward for authoritative event verification.

It is not the final dissertation sample. No listing, ticker, Day 0, or market-data check has been completed, and no final eligibility decision has been made.

## Population

Total rows: {len(verification_rows)}.

Count by source period:

{markdown_table(["Source period", "Candidates"], ordered_count_rows(period_counts, PERIOD_ORDER))}

Count by lifecycle review status:

{markdown_table(["Lifecycle review status", "Candidates"], ordered_count_rows(lifecycle_counts, LIFECYCLE_ORDER))}

Count by commencement type:

{markdown_table(["Commencement type", "Candidates"], commencement_rows)}

## Multiple-Lifecycle Cases

{len(multiple_rows)} candidates have lifecycle status MULTIPLE_LIFECYCLE_RECORDS.

{markdown_table(
    ["Candidate ID", "Offeree"],
    [[row["candidate_id"], row["offeree"]] for row in multiple_rows],
)}

Their multiple-bidder review status remains NOT_STARTED.

## Special Event-Type Review

- CAND0280 Holders Technology plc
- CAND0304 Gama Aviation plc

Both candidates are retained with special_event_type_review = YES. No eligibility decision has been made.

## Verification Status

No listing verification has started. No historical ticker verification has started. No Day 0 verification has started. No market-data check has started. No final eligibility decision has been made.

Every verification status is NOT_STARTED. Every evidence field is blank. Every final_eligibility_status value is NOT_DECIDED.

Input files remained unchanged: {"yes" if checksums_match else "NO"}.

## Next Step

A small pilot batch will be selected from this register for authoritative manual verification before the process is scaled to the remaining candidates.
"""
    SUMMARY_PATH.write_text(summary, encoding="utf-8")


def main() -> None:
    """Create the empty verification register only when the row rules are met."""
    checksum_before = checksums_for_inputs()
    screening_rows = read_screening_register()
    verification_rows: list[Row] = [
        build_verification_row(row)
        for row in screening_rows
        if row["preliminary_screening_status"] == "CARRY_FORWARD"
    ]
    validation_errors = validate_register(screening_rows, verification_rows)
    if validation_errors:
        print("ERROR: verification-register validation failed.")
        for error in validation_errors:
            print(f"ERROR: {error}")
        sys.exit(1)

    checksum_after_reading = checksums_for_inputs()
    if checksum_before != checksum_after_reading:
        print("ERROR: an input file checksum changed while the screening register was being read.")
        sys.exit(1)

    write_register(verification_rows)
    checksum_after_writing = checksums_for_inputs()
    checksums_match = checksum_before == checksum_after_writing
    if not checksums_match:
        print("ERROR: an input file checksum changed while the verification register was written.")
        sys.exit(1)

    write_summary(verification_rows, checksums_match)
    print(f"Verification rows: {len(verification_rows)}")
    print(f"Register CSV: {REGISTER_CSV}")
    print(f"Summary: {SUMMARY_PATH}")
    print("Input checksums matched.")


if __name__ == "__main__":
    main()
