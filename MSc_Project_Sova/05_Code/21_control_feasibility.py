#!/usr/bin/env python3
"""Feasibility of earlier same-company windows for the 177 modelled events.

Counts technically possible control anchors. It does not choose a control
date, fit a model, or edit prices, events, or eligibility.
"""

from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import cast

# One CSV row as read by csv.DictReader.
Row = dict[str, str]
# One output row: text fields plus integer window counts.
OutputRow = dict[str, str | int]

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "06_Results" / "Exploratory_Model_01" / "exploratory_input_manifest.csv"
QUALITY = ROOT / "04_Clean_Data" / "Market_Data" / "Quality_Audit" / "market_data_quality_register.csv"
REGISTER = ROOT / "04_Clean_Data" / "Takeover_Event_Verification" / "detailed_event_verification_register.csv"
OUT_DIR = ROOT / "06_Results" / "Matched_Controls_Design"
OUT_CSV = OUT_DIR / "matched_control_feasibility.csv"

# Same block the exploratory price model required before Day 0.
PRIOR_SESSIONS = 171
SEPARATIONS = (30, 60, 90)
OHLC_TOLERANCE = 0.005
SCALE_RATIO = 5.0

# England and Wales bank holidays. 2018-2026 match the exploratory script.
# 2015-2017 are included so an earlier Christmas is not treated as a missing session.
UK_HOLIDAYS = {
    "2015-01-01", "2015-04-03", "2015-04-06", "2015-05-04", "2015-05-25",
    "2015-08-31", "2015-12-25", "2015-12-28",
    "2016-01-01", "2016-03-25", "2016-03-28", "2016-05-02", "2016-05-30",
    "2016-08-29", "2016-12-26", "2016-12-27",
    "2017-01-02", "2017-04-14", "2017-04-17", "2017-05-01", "2017-05-29",
    "2017-08-28", "2017-12-25", "2017-12-26",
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


def read_dicts(path: Path) -> list[Row]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def parse_iso(value: str) -> date | None:
    try:
        return datetime.strptime((value or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def to_float(value: str) -> float | None:
    text = (value or "").strip().replace(",", "")
    if text.lower() in {"", "-", "n/a", "na", "null", "none"}:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def is_london_session(day: date) -> bool:
    return day.weekday() < 5 and day.isoformat() not in UK_HOLIDAYS


def ohlc_ok(row: Row) -> bool:
    high = to_float(row.get("High", ""))
    low = to_float(row.get("Low", ""))
    open_ = to_float(row.get("Open", ""))
    close = to_float(row.get("Close", ""))
    if None in (high, low, open_, close) or min(cast(float, high), cast(float, low), cast(float, open_), cast(float, close)) <= 0:
        return False
    if cast(float, high) + OHLC_TOLERANCE < cast(float, low):
        return False
    return all(cast(float, low) - OHLC_TOLERANCE <= probe <= cast(float, high) + OHLC_TOLERANCE for probe in cast(tuple[float, float], (open_, close)))


def volume_ok(row: Row) -> bool:
    volume = to_float(row.get("Volume", ""))
    return volume is not None and volume > 0


def load_prices(path: Path) -> dict[date, Row]:
    grouped: dict[date, list[Row]] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            item_day = parse_iso(row.get("Date", ""))
            if item_day is None:
                continue
            grouped.setdefault(item_day, []).append(row)
    cleaned: dict[date, Row] = {}
    for item_day, rows in grouped.items():
        if len(rows) > 1:
            signatures = {
                (row.get("Open"), row.get("High"), row.get("Low"), row.get("Close"), row.get("Volume"))
                for row in rows
            }
            if len(signatures) > 1:
                continue
        cleaned[item_day] = rows[0]
    return cleaned


def london_calendar(start: date, end: date) -> list[date]:
    days: list[date] = []
    cursor = start
    while cursor <= end:
        if is_london_session(cursor):
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = [row for row in read_dicts(MANIFEST) if row.get("price_model_included") == "YES"]
    if len(manifest) != 177 or len({row["candidate_id"] for row in manifest}) != 177:
        raise SystemExit(f"Expected 177 unique modelled events, found {len(manifest)}.")
    quality = {row["candidate_id"]: row for row in read_dicts(QUALITY)}
    register = read_dicts(REGISTER)
    by_isin: dict[str, list[Row]] = {}
    by_ticker: dict[str, list[Row]] = {}
    for row in register:
        isin = (row.get("isin") or "").strip().upper()
        if isin:
            by_isin.setdefault(isin, []).append(row)
        ticker = (row.get("historical_ticker") or "").strip().upper()
        if ticker and ticker != "NONE":
            by_ticker.setdefault(ticker, []).append(row)

    calendar = london_calendar(date(2015, 1, 1), date(2026, 12, 31))
    index_of: dict[date | None, int] = {item: position for position, item in enumerate(calendar)}
    rows_out: list[OutputRow] = []

    for event in manifest:
        candidate_id = event["candidate_id"]
        day0 = parse_iso(event["verified_day0"])
        source = quality.get(candidate_id, {}).get("processed_source_path", "")
        path = ROOT / source if source else None
        prices: dict[date, Row] = load_prices(path) if path and path.exists() else {}
        usable = {item: row for item, row in prices.items() if item < day0 and ohlc_ok(row)}  # pyright: ignore[reportOperatorIssue]
        usable_dates = sorted(usable)
        day0_index = index_of.get(day0)
        reason = ""
        if day0 is None or day0_index is None:
            reason = "Verified Day 0 is not on the London session calendar used here."
        elif not usable_dates:
            reason = "No usable pre-Day-0 price session is in the saved file."

        # prefix[k] counts usable sessions among the first k London sessions.
        prefix: list[int] = [0]
        for item in calendar:
            prefix.append(prefix[-1] + (1 if item in usable else 0))

        def scale_break(window_days: list[date]) -> bool:
            closes = [to_float(usable[item]["Close"]) for item in window_days]
            for left, right in zip(closes, closes[1:]):
                if left in (None, 0) or right in (None, 0):
                    return True
                ratio = right / left
                if ratio >= SCALE_RATIO or ratio <= 1 / SCALE_RATIO:
                    return True
            return False

        valid_indexes: list[int] = []
        volume_indexes: list[int] = []
        if day0_index is not None:
            for anchor_index in range(PRIOR_SESSIONS, day0_index):
                start = anchor_index - PRIOR_SESSIONS
                if prefix[anchor_index] - prefix[start] != PRIOR_SESSIONS:
                    continue
                window_days = calendar[start:anchor_index]
                if scale_break(window_days):
                    continue
                valid_indexes.append(anchor_index)
                if all(volume_ok(usable[item]) for item in window_days):
                    volume_indexes.append(anchor_index)

        def at_least(distance: int, indexes: list[int]) -> list[int]:
            if day0_index is None:
                return []
            return [item for item in indexes if day0_index - item >= distance]

        sep_counts = {distance: len(at_least(distance, valid_indexes)) for distance in SEPARATIONS}
        volume_sep = {distance: len(at_least(distance, volume_indexes)) for distance in SEPARATIONS}

        own_isin = ""
        for row in register:
            if row["candidate_id"] == candidate_id:
                own_isin = (row.get("isin") or "").strip().upper()
                break
        others: list[tuple[str, date, str]] = []
        if own_isin:
            for row in by_isin.get(own_isin, []):
                if row["candidate_id"] == candidate_id:
                    continue
                other_day = parse_iso(row.get("verified_day0", ""))
                if other_day is None:
                    continue
                others.append((row["candidate_id"], other_day, row.get("offeree", "")))
        others.sort(key=lambda item: item[1])
        prior_others = [item for item in others if item[1] < day0] if day0 else []
        later_others = [item for item in others if day0 and item[1] > day0]

        def window_contains_known(anchor_index: int) -> bool:
            start = calendar[anchor_index - PRIOR_SESSIONS]
            end = calendar[anchor_index - 1]
            return any(start <= other_day <= end for _, other_day, _ in prior_others)

        contaminated = [item for item in valid_indexes if window_contains_known(item)]
        ticker = (event.get("historical_tidm") or "").strip().upper()
        ticker_others: list[str] = []
        for row in by_ticker.get(ticker, []):
            if row["candidate_id"] == candidate_id:
                continue
            other_isin = (row.get("isin") or "").strip().upper()
            if own_isin and other_isin and other_isin != own_isin:
                ticker_others.append(row["candidate_id"])

        if valid_indexes and not reason:
            no_window_reason = ""
        elif not reason:
            no_window_reason = (
                "No earlier London date has the 171 preceding sessions required by the existing "
                "lag, warm-up, training, reference and evaluation structure."
            )
        else:
            no_window_reason = reason

        if not own_isin:
            overlap = "ISIN_ABSENT_SO_OTHER_EPISODES_CANNOT_BE_LINKED"
        elif contaminated and len(contaminated) == len(valid_indexes) and valid_indexes:
            overlap = "EVERY_TECHNICAL_WINDOW_CONTAINS_ANOTHER_KNOWN_DAY0"
        elif contaminated:
            overlap = "SOME_TECHNICAL_WINDOWS_CONTAIN_ANOTHER_KNOWN_DAY0"
        elif prior_others:
            overlap = "OTHER_KNOWN_DAY0_IN_EARLIER_HISTORY_OUTSIDE_COMPLETE_WINDOWS"
        elif later_others:
            overlap = "OTHER_KNOWN_EPISODE_IS_AFTER_THIS_DAY0"
        else:
            overlap = "NO_OTHER_EPISODE_WITH_THIS_ISIN"

        uncertainty = "OTHER_COMPANY_NEWS_NOT_CHECKED"
        if ticker_others:
            uncertainty += "; TICKER_ALSO_APPEARS_ON_A_DIFFERENT_ISIN"

        nearest = calendar[max(valid_indexes)] if valid_indexes else None
        furthest = calendar[min(valid_indexes)] if valid_indexes else None
        rows_out.append({
            "candidate_id": candidate_id,
            "company": event["company"],
            "verified_day0": event["verified_day0"],
            "historical_tidm": event.get("historical_tidm", ""),
            "market": event.get("market", ""),
            "earliest_usable_date": usable_dates[0].isoformat() if usable_dates else "",
            "latest_usable_date_before_day0": usable_dates[-1].isoformat() if usable_dates else "",
            "usable_pre_day0_sessions": len(usable_dates),
            "potential_control_window_count": len(valid_indexes),
            "windows_with_positive_volume": len(volume_indexes),
            "feasible_separation_30": "YES" if sep_counts[30] else "NO",
            "feasible_separation_60": "YES" if sep_counts[60] else "NO",
            "feasible_separation_90": "YES" if sep_counts[90] else "NO",
            "window_count_separation_30": sep_counts[30],
            "window_count_separation_60": sep_counts[60],
            "window_count_separation_90": sep_counts[90],
            "volume_window_count_separation_30": volume_sep[30],
            "volume_window_count_separation_60": volume_sep[60],
            "volume_window_count_separation_90": volume_sep[90],
            "nearest_possible_anchor": nearest.isoformat() if nearest else "",
            "furthest_possible_anchor": furthest.isoformat() if furthest else "",
            "nearest_anchor_sessions_before_day0": (cast(int, day0_index) - max(valid_indexes)) if valid_indexes else "",
            "furthest_anchor_sessions_before_day0": (cast(int, day0_index) - min(valid_indexes)) if valid_indexes else "",
            "known_takeover_overlap": overlap,
            "other_known_episode_ids": " ".join(item[0] for item in others),
            "other_known_day0_dates": " ".join(item[1].isoformat() for item in others),
            "technical_windows_containing_known_day0": len(contaminated),
            "remaining_uncertainty": uncertainty,
            "verified_non_event": "NO",
            "no_window_reason": no_window_reason,
        })

    fieldnames = list(rows_out[0].keys())
    with OUT_CSV.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows_out)

    any_window = sum(cast(int, row["potential_control_window_count"]) > 0 for row in rows_out)
    print(f"events {len(rows_out)}")
    print(f"any_technical_window {any_window}")
    print(f"none {len(rows_out) - any_window}")
    for distance in SEPARATIONS:
        key = f"feasible_separation_{distance}"
        print(f"separation_{distance} {sum(row[key] == 'YES' for row in rows_out)}")
    print(f"all_windows_contaminated {sum(row['known_takeover_overlap'] == 'EVERY_TECHNICAL_WINDOW_CONTAINS_ANOTHER_KNOWN_DAY0' for row in rows_out)}")
    print(f"some_windows_contaminated {sum(row['known_takeover_overlap'] == 'SOME_TECHNICAL_WINDOWS_CONTAIN_ANOTHER_KNOWN_DAY0' for row in rows_out)}")
    print(f"wrote {OUT_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
