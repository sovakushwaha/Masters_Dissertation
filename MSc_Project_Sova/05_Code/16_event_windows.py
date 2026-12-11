#!/usr/bin/env python3
"""Event-window readiness for the 289 provisional London cases.

This script only reads local price files and the existing quality-audit
register. It does not download prices, scrape websites, edit source files,
or decide final eligibility.

A usable pre-announcement window is the 150 London sessions immediately
before verified Day 0: 120 training sessions, then 20 reference sessions,
then the final 10 sessions. Older rows do not fill a gap next to Day 0.

The session calendar is the England and Wales bank-holiday list already
used in the collection and QC scripts. It is not an official London Stock
Exchange calendar. One to four missing sessions are therefore left as
review, because they may be a calendar difference. Five or more missing
sessions are treated as an incomplete window.
"""

from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from pathlib import Path

# One CSV row as read by csv.DictReader.
Row = dict[str, str]
# One output row: text fields plus integer session counts.
OutputRow = dict[str, str | int]

ROOT = Path(__file__).resolve().parents[1]
QUEUE_PATH = ROOT / "04_Clean_Data" / "Market_Data_Eligibility" / "provisional_london_market_data_queue.csv"
QC_REGISTER = ROOT / "04_Clean_Data" / "Market_Data" / "Quality_Audit" / "market_data_quality_register.csv"
OUT_PATH = ROOT / "04_Clean_Data" / "Market_Data" / "Quality_Audit" / "event_window_readiness.csv"

TRAINING = 120
REFERENCE = 20
EVENT = 10
REQUIRED = TRAINING + REFERENCE + EVENT
WARMUP = 20
REVIEW_GAP = 4

# Copied from 05_Code/15_market_quality.py. Not an LSE calendar file.
UK_HOLIDAYS = {
    "2018-01-01", "2018-03-30", "2018-04-02", "2018-05-07", "2018-05-28",
    "2018-08-27", "2018-12-25", "2018-12-26",
    "2019-01-01", "2019-04-19", "2019-04-22", "2019-05-06", "2019-05-27",
    "2019-08-26", "2019-12-25", "2019-12-26",
    "2020-01-01", "2020-04-10", "2020-04-13", "2020-05-08", "2020-05-25",
    "2020-08-31", "2020-12-25", "2020-12-28",
    "2021-01-01", "2021-04-02", "2021-04-05", "2021-05-03", "2021-05-31",
    "2021-08-30", "2021-12-27", "2021-12-28",
    "2022-01-03", "2022-04-15", "2022-04-18", "2022-05-02", "2022-06-02",
    "2022-06-03", "2022-08-29", "2022-09-19", "2022-12-26", "2022-12-27",
    "2023-01-02", "2023-04-07", "2023-04-10", "2023-05-01", "2023-05-08",
    "2023-05-29", "2023-08-28", "2023-12-25", "2023-12-26",
    "2024-01-01", "2024-03-29", "2024-04-01", "2024-05-06", "2024-05-27",
    "2024-08-26", "2024-12-25", "2024-12-26",
    "2025-01-01", "2025-04-18", "2025-04-21", "2025-05-05", "2025-05-26",
    "2025-08-25", "2025-12-25", "2025-12-26",
    "2026-01-01", "2026-04-03", "2026-04-06", "2026-05-04", "2026-05-25",
    "2026-08-31", "2026-12-25", "2026-12-28",
}

FIELDS = [
    "candidate_id", "offeree", "historical_tidm", "verified_market",
    "market_classification", "verified_day0", "previous_internal_qc_status",
    "previous_history_category", "processed_source_path", "calendar_basis",
    "day0_is_expected_london_session", "day0_row_present",
    "last_trading_date_before_day0", "expected_sessions_between_last_and_day0",
    "usable_pre_day0_sessions", "required_block_start", "required_block_end",
    "final_10_present", "final_10_missing", "reference_20_present",
    "reference_20_missing", "training_120_present", "training_120_missing",
    "required_150_present", "required_150_missing",
    "longest_consecutive_missing_in_required_block", "window_interrupted",
    "warmup_sessions_before_required_block", "feature_warmup_available",
    "duplicate_pre_day0_dates", "window_status", "window_notes",
]


