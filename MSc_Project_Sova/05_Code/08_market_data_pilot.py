#!/usr/bin/env python3
"""Pilot 01 market-data retrieval.

Reads pilot membership from a CSV. Writes raw provider files once and does not
overwrite them. Writes processed QC files separately. Does not edit the
event-verification register, the queue, or eligibility fields.
"""

from __future__ import annotations

import csv
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pandas as pd
import yfinance as yf  # pyright: ignore[reportMissingTypeStubs]

# A symbol choice or QC summary: field name -> value (text, counts or a DataFrame).
Record = dict[str, Any]

ROOT = Path(__file__).resolve().parents[1]
MEMBERSHIP = ROOT / "04_Clean_Data" / "Market_Data" / "pilot_01_membership.csv"
RAW_DIR = ROOT / "03_Raw_Data" / "Market_Data" / "Pilot_01"
PROCESSED_DIR = ROOT / "04_Clean_Data" / "Market_Data" / "Pilot_01"
MAPPING_PATH = ROOT / "04_Clean_Data" / "Market_Data" / "vendor_symbol_mapping_pilot.csv"
SUMMARY_PATH = PROCESSED_DIR / "pilot_01_qc_summary.csv"
LOG_PATH = PROCESSED_DIR / "pilot_01_retrieval_log.txt"

