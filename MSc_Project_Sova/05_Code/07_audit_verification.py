#!/usr/bin/env python3
"""Read-only consistency checks for the event-verification register.

This script does not edit the register, assign Day 0, decide market scope,
or decide final eligibility. It prints deterministic findings only.
"""

from __future__ import annotations

import csv
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

DEFAULT_REGISTER = (
    Path(__file__).resolve().parents[1]
    / "04_Clean_Data"
    / "Takeover_Event_Verification"
    / "detailed_event_verification_register.csv"
)

LATER = [
    "market_data_status",
    "pre_event_history_status",
    "feature_constructability_status",
    "overlap_duplicate_status",
    "final_eligibility_status",
    "final_exclusion_reason",
]


def main(argv: list[str] | None = None) -> int:
    path = Path(argv[1]) if argv and len(argv) > 1 else DEFAULT_REGISTER
    with path.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    findings: list[str] = []
    ids = [row["candidate_id"] for row in rows]
    if len(rows) != 310 or len(set(ids)) != 310:
        findings.append(f"identity: rows {len(rows)}, unique {len(set(ids))}")
    status: Counter[str] = Counter(row["verification_overall_status"] for row in rows)
    print("status", dict(status))
    for field in LATER:
        print(field, dict(Counter(row[field] for row in rows)))
    for row in rows:
        if row["verification_overall_status"] != "VERIFIED":
            continue
        if not row["verified_day0"].strip() or row["day0_status"] != "VERIFIED":
            findings.append(f"{row['candidate_id']}: verified row without a verified Day 0")
        if not row["verified_market"].strip():
            findings.append(f"{row['candidate_id']}: verified row without a market")
        if not row["historical_ticker"].strip():
            findings.append(f"{row['candidate_id']}: verified row without a ticker")
        if not row["announcement_type"].strip():
            findings.append(f"{row['candidate_id']}: verified row without an announcement type")
        if row["multiple_bidder_review_status"] in ("", "NOT_STARTED"):
            findings.append(f"{row['candidate_id']}: multiple-bidder status not completed")
        market = row["verified_market"]
        ticker = row["historical_ticker"].strip()
        if market.startswith("Not admitted") and ticker.lower() != "none":
            findings.append(f"{row['candidate_id']}: not-admitted market with ticker {ticker!r}")
        if ticker.lower() == "none" and not (
            market.startswith("Not admitted") or "no London" in market or "Frankfurt" in market
        ):
            findings.append(f"{row['candidate_id']}: ticker none with market {market}")
        if ticker.endswith(".L") or ".L" in ticker:
            findings.append(f"{row['candidate_id']}: vendor suffix in ticker {ticker}")
        day = row["verified_day0"].strip()
        if day and datetime.strptime(day, "%Y-%m-%d").weekday() >= 5:
            findings.append(f"{row['candidate_id']}: Day 0 {day} falls on a weekend")
    repeated: defaultdict[str, list[str]] = defaultdict(list)
    for row in rows:
        name = row["offeree"].strip().lower()
        repeated[name].append(row["candidate_id"])
    repeats: dict[str, list[str]] = {name: ids_ for name, ids_ in repeated.items() if len(ids_) > 1}
    print("repeated_offeree", dict(repeats))
    print("review_rows")
    for row in rows:
        if row["verification_overall_status"] == "REVIEW_REQUIRED":
            print(
                row["candidate_id"],
                row["uk_listing_status"],
                row["day0_status"],
                row["verified_day0"] or "(blank)",
                row["verified_market"],
            )
    odd_isin: list[str] = [
        row["candidate_id"]
        for row in rows
        if row["isin"].strip() and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", row["isin"].strip())
    ]
    print("nonstandard_source_isin", odd_isin)
    if findings:
        print("FINDINGS")
        for item in findings:
            print(item)
        return 1
    print("FINDINGS none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
