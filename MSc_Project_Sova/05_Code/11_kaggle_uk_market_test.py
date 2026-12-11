#!/usr/bin/env python3
"""Pilot 05: test the local Kaggle UK 2020-2025 file against the 12 Pilot 01 cases.

Reads the untouched download. Does not call Yahoo, Stooq, LiveCharts, or Kaggle.
Does not edit event registers or eligibility. Does not calculate features or tests.
"""

from __future__ import annotations

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "03_Raw_Data" / "Market_Data" / "Kaggle_UK_2020_2025"
COMBINED = RAW_DIR / "UK_All_Companies_Combined_2020_2025.csv"
MEMBERSHIP = ROOT / "04_Clean_Data" / "Market_Data" / "pilot_01_membership.csv"
OUT_DIR = ROOT / "04_Clean_Data" / "Market_Data" / "Pilot_05_Kaggle"
SUMMARY = OUT_DIR / "pilot_05_match_summary.csv"

OUT_OF_PERIOD = {"CAND0468", "CAND0471"}

# One row from csv.DictReader.
Row = dict[str, str]
# One output summary row: text fields plus the integer session count.
SummaryRow = dict[str, str | int]


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with COMBINED.open(newline="") as handle:
        reader = csv.DictReader(handle)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    by_ticker: dict[str, list[Row]] = {}
    for row in rows:
        by_ticker.setdefault(row["Ticker"], []).append(row)
    print(f"rows {len(rows)}")
    print(f"columns {fields}")
    print(f"tickers {sorted(by_ticker)}")
    for ticker, series in sorted(by_ticker.items()):
        dates = [row["Date"] for row in series]
        print(f"{ticker} n={len(series)} {min(dates)} {max(dates)} company={series[0]['Company']}")

    members = list(csv.DictReader(MEMBERSHIP.open(newline="")))
    summaries: list[SummaryRow] = []
    for member in members:
        candidate_id = member["candidate_id"]
        tidm = member["historical_tidm"]
        day0 = member["verified_day0"]
        # Exact ticker, then the same ticker with a Yahoo .L suffix. No stripped guess.
        exact = by_ticker.get(tidm, [])
        yahoo_style = by_ticker.get(f"{tidm}.L", [])
        chosen = exact or yahoo_style
        dataset_symbol = ""
        if exact:
            dataset_symbol = tidm
        elif yahoo_style:
            dataset_symbol = f"{tidm}.L"
        if chosen:
            name = chosen[0]["Company"]
            offeree = member["offeree"].lower()
            name_ok = name.lower() in offeree or offeree.split()[0] in name.lower()
            pre = [row for row in chosen if row["Date"] < day0 and row["Close"]]
            pre_dates = [row["Date"] for row in pre]
            status = "PASS" if name_ok and len(pre) >= 150 else "REVIEW_REQUIRED"
            if not name_ok:
                status = "REVIEW_REQUIRED"
            if candidate_id in OUT_OF_PERIOD and max(row["Date"] for row in chosen) < day0:
                status = "OUT_OF_DATASET_PERIOD"
            summaries.append({
                "candidate_id": candidate_id,
                "offeree": member["offeree"],
                "project_tidm": tidm,
                "dataset_symbol": dataset_symbol,
                "dataset_company": name,
                "match_status": "EXACT" if exact else "YAHOO_SUFFIX",
                "earliest_date": min(row["Date"] for row in chosen),
                "latest_before_day0": max(pre_dates) if pre_dates else "",
                "pre_day0_sessions": len(pre),
                "ohlcv": "YES",
                "qc_issue": "" if name_ok else "Dataset company name does not match the offeree.",
                "pilot_status": status,
            })
            if name_ok:
                out_path = OUT_DIR / f"{candidate_id}_{tidm.replace('/', '_')}_kaggle.csv"
                with out_path.open("w", newline="") as handle:
                    writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
                    writer.writeheader()
                    writer.writerows(sorted(chosen, key=lambda row: row["Date"]))
            continue
        if candidate_id in OUT_OF_PERIOD:
            status = "OUT_OF_DATASET_PERIOD"
            issue = (
                "Day 0 is after the dataset end date. "
                "The project TIDM is also absent from the five stored tickers."
            )
        else:
            status = "NOT_FOUND"
            issue = "Project TIDM is not one of the five tickers in the file."
        summaries.append({
            "candidate_id": candidate_id,
            "offeree": member["offeree"],
            "project_tidm": tidm,
            "dataset_symbol": "",
            "dataset_company": "",
            "match_status": "NOT_IN_FILE",
            "earliest_date": "",
            "latest_before_day0": "",
            "pre_day0_sessions": 0,
            "ohlcv": "NO",
            "qc_issue": issue,
            "pilot_status": status,
        })

    fieldnames = list(summaries[0].keys())
    with SUMMARY.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(summaries)
    print(f"summary {SUMMARY}")
    for row in summaries:
        print(row["candidate_id"], row["pilot_status"], row["dataset_symbol"] or "-", row["pre_day0_sessions"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