# England and Wales bank holidays covering the retrieval windows.
UK_HOLIDAYS = {
    "2018-12-25", "2018-12-26",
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

STOPWORDS = {
    "plc", "limited", "ltd", "group", "the", "and", "company", "holdings",
    "inc", "corporation", "sa", "nv",
}


def hypotheses(tidm: str) -> list[str]:
    """Vendor symbols to test. None is treated as correct until the name or series is checked."""
    tidm = tidm.strip()
    if tidm.endswith("."):
        ordered = [tidm + "L", tidm + ".L"]
    else:
        ordered = [tidm + ".L"]
    seen: list[str] = []
    for symbol in ordered:
        if symbol not in seen:
            seen.append(symbol)
    return seen


def name_tokens(offeree: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", offeree.lower())
    return [word for word in words if word not in STOPWORDS and len(word) > 2]


def name_matches(offeree: str, provider_name: str) -> bool:
    if not provider_name:
        return False
    lowered = provider_name.lower()
    if offeree.strip().lower() == "aa plc":
        return ("aa plc" in lowered or "the aa" in lowered) and "american airlines" not in lowered
    tokens = [token for token in name_tokens(offeree) if len(token) >= 6]
    if not tokens:
        tokens = name_tokens(offeree)
    if not tokens:
        return False
    return all(token in lowered for token in tokens[:2])


def provider_identity(symbol: str) -> tuple[str, str]:
    ticker = yf.Ticker(symbol)
    returned = ""
    provider_name = ""
    try:
        info = cast("dict[str, Any]", ticker.info or {})  # pyright: ignore[reportUnknownMemberType]
        returned = str(info.get("symbol") or "")
        provider_name = str(info.get("longName") or info.get("shortName") or "")
    except Exception as exc:  # noqa: BLE001
        provider_name = ""
        returned = ""
        print(f"identity lookup failed for {symbol}: {exc}")
    return returned, provider_name


def session_dates(frame: pd.DataFrame) -> pd.Series:
    index = frame.index
    if isinstance(index, pd.DatetimeIndex):
        if index.tz is not None:
            index = index.tz_convert("Europe/London")
        return pd.Series(index.date, index=frame.index).map(lambda value: value.isoformat())  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownLambdaType]
    # Raw files store London midnight with mixed BST/GMT offsets. The calendar
    # date is the first ten characters. Parsing the offset again mixes time zones.
    return pd.Series(index.astype(str), index=frame.index).str.slice(0, 10)


def download_history(symbol: str, start: str, end: str) -> pd.DataFrame:
    ticker = yf.Ticker(symbol)
    frame = cast("pd.DataFrame | None", ticker.history(start=start, end=end, auto_adjust=False, actions=True))  # pyright: ignore[reportUnknownMemberType]
    if frame is None or frame.empty:
        return pd.DataFrame()
    return frame


def choose_symbol(offeree: str, tidm: str, start: str, end: str) -> Record:
    attempts: list[str] = []
    identified_empty: Record | None = None
    for symbol in hypotheses(tidm):
        returned, provider_name = provider_identity(symbol)
        matched = name_matches(offeree, provider_name)
        frame = download_history(symbol, start, end)
        attempts.append(
            f"{symbol}: name={provider_name or '(none)'}; returned_symbol={returned or '(none)'}; rows={len(frame)}; name_match={matched}"
        )
        if matched and not frame.empty:
            return {
                "symbol": symbol,
                "returned_symbol": returned or symbol,
                "provider_name": provider_name,
                "status": "VERIFIED",
                "frame": frame,
                "notes": "Provider name matches the offeree. " + " | ".join(attempts),
            }
        if matched and frame.empty:
            identified_empty = {
                "symbol": symbol,
                "returned_symbol": returned or symbol,
                "provider_name": provider_name,
                "status": "REVIEW_REQUIRED",
                "frame": frame,
                "notes": "Provider name matches the offeree, but the daily series is empty. " + " | ".join(attempts),
            }
            continue
        if provider_name and not matched:
            continue
        if frame.empty:
            continue
        if not provider_name and not frame.empty:
            return {
                "symbol": symbol,
                "returned_symbol": returned or symbol,
                "provider_name": "",
                "status": "REVIEW_REQUIRED",
                "frame": frame,
                "notes": "Series returned but the provider did not confirm the company name. " + " | ".join(attempts),
            }
    if identified_empty is not None:
        identified_empty["notes"] = (
            "Provider name matches the offeree, but the daily series is empty. " + " | ".join(attempts)
        )
        return identified_empty
    return {
        "symbol": "",
        "returned_symbol": "",
        "provider_name": "",
        "status": "NOT_AVAILABLE",
        "frame": pd.DataFrame(),
        "notes": "No tested symbol matched this offeree with a returned series. " + " | ".join(attempts),
    }


def weekday_gaps(dates: list[str]) -> list[str]:
    gaps: list[str] = []
    parsed = [datetime.strptime(value, "%Y-%m-%d").date() for value in dates]
    for earlier, later in zip(parsed, parsed[1:]):
        cursor = earlier + timedelta(days=1)
        missing: list[str] = []
        while cursor < later:
            iso = cursor.isoformat()
            if cursor.weekday() < 5 and iso not in UK_HOLIDAYS:
                missing.append(iso)
            cursor += timedelta(days=1)
        if missing:
            gaps.append(f"{earlier.isoformat()}->{later.isoformat()}: {','.join(missing)}")
    return gaps


def qc_frame(frame: pd.DataFrame, day0: str) -> tuple[pd.DataFrame, Record]:
    processed = frame.copy()
    processed.insert(0, "session_date", session_dates(processed).values)  # pyright: ignore[reportArgumentType]
    processed = processed.reset_index(drop=True)
    processed["session_date"] = processed["session_date"].astype(str)
    duplicate_count = int(processed["session_date"].duplicated().sum())
    processed = processed.sort_values("session_date")
    day0_date = datetime.strptime(day0, "%Y-%m-%d").date()

    def position(value: str) -> str:
        current = datetime.strptime(value, "%Y-%m-%d").date()
        if current < day0_date:
            return "pre_day0"
        if current == day0_date:
            return "day0"
        return "post_day0_qc_only"

    processed["qc_window"] = processed["session_date"].map(position)
    pre = processed[processed["qc_window"] == "pre_day0"]
    usable = pre[pre["Close"].notna()] if "Close" in pre.columns else pre.iloc[0:0]
    usable_count = int(len(usable))
    weekend_rows = [
        value for value in processed["session_date"]
        if datetime.strptime(value, "%Y-%m-%d").weekday() >= 5
    ]
    holiday_rows = [value for value in processed["session_date"] if value in UK_HOLIDAYS]
    day0_present = bool((processed["session_date"] == day0).any())
    day0_expected = day0_date.weekday() < 5 and day0 not in UK_HOLIDAYS

    def missing_count(column: str) -> int:
        if column not in processed.columns:
            return -1
        return int(processed[column].isna().sum())

    zero_volume = 0
    if "Volume" in processed.columns:
        zero_volume = int((processed["Volume"].fillna(-1) == 0).sum())

    nonpositive = 0
    for column in ("Open", "High", "Low", "Close"):
        if column in processed.columns:
            nonpositive += int((processed[column].dropna() <= 0).sum())

    high_low_errors = 0
    close_outside = 0
    if {"High", "Low"}.issubset(processed.columns):
        pair = processed[["High", "Low"]].dropna()
        high_low_errors = int((pair["High"] < pair["Low"]).sum())
    if {"High", "Low", "Close"}.issubset(processed.columns):
        trio = processed[["High", "Low", "Close"]].dropna()
        tolerance = (trio["Close"].abs() * 0.002).clip(lower=0.01)
        close_outside = int(
            ((trio["Close"] < trio["Low"] - tolerance) | (trio["Close"] > trio["High"] + tolerance)).sum()
        )

    split_notes: list[str] = []
    if "Stock Splits" in processed.columns:
        splits = processed["Stock Splits"].fillna(0)
        split_rows = processed.loc[~splits.isin([0, 1.0]), "session_date"].tolist()
        if split_rows:
            split_notes.append("provider split field on " + ",".join(split_rows[:8]))
    if {"Close", "Adj Close"}.issubset(processed.columns):
        closes = processed["Close"]
        adjusted = processed["Adj Close"]
        raw_ratio = closes / closes.shift(1)
        adj_ratio = adjusted / adjusted.shift(1)
        jump = raw_ratio.dropna()
        jump = jump[(jump > 1.5) | (jump < (1 / 1.5))]
        for idx in jump.index:
            raw_value = float(raw_ratio.loc[idx])
            adj_value = float(adj_ratio.loc[idx]) if pd.notna(adj_ratio.loc[idx]) else None
            when = processed.loc[idx, "session_date"]
            if adj_value is not None and 0.75 <= adj_value <= 1.33:
                split_notes.append(f"{when}: unadjusted jump {raw_value:.2f} with stable adjusted close")
            else:
                split_notes.append(f"{when}: large close move {raw_value:.2f}")
            if len(split_notes) >= 6:
                break

    gaps = weekday_gaps(processed["session_date"].tolist())
    issues: list[str] = []
    if duplicate_count:
        issues.append(f"duplicate dates {duplicate_count}")
    if not day0_present and day0_expected:
        issues.append("Day 0 session absent")
    if weekend_rows:
        issues.append("weekend rows " + ",".join(weekend_rows[:5]))
    if holiday_rows:
        issues.append("bank-holiday rows " + ",".join(holiday_rows[:5]))
    if missing_count("Volume") > 0:
        issues.append(f"missing volume {missing_count('Volume')}")
    if zero_volume:
        issues.append(f"zero volume {zero_volume}")
    if nonpositive:
        issues.append(f"non-positive prices {nonpositive}")
    if high_low_errors:
        issues.append(f"high below low {high_low_errors}")
    if close_outside:
        issues.append(f"close outside high-low {close_outside}")
    if split_notes:
        issues.append("price discontinuity: " + "; ".join(split_notes[:4]))
    if gaps:
        issues.append("weekday gaps: " + " | ".join(gaps[:4]))
    if usable_count < 150:
        issues.append(f"pre-Day-0 sessions {usable_count} below 150")

    status = "PASS" if not issues else "REVIEW_REQUIRED"
    summary: Record = {
        "first_date": processed["session_date"].iloc[0] if len(processed) else "",
        "last_date": processed["session_date"].iloc[-1] if len(processed) else "",
        "total_rows": int(len(processed)),
        "pre_day0_sessions": usable_count,
        "at_least_150_pre_day0": "YES" if usable_count >= 150 else "NO",
        "warmup_above_150": "YES" if usable_count > 150 else "NO",
        "supports_120_20_10": "YES" if usable_count >= 150 else "NO",
        "day0_present": "YES" if day0_present else "NO",
        "missing_open": missing_count("Open"),
        "missing_high": missing_count("High"),
        "missing_low": missing_count("Low"),
        "missing_close": missing_count("Close"),
        "missing_volume": missing_count("Volume"),
        "zero_volume": zero_volume,
        "duplicate_dates": duplicate_count,
        "nonpositive_prices": nonpositive,
        "high_below_low": high_low_errors,
        "close_outside_high_low": close_outside,
        "split_or_jump_notes": "; ".join(split_notes),
        "gap_notes": " | ".join(gaps),
        "major_qc_issue": "; ".join(issues) if issues else "",
        "pilot_qc_status": status,
    }
    return processed, summary


def raw_filename(candidate_id: str, symbol: str) -> Path:
    safe = symbol.replace("/", "_")
    return RAW_DIR / f"{candidate_id}_{safe}_raw.csv"


def main() -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    members = list(csv.DictReader(MEMBERSHIP.open(newline="")))
    retrieval_date = datetime.now().date().isoformat()
    log_lines = [
        f"retrieval_date {retrieval_date}",
        f"provider Yahoo Finance",
        f"package yfinance {yf.__version__}",
        f"membership {MEMBERSHIP}",
    ]
    mapping_rows: list[Record] = []
    summary_rows: list[Record] = []

    for member in members:
        candidate_id = member["candidate_id"]
        day0 = member["verified_day0"]
        day0_date = datetime.strptime(day0, "%Y-%m-%d").date()
        start = (day0_date - timedelta(days=450)).isoformat()
        end = (day0_date + timedelta(days=6)).isoformat()
        existing = list(RAW_DIR.glob(f"{candidate_id}_*_raw.csv"))
        if existing:
            raw_path = existing[0]
            symbol = raw_path.name[len(candidate_id) + 1:-len("_raw.csv")]
            frame = pd.read_csv(raw_path, index_col=0)
            returned, provider_name = provider_identity(symbol)
            matched = name_matches(member["offeree"], provider_name)
            if matched:
                status = "VERIFIED"
                notes = "Reused existing raw file. Provider name matches the offeree."
            elif provider_name:
                status = "REVIEW_REQUIRED"
                notes = "Reused existing raw file. Fresh provider name did not match, so the saved series was kept."
            else:
                status = "REVIEW_REQUIRED"
                notes = "Reused existing raw file. Provider name was not confirmed on rerun."
            choice: Record = {
                "symbol": symbol,
                "returned_symbol": returned or symbol,
                "provider_name": provider_name,
                "status": status,
                "frame": frame,
                "notes": notes,
            }
            log_lines.append(f"{candidate_id} reused {raw_path.name} status {status}")
        else:
            choice = choose_symbol(member["offeree"], member["historical_tidm"], start, end)
            log_lines.append(
                f"{candidate_id} status {choice['status']} symbol {choice['symbol'] or '(none)'} rows {len(choice['frame'])}"
            )
            if choice["status"] != "NOT_AVAILABLE" and not choice["frame"].empty:
                raw_path = raw_filename(candidate_id, choice["symbol"])
                choice["frame"].to_csv(raw_path)
                log_lines.append(f"{candidate_id} raw {raw_path.name}")

        mapping_rows.append({
            "candidate_id": candidate_id,
            "offeree": member["offeree"],
            "historical_tidm": member["historical_tidm"],
            "verified_market": member["verified_market"],
            "verified_day0": day0,
            "proposed_vendor_symbol": choice["symbol"],
            "returned_vendor_symbol": choice["returned_symbol"],
            "provider_name": choice["provider_name"],
            "mapping_status": choice["status"],
            "mapping_evidence": (
                "Yahoo Finance instrument name and returned daily series"
                if choice["symbol"] and not choice["frame"].empty
                else "Yahoo Finance instrument name matched, but no daily series was returned"
                if choice["symbol"]
                else "Yahoo Finance returned no matching series"
            ),
            "mapping_notes": choice["notes"],
            "retrieval_date": retrieval_date,
            "yfinance_version": yf.__version__,
            "requested_start": start,
            "requested_end_exclusive": end,
        })

        if choice["status"] == "NOT_AVAILABLE" or choice["frame"].empty:
            summary_rows.append({
                "candidate_id": candidate_id,
                "offeree": member["offeree"],
                "verified_market": member["verified_market"],
                "historical_tidm": member["historical_tidm"],
                "vendor_symbol": choice["symbol"],
                "verified_day0": day0,
                "retrieval_result": "RETRIEVAL_FAILED",
                "first_date": "",
                "last_date": "",
                "total_rows": 0,
                "pre_day0_sessions": 0,
                "at_least_150_pre_day0": "NO",
                "warmup_above_150": "NO",
                "supports_120_20_10": "NO",
                "day0_present": "NO",
                "missing_volume": "",
                "zero_volume": "",
                "major_qc_issue": choice["notes"],
                "pilot_qc_status": "RETRIEVAL_FAILED",
            })
            continue

        processed, summary = qc_frame(choice["frame"], day0)
        if choice["status"] == "REVIEW_REQUIRED" and summary["pilot_qc_status"] == "PASS":
            summary["pilot_qc_status"] = "REVIEW_REQUIRED"
            summary["major_qc_issue"] = "Provider name was not confirmed. " + summary["major_qc_issue"]
        processed_path = PROCESSED_DIR / f"{candidate_id}_{choice['symbol'].replace('/', '_')}_qc.csv"
        processed.to_csv(processed_path, index=False)
        summary_rows.append({
            "candidate_id": candidate_id,
            "offeree": member["offeree"],
            "verified_market": member["verified_market"],
            "historical_tidm": member["historical_tidm"],
            "vendor_symbol": choice["symbol"],
            "verified_day0": day0,
            "retrieval_result": "RETRIEVED",
            "first_date": summary["first_date"],
            "last_date": summary["last_date"],
            "total_rows": summary["total_rows"],
            "pre_day0_sessions": summary["pre_day0_sessions"],
            "at_least_150_pre_day0": summary["at_least_150_pre_day0"],
            "warmup_above_150": summary["warmup_above_150"],
            "supports_120_20_10": summary["supports_120_20_10"],
            "day0_present": summary["day0_present"],
            "missing_open": summary["missing_open"],
            "missing_high": summary["missing_high"],
            "missing_low": summary["missing_low"],
            "missing_close": summary["missing_close"],
            "missing_volume": summary["missing_volume"],
            "zero_volume": summary["zero_volume"],
            "duplicate_dates": summary["duplicate_dates"],
            "nonpositive_prices": summary["nonpositive_prices"],
            "high_below_low": summary["high_below_low"],
            "close_outside_high_low": summary["close_outside_high_low"],
            "split_or_jump_notes": summary["split_or_jump_notes"],
            "gap_notes": summary["gap_notes"],
            "major_qc_issue": summary["major_qc_issue"],
            "pilot_qc_status": summary["pilot_qc_status"],
        })

    mapping_fields: list[str] = list(mapping_rows[0].keys())
    with MAPPING_PATH.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=mapping_fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(mapping_rows)
    summary_fields: list[str] = list({key for row in summary_rows for key in row.keys()})
    preferred = [
        "candidate_id", "offeree", "verified_market", "historical_tidm", "vendor_symbol",
        "verified_day0", "retrieval_result", "first_date", "last_date", "total_rows",
        "pre_day0_sessions", "at_least_150_pre_day0", "warmup_above_150", "supports_120_20_10",
        "day0_present", "missing_open", "missing_high", "missing_low", "missing_close",
        "missing_volume", "zero_volume", "duplicate_dates", "nonpositive_prices",
        "high_below_low", "close_outside_high_low", "split_or_jump_notes", "gap_notes",
        "major_qc_issue", "pilot_qc_status",
    ]
    summary_fields = [field for field in preferred if field in summary_fields]
    with SUMMARY_PATH.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=summary_fields, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(summary_rows)
    LOG_PATH.write_text("\n".join(log_lines) + "\n")
    print("\n".join(log_lines))
    print(f"mapping {MAPPING_PATH}")
    print(f"summary {SUMMARY_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
