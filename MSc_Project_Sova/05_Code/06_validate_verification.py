#!/usr/bin/env python3
"""Mechanical integrity checks for the event-verification register.

This script does not decide analytical Day 0. It checks row identity, status
counts, and, when a before-image is supplied, which rows and protected fields
changed.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

DEFAULT_REGISTER = (
    Path(__file__).resolve().parents[1]
    / "04_Clean_Data"
    / "Takeover_Event_Verification"
    / "detailed_event_verification_register.csv"
)

RAW_FIELDS = [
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
    "secondary_evidence_source",
    "secondary_evidence_url",
    "secondary_evidence_notes",
    "market_data_status",
    "pre_event_history_status",
    "feature_constructability_status",
    "overlap_duplicate_status",
    "final_eligibility_status",
    "final_exclusion_reason",
]

# One register row from csv.DictReader.
Row = dict[str, str]


def read_register(path: Path) -> list[Row]:
    with path.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    return rows


def validate_register(rows: list[Row], raw_bytes: bytes | None = None) -> list[str]:
    errors: list[str] = []
    ids = [row["candidate_id"] for row in rows]
    if len(rows) != 310:
        errors.append(f"row count is {len(rows)}, expected 310")
    if len(set(ids)) != 310:
        errors.append(f"unique candidate IDs are {len(set(ids))}, expected 310")
    duplicates = [cid for cid, count in Counter(ids).items() if count > 1]
    if duplicates:
        errors.append(f"duplicated candidate IDs: {duplicates}")
    market_counts = Counter(row["market_data_status"] for row in rows)
    if market_counts != Counter({"NOT_STARTED": 310}):
        errors.append(f"market-data status is not all NOT_STARTED: {dict(market_counts)}")
    eligibility_counts = Counter(row["final_eligibility_status"] for row in rows)
    if eligibility_counts != Counter({"NOT_DECIDED": 310}):
        errors.append(f"final eligibility is not all NOT_DECIDED: {dict(eligibility_counts)}")
    exclusion_counts = Counter(row["final_exclusion_reason"] for row in rows)
    if exclusion_counts != Counter({"": 310}):
        errors.append(f"final exclusion reason is not blank for every row: {dict(exclusion_counts)}")
    if raw_bytes is not None:
        if b"\r\n" in raw_bytes or b"\r" in raw_bytes:
            errors.append("register contains CR characters")
    return errors


def compare_registers(
    before_rows: list[Row], after_rows: list[Row], allowed_ids: set[str]
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    before_by_id = {row["candidate_id"]: row for row in before_rows}
    after_by_id = {row["candidate_id"]: row for row in after_rows}
    if set(before_by_id) != set(after_by_id):
        errors.append("candidate ID set changed")
    changed: list[str] = []
    for cid in before_by_id:
        if before_by_id[cid] != after_by_id[cid]:
            changed.append(cid)
            if cid not in allowed_ids:
                errors.append(f"row outside the allowed set changed: {cid}")
            for field in RAW_FIELDS:
                if before_by_id[cid][field] != after_by_id[cid][field]:
                    errors.append(f"protected field changed on {cid}: {field}")
    missing = sorted(set(allowed_ids) - set(changed))
    if missing:
        errors.append(f"allowed rows that did not change: {missing}")
    return errors, changed


def report_listing_gaps(rows: list[Row]) -> None:
    """Report listing and ticker completeness. This does not decide Day 0 or eligibility."""
    verified = [row for row in rows if row["verification_overall_status"] == "VERIFIED"]
    missing_market = [
        row["candidate_id"] for row in verified if not row["verified_market"].strip()
    ]
    london_markers = ("AIM", "Main Market", "Official List")
    missing_ticker: list[str] = []
    no_traded_line: list[str] = []
    for row in verified:
        market = row["verified_market"]
        ticker = row["historical_ticker"].strip()
        if market.startswith("Not admitted"):
            no_traded_line.append(f"{row['candidate_id']}:{ticker or 'none'}")
        elif any(marker in market for marker in london_markers) and ticker in ("", "none"):
            missing_ticker.append(row["candidate_id"])
    review = [row for row in rows if row["verification_overall_status"] == "REVIEW_REQUIRED"]
    review_listing = Counter(row["uk_listing_status"] or "(blank)" for row in review)
    print(f"verified_missing_market {len(missing_market)} {','.join(missing_market)}")
    print(f"verified_listed_missing_ticker {len(missing_ticker)} {','.join(missing_ticker)}")
    print(f"verified_no_traded_line {len(no_traded_line)} {','.join(no_traded_line)}")
    print(f"review_listing_status {dict(review_listing)}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", type=Path, default=DEFAULT_REGISTER)
    parser.add_argument("--before", type=Path, help="CSV image from before this run")
    parser.add_argument(
        "--allowed",
        help="Comma-separated candidate IDs that this run was allowed to change",
    )
    args = parser.parse_args(argv)
    raw_bytes: bytes = args.register.read_bytes()
    rows = read_register(args.register)
    errors = validate_register(rows, raw_bytes)
    changed: list[str] = []
    if args.before:
        if not args.allowed:
            errors.append("--allowed is required when --before is set")
        else:
            allowed: set[str] = {item.strip() for item in args.allowed.split(",") if item.strip()}
            before_rows = read_register(args.before)
            compare_errors, changed = compare_registers(before_rows, rows, allowed)
            errors.extend(compare_errors)
    status_counts: Counter[str] = Counter(row["verification_overall_status"] for row in rows)
    print(f"rows {len(rows)}")
    print(f"unique {len({row['candidate_id'] for row in rows})}")
    print(f"status {dict(status_counts)}")
    print(f"market {dict(Counter(row['market_data_status'] for row in rows))}")
    print(f"eligibility {dict(Counter(row['final_eligibility_status'] for row in rows))}")
    if changed:
        print("changed " + ",".join(changed))
    report_listing_gaps(rows)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