def read_dicts(path: Path) -> list[Row]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def parse_iso(value: str) -> date | None:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def to_float(value: str) -> float | None:
    text = (value or "").strip().replace(",", "")
    if text in {"", "-", "n/a", "na", "null", "none"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def is_closed(day: date) -> bool:
    return day.weekday() >= 5 or day.isoformat() in UK_HOLIDAYS


def sessions_before(day0: date, count: int) -> list[date]:
    found: list[date] = []
    cursor = day0 - timedelta(days=1)
    while len(found) < count and cursor.year >= 2015:
        if not is_closed(cursor):
            found.append(cursor)
        cursor -= timedelta(days=1)
    found.reverse()
    return found


def load_rows(path: Path) -> list[Row]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def blank_window(row: Row, qc: Row, status: str, note: str) -> OutputRow:
    record: OutputRow = {field: "" for field in FIELDS}
    record.update({
        "candidate_id": row["candidate_id"],
        "offeree": row["offeree"],
        "historical_tidm": row["historical_ticker"],
        "verified_market": row["verified_market"],
        "market_classification": row["market_classification"],
        "verified_day0": row["verified_day0"],
        "previous_internal_qc_status": qc.get("internal_qc_status", ""),
        "previous_history_category": qc.get("history_category", ""),
        "processed_source_path": qc.get("processed_source_path", ""),
        "calendar_basis": "ENGLAND_AND_WALES_BANK_HOLIDAYS_NOT_OFFICIAL_LSE",
        "usable_pre_day0_sessions": "0" if status == "NO_DATA" else "",
        "window_status": status,
        "window_notes": note,
    })
    return record


def main() -> None:
    queue = read_dicts(QUEUE_PATH)
    qc_rows = {row["candidate_id"]: row for row in read_dicts(QC_REGISTER)}
    if len(queue) != 289 or len({row["candidate_id"] for row in queue}) != 289:
        raise SystemExit(f"Queue is not the expected 289 unique IDs: {len(queue)}")
    output: list[OutputRow] = []
    for row in queue:
        candidate_id = row["candidate_id"]
        qc = qc_rows.get(candidate_id, {})
        if qc.get("verified_day0") and qc["verified_day0"] != row["verified_day0"]:
            raise SystemExit(f"{candidate_id} Day 0 differs between queue and QC register")
        path_text = qc.get("processed_source_path", "")
        path = ROOT / path_text if path_text else None
        if path is None or not path.is_file():
            output.append(blank_window(
                row, qc, "NO_DATA",
                "No selected price file is recorded for this candidate.",
            ))
            continue
        day0 = parse_iso(row["verified_day0"])
        if day0 is None:
            output.append(blank_window(row, qc, "WINDOW_REVIEW_REQUIRED", "Verified Day 0 could not be parsed."))
            continue
        try:
            prices = load_rows(path)
        except (OSError, csv.Error) as exc:
            output.append(blank_window(
                row, qc, "WINDOW_REVIEW_REQUIRED",
                f"The price file could not be read: {exc}",
            ))
            continue

        usable: list[date] = []
        day0_present = False
        seen: set[date] = set()
        duplicates = 0
        for item in prices:
            item_day = parse_iso(item.get("Date", ""))
            close = to_float(item.get("Close", ""))
            if item_day == day0 and close is not None and close > 0:
                day0_present = True
            if item_day is None or item_day >= day0 or item_day.weekday() >= 5:
                continue
            if close is None or close <= 0:
                continue
            if item_day in seen:
                duplicates += 1
                continue
            seen.add(item_day)
            usable.append(item_day)
        usable.sort()
        if not usable:
            output.append(blank_window(
                row, qc, "NO_DATA",
                "The price file has no positive weekday close strictly before Day 0.",
            ))
            continue

        expected = sessions_before(day0, REQUIRED)
        if len(expected) < REQUIRED:
            output.append(blank_window(
                row, qc, "WINDOW_REVIEW_REQUIRED",
                "The 150 sessions before Day 0 could not be built from the calendar.",
            ))
            continue
        training = expected[:TRAINING]
        reference = expected[TRAINING:TRAINING + REFERENCE]
        final = expected[TRAINING + REFERENCE:]
        present = set(usable)

        def missing(block: list[date]) -> int:
            return sum(day not in present for day in block)

        final_missing = missing(final)
        reference_missing = missing(reference)
        training_missing = missing(training)
        required_missing = final_missing + reference_missing + training_missing
        last = usable[-1]
        between = 0
        cursor = last + timedelta(days=1)
        while cursor < day0:
            if not is_closed(cursor):
                between += 1
            cursor += timedelta(days=1)
        longest = 0
        run = 0
        for day in expected:
            if day not in present:
                run += 1
                longest = max(longest, run)
            else:
                run = 0
        warmup = sum(day < expected[0] for day in usable)
        interrupted = "YES" if longest >= 5 or between >= 5 else "NO"
        day0_session = "NO" if is_closed(day0) else "YES"
        if between >= 5 or required_missing >= 5:
            status = "WINDOW_INCOMPLETE"
        elif between >= 1 or required_missing >= 1 or day0_session == "NO":
            status = "WINDOW_REVIEW_REQUIRED"
        else:
            status = "WINDOW_COMPLETE"
        if between >= 5:
            note = (
                f"The last pre-Day-0 row is {last.isoformat()}, "
                f"{between} expected London sessions before Day 0. "
                "Those missing sessions are the pre-announcement window. "
                "Earlier rows are not counted as a substitute."
            )
        elif required_missing:
            note = (
                f"{required_missing} of the 150 expected sessions immediately "
                f"before Day 0 are absent (final 10 missing {final_missing}, "
                f"reference 20 missing {reference_missing}, training 120 missing {training_missing})."
            )
        elif day0_session == "NO":
            note = "The 150 pre-Day-0 sessions are present, but Day 0 itself is not a session on this calendar."
        else:
            note = (
                "The 150 expected sessions immediately before Day 0 are present on this calendar. "
                + (
                    "The Day 0 row itself is absent. That does not remove the pre-Day-0 window."
                    if not day0_present else
                    "A Day 0 row is also present and is excluded from the pre-event count."
                )
            )
        if duplicates:
            note += f" Duplicate pre-Day-0 dates ignored: {duplicates}."
        output.append({
            "candidate_id": row["candidate_id"],
            "offeree": row["offeree"],
            "historical_tidm": row["historical_ticker"],
            "verified_market": row["verified_market"],
            "market_classification": row["market_classification"],
            "verified_day0": row["verified_day0"],
            "previous_internal_qc_status": qc.get("internal_qc_status", ""),
            "previous_history_category": qc.get("history_category", ""),
            "processed_source_path": path_text,
            "calendar_basis": "ENGLAND_AND_WALES_BANK_HOLIDAYS_NOT_OFFICIAL_LSE",
            "day0_is_expected_london_session": day0_session,
            "day0_row_present": "YES" if day0_present else "NO",
            "last_trading_date_before_day0": last.isoformat(),
            "expected_sessions_between_last_and_day0": between,
            "usable_pre_day0_sessions": len(usable),
            "required_block_start": expected[0].isoformat(),
            "required_block_end": expected[-1].isoformat(),
            "final_10_present": EVENT - final_missing,
            "final_10_missing": final_missing,
            "reference_20_present": REFERENCE - reference_missing,
            "reference_20_missing": reference_missing,
            "training_120_present": TRAINING - training_missing,
            "training_120_missing": training_missing,
            "required_150_present": REQUIRED - required_missing,
            "required_150_missing": required_missing,
            "longest_consecutive_missing_in_required_block": longest,
            "window_interrupted": interrupted,
            "warmup_sessions_before_required_block": warmup,
            "feature_warmup_available": "YES" if warmup >= WARMUP else "NO",
            "duplicate_pre_day0_dates": duplicates,
            "window_status": status,
            "window_notes": note,
        })

    from collections import Counter
    counts: Counter[str | int] = Counter(row["window_status"] for row in output)
    with OUT_PATH.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(output)
    print("rows", len(output), "unique", len({row["candidate_id"] for row in output}))
    print(dict(counts))
    long: list[OutputRow] = [row for row in output if row["previous_history_category"] == "HISTORY_200_PLUS"]
    print("of 264 long histories", dict(Counter(row["window_status"] for row in long)))
    print("passes", dict(Counter(
        row["window_status"] for row in output if row["previous_internal_qc_status"] == "PASS_INTERNAL_QC"
    )))


if __name__ == "__main__":
    main()
