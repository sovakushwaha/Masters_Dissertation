#!/usr/bin/env python3
"""Read-only quality audit of the provisional London market-data queue.

Recounts pre-Day-0 history from the saved price files, checks LiveCharts page
identity and a reproducible raw-to-processed sample, and writes QC outputs.
Does not download data, edit source files, or decide final eligibility.
"""

from __future__ import annotations

import csv
import hashlib
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
QUEUE_PATH = ROOT / "04_Clean_Data" / "Market_Data_Eligibility" / "provisional_london_market_data_queue.csv"
SCOPE_PATH = ROOT / "04_Clean_Data" / "Market_Data_Eligibility" / "analytical_market_scope_register.csv"
REGISTER_PATH = ROOT / "04_Clean_Data" / "Takeover_Event_Verification" / "detailed_event_verification_register.csv"
LC_PROCESSED = ROOT / "04_Clean_Data" / "Market_Data" / "LiveCharts_London_Queue"
LC_RAW = ROOT / "03_Raw_Data" / "Market_Data" / "LiveCharts_London_Queue"
GF_PROCESSED = ROOT / "04_Clean_Data" / "Market_Data" / "Gap_Fill"
GF_RAW = ROOT / "03_Raw_Data" / "Market_Data" / "Gap_Fill"
COVERAGE_PATH = GF_PROCESSED / "combined_london_queue_coverage.csv"
UNAVAILABLE_PATH = GF_PROCESSED / "unavailable_after_all_sources.csv"
LC_SUMMARY_PATH = LC_PROCESSED / "livecharts_london_queue_qc_summary.csv"
GF_SUMMARY_PATH = GF_PROCESSED / "gap_fill_qc_summary.csv"
LC_LOG = LC_PROCESSED / "livecharts_london_queue_retrieval_log.txt"
GF_LOG = GF_PROCESSED / "gap_fill_retrieval_log.txt"
OUT = ROOT / "04_Clean_Data" / "Market_Data" / "Quality_Audit"

# One CSV row, or one parsed price row, keyed by column name.
Row = dict[str, str]
# One saved source page: path, url, name, ticker, offset, html and an optional stooq flag.
Page = dict[str, Any]
# One parsed price file: path, error, rows, provider, prior and usable counts.
PriceFile = dict[str, Any]
# Per-candidate series choice: parsed files, selected file, rule text and prior counts.
SeriesInfo = dict[str, Any]
# One register record: string columns plus helper keys holding lists of strings.
Record = dict[str, Any]

# Half of one displayed penny, so a close of 10.005 against a high of 10.00
# is treated as rounding. Strictly larger differences remain violations.
OHLC_TOLERANCE = 0.005
# Rolling-volatility warm-up is not fixed in the protocol. Twenty sessions is
# the buffer used here so a later 20-day rolling window need not borrow days
# from the 120-session training block or from dates after Day 0.
WARMUP_SESSIONS = 20
MIN_ANALYTICAL = 150
PREFERRED_BUFFER = 200
ZERO_VOLUME_REVIEW_COUNT = 10
ZERO_VOLUME_REVIEW_SHARE = 0.10

# England and Wales bank holidays covering the retrieval window. This is the
# list already embedded in the collection script, extended through 2018 so
# early sessions are not labelled as unexplained gaps. It is not a live London
# Stock Exchange calendar file.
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

TITLE_RE = re.compile(
    r"<title>\s*(.*?)\s*-\s*\((.*?)\)\s*historic share price data\s*</title>",
    re.I | re.S,
)
ROW_RE = re.compile(
    r"<td>\s*(\d{2}/\d{2}/\d{4})\s*</td>\s*"
    r"<td>([^<]*)</td>\s*<td>([^<]*)</td>\s*<td>([^<]*)</td>\s*"
    r"<td>([^<]*)</td>\s*<td[^>]*>([^<]*)</td>",
    re.I,
)
HEADER_RE = re.compile(
    r"<th[^>]*>\s*<strong>\s*(.*?)\s*-\s*\((.*?)\)\s*share price history\s*</strong>",
    re.I | re.S,
)
STOPWORDS = {
    "plc", "limited", "ltd", "llp", "group", "the", "and", "company",
    "holdings", "inc", "npv", "sa", "nv", "ag", "fund",
}
LONDON_CLASSES = {
    "LONDON_AIM",
    "LONDON_MAIN_MARKET",
    "LONDON_MAIN_MARKET_SPECIALIST_FUND_SEGMENT",
    "LONDON_LINE_SEGMENT_NOT_SPECIFIED",
}
SPLIT_RATIOS = (2.0, 3.0, 4.0, 5.0, 10.0, 20.0, 0.5, 1 / 3, 0.25, 0.2, 0.1)

REGISTER_FIELDS = [
    "candidate_id", "offeree", "historical_tidm", "verified_market", "verified_day0",
    "market_data_provider", "raw_source_path", "processed_source_path",
    "source_url_or_reference", "identity_evidence_level", "identity_issue",
    "first_market_date", "last_market_date", "total_market_rows",
    "pre_day0_usable_sessions", "history_category",
    "missing_open_count", "missing_high_count", "missing_low_count",
    "missing_close_count", "missing_volume_count", "zero_volume_count",
    "negative_volume_count", "duplicate_date_count", "ohlc_violation_count",
    "possible_unit_issue", "possible_corporate_action_issue",
    "day0_alignment_status", "training_window_available", "reference_window_available",
    "pre_event_window_available", "feature_warmup_history_available",
    "overlap_review_flag", "special_event_review_flag", "internal_qc_status", "qc_notes",
]
ISSUE_FIELDS = [
    "candidate_id", "offeree", "issue_category", "issue_severity", "affected_dates",
    "source_file", "observed_values", "explanation", "human_review_required",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_dicts(path: Path) -> list[Row]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_dicts(path: Path, rows: list[Row], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def blank_counts() -> dict[str, str]:
    return {field: "" for field in (
        "missing_open_count", "missing_high_count", "missing_low_count",
        "missing_close_count", "missing_volume_count", "zero_volume_count",
        "negative_volume_count", "duplicate_date_count", "ohlc_violation_count",
    )}


def to_float(value: str) -> float | None:
    text = (value or "").strip().replace(",", "")
    if text in {"", "-", "n/a", "na", "null", "none"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_iso(value: str) -> date | None:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def is_london_closed(day: date) -> bool:
    return day.weekday() >= 5 or day.isoformat() in UK_HOLIDAYS


def missing_london_days(earlier: date, later: date) -> list[date]:
    missing: list[date] = []
    cursor = earlier + timedelta(days=1)
    while cursor < later:
        if not is_london_closed(cursor):
            missing.append(cursor)
        cursor += timedelta(days=1)
    return missing


def norm_space(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def strip_legal(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9& ]+", " ", (text or "").lower())
    cleaned = re.sub(
        r"\b(plc|limited|ltd|llp|inc|npv|holdings|group|company|the)\b",
        " ",
        cleaned,
    )
    return re.sub(r"\s+", " ", cleaned).strip()


def distinctive_tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    tokens = [word for word in words if word not in STOPWORDS and len(word) >= 4]
    if not tokens:
        tokens = [word for word in words if word not in STOPWORDS and len(word) > 2]
    return tokens


def grade_name(offeree: str, page_name: str) -> str:
    """Return STRONG, PARTIAL or NONE. Ticker agreement is applied separately."""
    if not page_name:
        return "NONE"
    if offeree.strip().lower() == "aa plc":
        return "STRONG" if page_name.strip().lower() == "aa" else "NONE"
    page_lower = page_name.lower()
    tokens = distinctive_tokens(offeree)
    if tokens and all(token in page_lower for token in tokens):
        return "STRONG"
    off_sq = re.sub(r"[^a-z0-9]", "", strip_legal(offeree))
    page_sq = re.sub(r"[^a-z0-9]", "", strip_legal(page_name))
    if off_sq and page_sq and off_sq == page_sq and len(off_sq) >= 4:
        return "STRONG"
    if len(off_sq) >= 6 and len(page_sq) >= 6 and abs(len(off_sq) - len(page_sq)) <= 1:
        # One-character page typo, such as Inspects for Inspecs. Still not exact.
        differences = sum(left != right for left, right in zip(off_sq, page_sq))
        differences += abs(len(off_sq) - len(page_sq))
        if differences == 1:
            return "PARTIAL"
    off_core = strip_legal(offeree)
    page_core = strip_legal(page_name)
    if off_core and page_core and off_core == page_core and len(off_core) >= 2:
        return "STRONG"
    if off_core and page_core and min(len(off_core), len(page_core)) >= 3:
        if off_core == page_core:
            return "STRONG"
        shorter, longer = sorted((off_core, page_core), key=len)
        page_words = page_core.split()
        if shorter in longer and (len(page_words) >= 2 or len(shorter) >= 8):
            return "STRONG"
    long_tokens = [token for token in tokens if len(token) >= 6]
    if any(token in page_lower for token in long_tokens):
        return "PARTIAL"
    if off_core and page_core and (off_core in page_core or page_core in off_core):
        return "PARTIAL"
    return "NONE"


def combine_identity(ticker_ok: bool, name_grade: str, ticker_conflict: bool) -> str:
    if ticker_conflict:
        return "UNVERIFIED"
    if ticker_ok and name_grade == "STRONG":
        return "STRONG"
    if ticker_ok and name_grade == "PARTIAL":
        return "PARTIAL"
    if name_grade == "STRONG" and not ticker_ok:
        return "PARTIAL"
    return "UNVERIFIED"


def price_files_for(candidate_id: str) -> list[Path]:
    found: list[Path] = []
    for folder in (LC_PROCESSED, GF_PROCESSED):
        if folder.exists():
            found.extend(sorted(folder.glob(f"{candidate_id}_*.csv")))
    return found


def raw_dirs_for(candidate_id: str, processed: Path | None) -> list[Path]:
    dirs: list[Path] = []
    if processed is not None and "Gap_Fill" in str(processed):
        for folder in (
            GF_RAW / "LiveCharts" / candidate_id,
            GF_RAW / "LiveCharts_Alt" / candidate_id,
            GF_RAW / "Stooq" / candidate_id,
        ):
            if folder.exists():
                dirs.append(folder)
        return dirs
    primary = LC_RAW / candidate_id
    if primary.exists():
        dirs.append(primary)
    return dirs


def load_price_file(path: Path) -> tuple[list[Row], str]:
    rows: list[Row] = []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        required = {"Date", "Open", "High", "Low", "Close", "Volume"}
        if not required.issubset(set(fields)):
            raise ValueError(f"missing columns: {sorted(required - set(fields))}")
        for raw in reader:
            rows.append({
                "date": (raw.get("Date") or "").strip(),
                "open": raw.get("Open") or "",
                "high": raw.get("High") or "",
                "low": raw.get("Low") or "",
                "close": raw.get("Close") or "",
                "volume": raw.get("Volume") or "",
                "candidate_id": (raw.get("candidate_id") or "").strip(),
                "source": (raw.get("source") or "").strip(),
                "source_url": (raw.get("source_url") or "").strip(),
            })
    provider = rows[0]["source"] if rows else ""
    return rows, provider


def prior_style_pre(rows: list[Row], day0: str) -> int:
    """Match the collection script: any numeric close strictly before Day 0."""
    count = 0
    for row in rows:
        if row["date"] < day0 and to_float(row["close"]) is not None:
            count += 1
    return count


def history_category(count: int | None, unreadable: bool, no_data: bool) -> str:
    if unreadable:
        return "DATA_UNREADABLE"
    if no_data:
        return "NO_DATA"
    if count is None:
        return "NO_DATA"
    if count >= PREFERRED_BUFFER:
        return "HISTORY_200_PLUS"
    if count >= MIN_ANALYTICAL:
        return "HISTORY_150_TO_199"
    return "HISTORY_BELOW_150"


def parse_number_text(value: str) -> str:
    text = value.strip().replace(",", "")
    if text.lower() in {"", "-", "n/a", "na"}:
        return ""
    return text


def parse_html_rows(html: str) -> list[Row]:
    parsed: list[Row] = []
    for date_text, open_, high, low, close, volume in ROW_RE.findall(html):
        day, month, year = date_text.split("/")
        parsed.append({
            "date": f"{year}-{month}-{day}",
            "open": parse_number_text(open_),
            "high": parse_number_text(high),
            "low": parse_number_text(low),
            "close": parse_number_text(close),
            "volume": parse_number_text(volume),
        })
    return parsed


def html_identity(html: str) -> tuple[str, str]:
    match = TITLE_RE.search(html)
    if not match:
        match = HEADER_RE.search(html)
    if not match:
        return "", ""
    return norm_space(match.group(1)), norm_space(match.group(2))


def scan_raw_pages(folder: Path) -> list[Page]:
    pages: list[Page] = []
    if not folder.exists():
        return pages
    html_paths = sorted(folder.glob("*.html")) + sorted(folder.glob("*/*.html"))
    for html_path in html_paths:
        html = html_path.read_text(encoding="utf-8", errors="replace")
        name, ticker = html_identity(html)
        url_path = html_path.with_suffix(".url")
        url = url_path.read_text(encoding="utf-8").strip() if url_path.exists() else ""
        offset_match = re.search(r"-start-(\d+)", url)
        offset = int(offset_match.group(1)) if offset_match else 0
        pages.append({
            "path": html_path,
            "url": url,
            "name": name,
            "ticker": ticker,
            "offset": offset,
            "html": html,
        })
    if not pages:
        for text_path in sorted(folder.glob("*.txt")) + sorted(folder.glob("*/*.txt")):
            pages.append({
                "path": text_path,
                "url": f"stooq://{text_path.name}",
                "name": "",
                "ticker": text_path.name.split(".")[0].upper(),
                "offset": 0,
                "html": "",
                "stooq": True,
            })
    return pages


def near_split(ratio: float) -> bool:
    return any(abs(ratio - target) / target <= 0.03 for target in SPLIT_RATIOS)


def dates_text(values: list[str], limit: int = 5) -> str:
    unique: list[str] = []
    for value in values:
        if value and value not in unique:
            unique.append(value)
    if len(unique) <= limit:
        return "; ".join(unique)
    return "; ".join(unique[:limit]) + f"; and {len(unique) - limit} more"


def add_issue(issues: list[Row], **kwargs: str) -> None:
    issues.append({field: kwargs.get(field, "") for field in ISSUE_FIELDS})


def select_reparse_ids(queue: list[Row], available: set[str]) -> list[str]:
    picked: list[str] = []
    cells: dict[tuple[str, str], str] = {}
    for row in queue:
        if row["candidate_id"] not in available:
            continue
        key = (row["source_period"], row["market_classification"])
        cells.setdefault(key, row["candidate_id"])
    for key in sorted(cells):
        picked.append(cells[key])
    for row in queue:
        if row["historical_ticker"] in {"AA.", "HL.", "DX.", "FA.", "WG."}:
            picked.append(row["candidate_id"])
    for candidate_id in ("CAND0466", "CAND0156", "CAND0115", "CAND0255", "CAND0002"):
        if candidate_id in available:
            picked.append(candidate_id)
    ordered: list[str] = []
    seen: set[str] = set()
    for candidate_id in picked:
        if candidate_id not in seen:
            seen.add(candidate_id)
            ordered.append(candidate_id)
    return ordered


def rel(path: Path | None) -> str:
    if path is None:
        return ""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def log_date(path: Path) -> str:
    if not path.exists():
        return ""
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[:8]:
        if line.startswith("retrieval_date "):
            return line.split(" ", 1)[1].strip()
    return ""


def market_group(classification: str) -> str:
    if classification == "LONDON_AIM":
        return "AIM"
    if classification in {
        "LONDON_MAIN_MARKET",
        "LONDON_MAIN_MARKET_SPECIALIST_FUND_SEGMENT",
    }:
        return "Main Market, including Specialist Fund Segment"
    if classification == "LONDON_LINE_SEGMENT_NOT_SPECIFIED":
        return "London Stock Exchange, segment not labelled"
    return classification or "Unclassified"


def pct(count: int, total: int) -> str:
    if total == 0:
        return "0"
    return f"{count} ({count / total * 100:.1f}%)"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    queue = read_dicts(QUEUE_PATH)
    register = {row["candidate_id"]: row for row in read_dicts(REGISTER_PATH)}
    scope = {row["candidate_id"]: row for row in read_dicts(SCOPE_PATH)}
    coverage = {row["candidate_id"]: row for row in read_dicts(COVERAGE_PATH)}
    unavailable = {row["candidate_id"]: row for row in read_dicts(UNAVAILABLE_PATH)}
    lc_summary = {row["candidate_id"]: row for row in read_dicts(LC_SUMMARY_PATH)}
    gf_summary = {row["candidate_id"]: row for row in read_dicts(GF_SUMMARY_PATH)} if GF_SUMMARY_PATH.exists() else {}

    queue_ids = [row["candidate_id"] for row in queue]
    if len(queue_ids) != len(set(queue_ids)):
        raise SystemExit("Provisional queue candidate IDs are not unique.")

    input_hashes = {
        "queue": sha256(QUEUE_PATH),
        "register": sha256(REGISTER_PATH),
        "scope": sha256(SCOPE_PATH),
        "coverage": sha256(COVERAGE_PATH),
    }

    known_price_ids: set[str] = set()
    orphan_files: list[str] = []
    for folder in (LC_PROCESSED, GF_PROCESSED):
        for path in sorted(folder.glob("CAND*.csv")):
            match = re.match(r"(CAND\d+)_", path.name)
            if not match:
                continue
            candidate_id = match.group(1)
            known_price_ids.add(candidate_id)
            if candidate_id not in set(queue_ids):
                orphan_files.append(rel(path))

    raw_html_count = len(list(LC_RAW.glob("*/*.html"))) if LC_RAW.exists() else 0
    raw_url_count = len(list(LC_RAW.glob("*/*.url"))) if LC_RAW.exists() else 0
    raw_candidate_dirs = len([p for p in LC_RAW.glob("CAND*") if p.is_dir()]) if LC_RAW.exists() else 0
    gf_html_count = len(list((GF_RAW).glob("*/*/*.html"))) if GF_RAW.exists() else 0

    link_problems: list[str] = []
    for row in queue:
        candidate_id = row["candidate_id"]
        event = register.get(candidate_id)
        scoped = scope.get(candidate_id)
        if event is None:
            link_problems.append(f"{candidate_id} is not in the event register")
            continue
        if event.get("verified_day0") != row["verified_day0"]:
            link_problems.append(f"{candidate_id} Day 0 differs between queue and event register")
        if event.get("historical_ticker") != row["historical_ticker"]:
            link_problems.append(f"{candidate_id} historical ticker differs between queue and event register")
        if scoped is None or scoped.get("provisional_market_data_queue") != "YES":
            link_problems.append(f"{candidate_id} is not marked in the London queue on the scope register")
        if row["market_classification"] not in LONDON_CLASSES:
            link_problems.append(f"{candidate_id} classification {row['market_classification']} is outside the London rule")
        if event.get("verification_overall_status") != "VERIFIED":
            link_problems.append(f"{candidate_id} is not VERIFIED in the event register")

    panel_day0_diff = [
        row["candidate_id"] for row in queue if row["offer_period_start"] != row["verified_day0"]
    ]

    series_by_id: dict[str, SeriesInfo] = {}
    issues: list[Row] = []
    navigation_notes: Counter[str] = Counter()
    identity_page_cache: dict[str, list[Page]] = {}

    for row in queue:
        candidate_id = row["candidate_id"]
        files = price_files_for(candidate_id)
        parsed_files: list[PriceFile] = []
        for path in files:
            try:
                price_rows, provider = load_price_file(path)
            except (OSError, ValueError, csv.Error) as exc:
                parsed_files.append({
                    "path": path,
                    "error": str(exc),
                    "rows": [],
                    "provider": "",
                    "prior": 0,
                    "usable": 0,
                })
                continue
            prior = prior_style_pre(price_rows, row["verified_day0"])
            parsed_files.append({
                "path": path,
                "error": "",
                "rows": price_rows,
                "provider": provider,
                "prior": prior,
                "usable": None,
            })
        readable = [item for item in parsed_files if not item["error"]]
        queue_files = [item for item in readable if "LiveCharts_London_Queue" in str(item["path"])]
        gap_files = [item for item in readable if "Gap_Fill" in str(item["path"])]
        queue_best = max(queue_files, key=lambda item: (item["prior"], len(item["rows"]), item["path"].name), default=None)
        gap_best = max(gap_files, key=lambda item: (item["prior"], len(item["rows"]), item["path"].name), default=None)
        if queue_best and queue_best["prior"] >= MIN_ANALYTICAL:
            selected: PriceFile | None = queue_best
            selection_rule = "LiveCharts queue file because the collection rule keeps it once it has at least 150 numeric pre-Day-0 closes"
        elif gap_best and (queue_best is None or gap_best["prior"] >= queue_best["prior"]):
            selected = gap_best
            selection_rule = "Gap-fill file because the LiveCharts queue file was missing or shorter than 150 pre-Day-0 closes"
        else:
            selected = queue_best or gap_best
            selection_rule = "Only available price file" if selected else "No price file"
        series_by_id[candidate_id] = {
            "files": parsed_files,
            "selected": selected,
            "selection_rule": selection_rule,
            "queue_prior": queue_best["prior"] if queue_best else None,
            "gap_prior": gap_best["prior"] if gap_best else None,
        }

    # Reproduce the reported count with the collection script's own definition.
    reproduced_200 = 0
    reproduced_150 = 0
    reproduced_ids_200: list[str] = []
    for row in queue:
        selected = series_by_id[row["candidate_id"]]["selected"]
        prior: int = selected["prior"] if selected else 0
        if prior >= PREFERRED_BUFFER:
            reproduced_200 += 1
            reproduced_ids_200.append(row["candidate_id"])
        if prior >= MIN_ANALYTICAL:
            reproduced_150 += 1
    reported_200_ids = {
        row["candidate_id"] for row in coverage.values() if row.get("at_least_200") == "YES"
    }
    gained = sorted(set(reproduced_ids_200) - reported_200_ids)
    lost = sorted(reported_200_ids - set(reproduced_ids_200))

    available_for_reparse = {
        candidate_id for candidate_id, info in series_by_id.items() if info["selected"]
    }
    reparse_ids = select_reparse_ids(queue, available_for_reparse)
    reparse_results: list[dict[str, object]] = []

    register_rows: list[Record] = []
    for row in queue:
        candidate_id = row["candidate_id"]
        event = register.get(candidate_id, {})
        info = series_by_id[candidate_id]
        selected = info["selected"]
        unreadable = any(item["error"] for item in info["files"]) and selected is None
        no_data = selected is None or not selected["rows"]
        record: Record = {
            "candidate_id": candidate_id,
            "offeree": row["offeree"],
            "historical_tidm": row["historical_ticker"],
            "verified_market": row["verified_market"],
            "verified_day0": row["verified_day0"],
            "market_data_provider": "",
            "raw_source_path": "",
            "processed_source_path": "",
            "source_url_or_reference": "",
            "identity_evidence_level": "UNVERIFIED",
            "identity_issue": "",
            "first_market_date": "",
            "last_market_date": "",
            "total_market_rows": "",
            "pre_day0_usable_sessions": "",
            "history_category": history_category(None, unreadable, True),
            "possible_unit_issue": "",
            "possible_corporate_action_issue": "",
            "day0_alignment_status": "",
            "training_window_available": "",
            "reference_window_available": "",
            "pre_event_window_available": "",
            "feature_warmup_history_available": "",
            "overlap_review_flag": "NO",
            "special_event_review_flag": "YES" if event.get("special_event_type_review") == "YES" else "NO",
            "internal_qc_status": "DATA_UNREADABLE" if unreadable else "NO_DATA",
            "qc_notes": "",
        }
        record.update(blank_counts())
        notes: list[str] = []
        review_reasons: list[str] = []

        if info["files"] and any(item["error"] for item in info["files"]):
            for item in info["files"]:
                if item["error"]:
                    add_issue(
                        issues, candidate_id=candidate_id, offeree=row["offeree"],
                        issue_category="DATA_UNREADABLE", issue_severity="HIGH",
                        affected_dates="", source_file=rel(item["path"]),
                        observed_values=item["error"],
                        explanation="The price file could not be read with the expected Date and OHLCV columns.",
                        human_review_required="YES",
                    )

        if selected is None or not selected["rows"]:
            if unreadable:
                record["history_category"] = "DATA_UNREADABLE"
                record["internal_qc_status"] = "DATA_UNREADABLE"
            else:
                record["history_category"] = "NO_DATA"
                record["internal_qc_status"] = "NO_DATA"
                record["pre_day0_usable_sessions"] = "0" if selected is not None else ""
            record["qc_notes"] = info["selection_rule"]
            if candidate_id in unavailable:
                notes.append("Listed in unavailable_after_all_sources.csv.")
                record["qc_notes"] = (record["qc_notes"] + " " + notes[-1]).strip()
            register_rows.append(record)
            continue

        rows: list[Row] = selected["rows"]
        path: Path = selected["path"]
        provider: str = selected["provider"] or "UNSTATED"
        record["market_data_provider"] = provider
        record["processed_source_path"] = rel(path)
        record["total_market_rows"] = str(len(rows))
        urls = [item["source_url"] for item in rows if item["source_url"]]
        unique_urls = list(dict.fromkeys(urls))
        record["source_url_or_reference"] = unique_urls[0] if len(unique_urls) == 1 else (
            f"{unique_urls[0]} (+{len(unique_urls) - 1} further page references)" if unique_urls else ""
        )
        notes.append(info["selection_rule"] + ".")
        if provider == "LiveCharts":
            record["possible_unit_issue"] = "PRICE_UNIT_UNCONFIRMED; VOLUME_UNIT_UNCONFIRMED"
        elif provider == "Stooq":
            record["possible_unit_issue"] = "STOOQ_PRICE_UNIT_UNCONFIRMED; STOOQ_VOLUME_NOT_A_SHARE_COUNT"

        # Identity from saved pages for the selected series.
        page_dirs = raw_dirs_for(candidate_id, path)
        pages: list[Page] = []
        for folder in page_dirs:
            pages.extend(scan_raw_pages(folder))
        identity_page_cache[candidate_id] = pages
        raw_path_text = "; ".join(rel(folder) for folder in page_dirs)
        record["raw_source_path"] = raw_path_text
        tickers: list[str] = [page["ticker"] for page in pages if page.get("ticker")]
        names: list[str] = [page["name"] for page in pages if page.get("name")]
        ticker_conflict = len(set(tickers)) > 1
        page_ticker = tickers[0] if tickers else ""
        page_name = names[0] if names else ""
        ticker_ok = bool(page_ticker) and page_ticker == row["historical_ticker"]
        if provider == "Stooq":
            # Stooq filenames drop a trailing stop. CABP.UK is not a company-name check.
            file_ticker: str = pages[0]["ticker"] if pages else ""
            historical_stem = row["historical_ticker"].rstrip(".").upper()
            ticker_ok = file_ticker.upper() == historical_stem
            name_grade = "NONE"
            identity = "UNVERIFIED"
            identity_issue = (
                f"Stooq file ticker {file_ticker or 'missing'} matches the TIDM stem only. "
                "No company name is stored in the Stooq file, so ticker agreement is not identity verification."
            )
        else:
            name_grade = grade_name(row["offeree"], page_name) if page_name else "NONE"
            identity = combine_identity(ticker_ok, name_grade, ticker_conflict)
            if not pages:
                identity_issue = "No saved source page was found for the selected price file."
            elif ticker_conflict:
                identity_issue = "Saved pages do not all carry the same ticker: " + ", ".join(sorted(set(tickers)))
            elif not ticker_ok:
                identity_issue = (
                    f"Page ticker {page_ticker or 'missing'} does not equal historical TIDM {row['historical_ticker']}."
                )
            elif name_grade == "NONE":
                identity_issue = f"Ticker matches, but the page name {page_name or 'missing'} does not confirm the offeree."
            elif name_grade == "PARTIAL":
                identity_issue = f"Ticker matches. Page name '{page_name}' only partly supports '{row['offeree']}'."
            else:
                identity_issue = f"Page name '{page_name}' and ticker {page_ticker} agree with the verified target."
        record["identity_evidence_level"] = identity
        record["identity_issue"] = identity_issue
        if identity != "STRONG":
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="IDENTITY_" + identity, issue_severity="HIGH" if identity == "UNVERIFIED" or ticker_conflict else "MEDIUM",
                affected_dates="", source_file=raw_path_text, observed_values=f"page_name={page_name}; page_ticker={page_ticker}",
                explanation=identity_issue, human_review_required="YES",
            )
            review_reasons.append("identity")
        if ticker_conflict:
            review_reasons.append("mixed_pages")

        # Navigation across saved LiveCharts pages.
        html_pages = [page for page in pages if page.get("html") is not None and page.get("path") and page["path"].suffix == ".html"]
        if html_pages:
            # Primary and alternative retrievals are separate folders. The same offset
            # in both is a second attempt, not a repeated page inside one series.
            by_folder: dict[Path, list[Page]] = {}
            for page in html_pages:
                by_folder.setdefault(page["path"].parent, []).append(page)
            for folder_pages in by_folder.values():
                offsets: list[int] = [page["offset"] for page in folder_pages]
                if len(offsets) != len(set(offsets)):
                    navigation_notes["repeated_offset"] += 1
                    add_issue(
                        issues, candidate_id=candidate_id, offeree=row["offeree"],
                        issue_category="REPEATED_SOURCE_PAGE", issue_severity="MEDIUM",
                        affected_dates="", source_file=raw_path_text,
                        observed_values="offsets " + ",".join(str(item) for item in sorted(offsets)),
                        explanation="More than one saved page in the same retrieval folder has the same LiveCharts start offset.",
                        human_review_required="YES",
                    )
                    review_reasons.append("repeated_page")
                ordered_offsets = sorted(set(offsets))
                if ordered_offsets:
                    expected = list(range(ordered_offsets[0], ordered_offsets[-1] + 1, 30))
                    if ordered_offsets != expected and ordered_offsets[0] in {0, 30}:
                        if any((later - earlier) != 30 for earlier, later in zip(ordered_offsets, ordered_offsets[1:])):
                            navigation_notes["skipped_offset"] += 1
                        add_issue(
                            issues, candidate_id=candidate_id, offeree=row["offeree"],
                            issue_category="SKIPPED_SOURCE_PAGE", issue_severity="LOW",
                            affected_dates="", source_file=raw_path_text,
                            observed_values="offsets " + ",".join(str(item) for item in ordered_offsets),
                            explanation="LiveCharts start offsets are not a continuous 30-row sequence. A page may have been skipped, or the final page stopped the crawl.",
                            human_review_required="NO",
                        )

        # Price and volume QC on the full saved series. Pass/fail uses pre-Day-0 rows.
        day0 = row["verified_day0"]
        day0_date = parse_iso(day0)
        pre_rows: list[Row] = []
        post_rows: list[Row] = []
        bad_dates: list[str] = []
        for item in rows:
            parsed_date = parse_iso(item["date"])
            if parsed_date is None:
                bad_dates.append(item["date"])
                continue
            if item["date"] < day0:
                pre_rows.append(item)
            elif item["date"] == day0:
                pre_rows.append(item)  # held aside below; counted separately
                pre_rows.pop()
                post_rows.append(item)
            else:
                post_rows.append(item)
        # The loop above is clumsy for the Day 0 row. Rebuild cleanly.
        pre_rows = [item for item in rows if item["date"] < day0 and parse_iso(item["date"])]
        day0_rows = [item for item in rows if item["date"] == day0]
        post_rows = [item for item in rows if item["date"] > day0 and parse_iso(item["date"])]
        if bad_dates:
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="UNPARSEABLE_DATE", issue_severity="HIGH",
                affected_dates=dates_text(bad_dates), source_file=rel(path),
                observed_values=dates_text(bad_dates),
                explanation="One or more dates could not be read as YYYY-MM-DD.",
                human_review_required="YES",
            )
            review_reasons.append("bad_dates")

        def field_counts(subset: list[Row]) -> dict[str, int]:
            counts = {
                "missing_open": 0, "missing_high": 0, "missing_low": 0, "missing_close": 0,
                "missing_volume": 0, "zero_volume": 0, "negative_volume": 0,
                "non_numeric_price": 0, "non_numeric_volume": 0,
                "nonpositive_price": 0, "ohlc_raw": 0, "ohlc_tol": 0,
            }
            for item in subset:
                for label, key in (("open", "missing_open"), ("high", "missing_high"), ("low", "missing_low"), ("close", "missing_close")):
                    text = item[label].strip()
                    if text == "":
                        counts[key] += 1
                    elif to_float(text) is None:
                        counts["non_numeric_price"] += 1
                    elif cast(float, to_float(text)) <= 0:
                        counts["nonpositive_price"] += 1
                volume_text = item["volume"].strip()
                if volume_text == "":
                    counts["missing_volume"] += 1
                elif to_float(volume_text) is None:
                    counts["non_numeric_volume"] += 1
                elif cast(float, to_float(volume_text)) < 0:
                    counts["negative_volume"] += 1
                elif to_float(volume_text) == 0:
                    counts["zero_volume"] += 1
                high = to_float(item["high"])
                low = to_float(item["low"])
                open_ = to_float(item["open"])
                close = to_float(item["close"])
                if high is not None and low is not None:
                    if high < low:
                        counts["ohlc_raw"] += 1
                    if high + OHLC_TOLERANCE < low:
                        counts["ohlc_tol"] += 1
                for probe in (open_, close):
                    if probe is None or high is None or low is None:
                        continue
                    if probe > high or probe < low:
                        counts["ohlc_raw"] += 1
                    if probe > high + OHLC_TOLERANCE or probe < low - OHLC_TOLERANCE:
                        counts["ohlc_tol"] += 1
            return counts

        full_counts = field_counts(rows)
        pre_counts = field_counts(pre_rows)
        record["missing_open_count"] = str(full_counts["missing_open"])
        record["missing_high_count"] = str(full_counts["missing_high"])
        record["missing_low_count"] = str(full_counts["missing_low"])
        record["missing_close_count"] = str(full_counts["missing_close"])
        record["missing_volume_count"] = str(full_counts["missing_volume"])
        record["zero_volume_count"] = str(full_counts["zero_volume"])
        record["negative_volume_count"] = str(full_counts["negative_volume"])

        date_groups: defaultdict[str, list[Row]] = defaultdict(list)
        for item in rows:
            date_groups[item["date"]].append(item)
        duplicate_dates = {key: values for key, values in date_groups.items() if len(values) > 1}
        conflict_dates: list[str] = []
        for key, values in duplicate_dates.items():
            signature = {
                (item["open"], item["high"], item["low"], item["close"], item["volume"])
                for item in values
            }
            if len(signature) > 1:
                conflict_dates.append(key)
        record["duplicate_date_count"] = str(len(duplicate_dates))
        record["ohlc_violation_count"] = str(full_counts["ohlc_tol"])
        if full_counts["ohlc_raw"] or full_counts["ohlc_tol"]:
            severity = "HIGH" if pre_counts["ohlc_tol"] else "LOW"
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="OHLC_INCONSISTENCY", issue_severity=severity,
                affected_dates="", source_file=rel(path),
                observed_values=(
                    f"raw_violations={full_counts['ohlc_raw']}; "
                    f"after_tolerance_{OHLC_TOLERANCE}={full_counts['ohlc_tol']}; "
                    f"pre_day0_after_tolerance={pre_counts['ohlc_tol']}"
                ),
                explanation=(
                    "High was below low, or open or close sat outside the high-low range. "
                    "The tolerance is 0.005 price units. Violations after Day 0 do not enter the pre-event count."
                ),
                human_review_required="YES" if pre_counts["ohlc_tol"] else "NO",
            )
            if pre_counts["ohlc_tol"]:
                review_reasons.append("ohlc")
        if pre_counts["nonpositive_price"] or pre_counts["non_numeric_price"]:
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="NONPOSITIVE_OR_NONNUMERIC_PRICE", issue_severity="HIGH",
                affected_dates="", source_file=rel(path),
                observed_values=f"nonpositive={pre_counts['nonpositive_price']}; non_numeric={pre_counts['non_numeric_price']}",
                explanation="A pre-Day-0 price is zero, negative, or not numeric. It was not treated as a usable session.",
                human_review_required="YES",
            )
            review_reasons.append("bad_price")
        if full_counts["negative_volume"] or pre_counts["non_numeric_volume"]:
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="VOLUME_INVALID", issue_severity="HIGH",
                affected_dates="", source_file=rel(path),
                observed_values=f"negative={full_counts['negative_volume']}; non_numeric={pre_counts['non_numeric_volume']}",
                explanation="Volume is negative or not numeric. Missing volume was left missing and was not replaced with zero.",
                human_review_required="YES",
            )
            review_reasons.append("bad_volume")
        if full_counts["zero_volume"]:
            share = full_counts["zero_volume"] / len(rows)
            severe = full_counts["zero_volume"] >= ZERO_VOLUME_REVIEW_COUNT and share >= ZERO_VOLUME_REVIEW_SHARE
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="ZERO_VOLUME", issue_severity="MEDIUM" if severe else "LOW",
                affected_dates="", source_file=rel(path),
                observed_values=f"zero_volume_rows={full_counts['zero_volume']}; share={share:.3f}",
                explanation=(
                    "Zero-volume rows are recorded as printed. They are not assumed to be suspensions, "
                    "and they were not created from blank cells. A share of at least 10 percent and at least "
                    "10 rows is left for review before volume features are built."
                ),
                human_review_required="YES" if severe else "NO",
            )
            if severe:
                review_reasons.append("zero_volume")
        if full_counts["missing_volume"]:
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="MISSING_VOLUME", issue_severity="MEDIUM" if pre_counts["missing_volume"] else "LOW",
                affected_dates="", source_file=rel(path),
                observed_values=f"missing_volume={full_counts['missing_volume']}; pre_day0={pre_counts['missing_volume']}",
                explanation="Volume is blank. It was not filled with zero.",
                human_review_required="YES" if pre_counts["missing_volume"] else "NO",
            )
            if pre_counts["missing_volume"]:
                review_reasons.append("missing_volume")
        if conflict_dates:
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="CONFLICTING_DUPLICATE_DATE", issue_severity="HIGH",
                affected_dates=dates_text(conflict_dates), source_file=rel(path),
                observed_values=f"{len(conflict_dates)} dates",
                explanation="The same trading date appears more than once with different OHLCV values.",
                human_review_required="YES",
            )
            review_reasons.append("duplicate_conflict")
        elif duplicate_dates:
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="DUPLICATE_DATE_SAME_VALUES", issue_severity="LOW",
                affected_dates=dates_text(list(duplicate_dates)), source_file=rel(path),
                observed_values=f"{len(duplicate_dates)} dates",
                explanation="Repeated dates carry the same OHLCV values. The usable history counts each date once.",
                human_review_required="NO",
            )

        # Usable pre-event sessions: unique weekday dates, positive numeric close, strictly before Day 0.
        usable_dates: list[str] = []
        seen_dates: set[str] = set()
        weekend_dates: list[str] = []
        fractional_volume = 0
        for item in sorted(pre_rows, key=lambda entry: entry["date"]):
            parsed_date = parse_iso(item["date"])
            close = to_float(item["close"])
            if parsed_date and parsed_date.weekday() >= 5:
                weekend_dates.append(item["date"])
                continue
            if close is None or close <= 0:
                continue
            if item["date"] in seen_dates:
                continue
            seen_dates.add(item["date"])
            usable_dates.append(item["date"])
            volume = to_float(item["volume"])
            if volume is not None and abs(volume - round(volume)) > 1e-6:
                fractional_volume += 1
        usable = len(usable_dates)
        record["pre_day0_usable_sessions"] = str(usable)
        record["history_category"] = history_category(usable, False, False)
        record["first_market_date"] = min(item["date"] for item in rows)
        record["last_market_date"] = max(item["date"] for item in rows)
        if weekend_dates:
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="WEEKEND_DATE", issue_severity="MEDIUM",
                affected_dates=dates_text(weekend_dates), source_file=rel(path),
                observed_values=f"{len(weekend_dates)} rows",
                explanation="A saved row falls on a Saturday or Sunday. It is excluded from the usable pre-event count.",
                human_review_required="YES",
            )
            review_reasons.append("weekend")
        if fractional_volume:
            record["possible_unit_issue"] = (record["possible_unit_issue"] + "; FRACTIONAL_VOLUME").strip("; ")
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="VOLUME_NOT_SHARE_COUNT", issue_severity="HIGH",
                affected_dates="", source_file=rel(path),
                observed_values=f"fractional_pre_day0_volumes={fractional_volume}",
                explanation="Volume contains fractions. A share count should be a whole number, so this field may be turnover or an adjusted quantity. It is not used as share volume.",
                human_review_required="YES",
            )
            review_reasons.append("fractional_volume")

        # Price jumps, possible splits, unit-scale breaks. Pre-event only for blocking.
        ordered_pre: list[Row] = []
        for day in usable_dates:
            matches = [item for item in pre_rows if item["date"] == day]
            ordered_pre.append(matches[0])
        jump_dates: list[str] = []
        unit_dates: list[str] = []
        split_dates: list[str] = []
        previous_close: float | None = None
        previous_date = ""
        for item in ordered_pre:
            close = to_float(item["close"])
            if previous_close not in (None, 0) and close not in (None, 0):
                ratio = close / previous_close
                open_ = to_float(item["open"])
                open_scaled = (
                    open_ is not None
                    and previous_close not in (None, 0)
                    and abs(open_ / previous_close - ratio) <= 0.15
                )
                if ratio >= 5 or ratio <= 0.2:
                    unit_dates.append(f"{previous_date}->{item['date']} ratio {ratio:.2f}")
                elif near_split(ratio) and open_scaled:
                    split_dates.append(f"{previous_date}->{item['date']} ratio {ratio:.2f}")
                elif ratio >= 1.5 or ratio <= (1 / 1.5):
                    jump_dates.append(f"{previous_date}->{item['date']} ratio {ratio:.2f}")
            if close not in (None, 0):
                previous_close = close
                previous_date = item["date"]
        if unit_dates:
            record["possible_unit_issue"] = (record["possible_unit_issue"] + "; UNIT_SCALE_DISCONTINUITY").strip("; ")
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="UNIT_SCALE_DISCONTINUITY", issue_severity="HIGH",
                affected_dates=dates_text([item.split(" ")[0] for item in unit_dates]),
                source_file=rel(path), observed_values="; ".join(unit_dates[:6]),
                explanation="A pre-Day-0 close changes by a factor of at least five. This may be a pence/pounds break, a corporate action, or a genuine move. It was not rescaled.",
                human_review_required="YES",
            )
            review_reasons.append("unit_scale")
        if split_dates:
            record["possible_corporate_action_issue"] = "POSSIBLE_SPLIT_OR_CONSOLIDATION: " + "; ".join(split_dates[:4])
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="POSSIBLE_CORPORATE_ACTION", issue_severity="MEDIUM",
                affected_dates=dates_text([item.split(" ")[0] for item in split_dates]),
                source_file=rel(path), observed_values="; ".join(split_dates[:6]),
                explanation="The close ratio is within 3 percent of a common split or consolidation factor, and the next open moves by a similar factor. This is not confirmed as a corporate action and prices were not adjusted.",
                human_review_required="YES",
            )
            review_reasons.append("corporate_action")
        else:
            record["possible_corporate_action_issue"] = "NONE_OBSERVED"
        # Fivefold breaks on or after Day 0 are recorded, but they do not enter the pre-event series.
        post_unit: list[str] = []
        previous_close = None
        previous_date = ""
        for item in sorted(day0_rows + post_rows, key=lambda entry: entry["date"]):
            close = to_float(item["close"])
            if previous_close not in (None, 0) and close not in (None, 0):
                ratio = close / previous_close
                if ratio >= 5 or ratio <= 0.2:
                    post_unit.append(f"{previous_date}->{item['date']} ratio {ratio:.2f}")
            if close not in (None, 0):
                previous_close = close
                previous_date = item["date"]
        if post_unit:
            record["possible_unit_issue"] = (record["possible_unit_issue"] + "; POST_DAY0_UNIT_SCALE").strip("; ")
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="POST_DAY0_UNIT_SCALE", issue_severity="LOW",
                affected_dates=dates_text([item.split(" ")[0] for item in post_unit]),
                source_file=rel(path), observed_values="; ".join(post_unit[:4]),
                explanation="A fivefold price break occurs on or after Day 0. Those rows are not part of the pre-event history. The break is recorded and was not rescaled.",
                human_review_required="NO",
            )
        if jump_dates:
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="LARGE_PRICE_MOVE", issue_severity="LOW",
                affected_dates=dates_text([item.split(" ")[0] for item in jump_dates]),
                source_file=rel(path), observed_values="; ".join(jump_dates[:6]),
                explanation="A pre-Day-0 close moves by at least 50 percent but not by a fivefold unit break. Large moves can be genuine, including around the announcement window, and are not treated as errors by themselves.",
                human_review_required="NO",
            )

        # Day 0 alignment and calendar gaps inside the analytical block.
        anchored_on_day0 = True
        if day0_rows:
            record["day0_alignment_status"] = "DAY0_ROW_PRESENT"
        elif day0_date and is_london_closed(day0_date):
            record["day0_alignment_status"] = "DAY0_NOT_A_LONDON_SESSION"
        elif usable_dates and day0_date:
            last_pre = cast(date, parse_iso(usable_dates[-1]))
            gap_days = missing_london_days(last_pre, day0_date)
            if not gap_days:
                record["day0_alignment_status"] = "PRIOR_SESSION_PRESENT_DAY0_ROW_ABSENT"
            else:
                record["day0_alignment_status"] = "GAP_BEFORE_DAY0"
                severe_gap = len(gap_days) >= 5
                add_issue(
                    issues, candidate_id=candidate_id, offeree=row["offeree"],
                    issue_category="GAP_BEFORE_DAY0", issue_severity="MEDIUM" if severe_gap else "LOW",
                    affected_dates=f"{usable_dates[-1]} -> {day0}", source_file=rel(path),
                    observed_values=f"{len(gap_days)} London sessions between last pre-event row and Day 0",
                    explanation="The verified Day 0 is a London session in this calendar, but the saved series stops earlier. Weekends and the embedded bank-holiday list were not counted as missing. A gap of five or more sessions is left for review. It is not labelled as a confirmed suspension.",
                    human_review_required="YES" if severe_gap else "NO",
                )
                if severe_gap:
                    review_reasons.append("day0_gap")
                    anchored_on_day0 = False
        else:
            record["day0_alignment_status"] = "NO_PRE_EVENT_SESSION"

        # Gaps inside the preferred 200 or available usable block.
        window_dates = [cast(date, parse_iso(day)) for day in usable_dates[-PREFERRED_BUFFER:]]
        internal_gaps: list[str] = []
        for earlier, later in zip(window_dates, window_dates[1:]):
            missed = missing_london_days(earlier, later)
            if len(missed) >= 5:
                internal_gaps.append(f"{earlier.isoformat()}->{later.isoformat()}: {len(missed)}")
        large_internal_gap = any(
            int(item.rsplit(": ", 1)[-1]) >= 20 for item in internal_gaps
        )
        if internal_gaps:
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="INTERNAL_CALENDAR_GAP",
                issue_severity="MEDIUM" if large_internal_gap else "LOW",
                affected_dates=dates_text(internal_gaps), source_file=rel(path),
                observed_values="; ".join(internal_gaps[:6]),
                explanation="At least five expected London sessions are absent inside the saved pre-event series. A hole of 20 or more sessions means the 150-session block is not a continuous pre-announcement history. This can be a suspension, an omitted page, or a calendar difference. No rows were inserted.",
                human_review_required="YES" if large_internal_gap else "NO",
            )
            if large_internal_gap:
                review_reasons.append("internal_gap")
                anchored_on_day0 = False

        record["pre_event_window_available"] = "YES" if usable >= 10 and anchored_on_day0 else "NO"
        record["reference_window_available"] = "YES" if usable >= 30 and anchored_on_day0 else "NO"
        record["training_window_available"] = "YES" if usable >= MIN_ANALYTICAL and anchored_on_day0 else "NO"
        warmup = max(usable - MIN_ANALYTICAL, 0)
        record["feature_warmup_history_available"] = "YES" if warmup >= WARMUP_SESSIONS and anchored_on_day0 else "NO"
        if usable >= MIN_ANALYTICAL and warmup < WARMUP_SESSIONS:
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="WARMUP_POLICY_UNDECIDED", issue_severity="MEDIUM",
                affected_dates="", source_file=rel(path),
                observed_values=f"usable={usable}; extra_beyond_150={warmup}",
                explanation="The case meets 150 pre-event sessions but has fewer than 20 further sessions. A 20-day rolling feature would use part of the training block unless a shorter warm-up is later accepted. No feature was calculated.",
                human_review_required="YES",
            )
            review_reasons.append("warmup")

        # Post-Day-0 rows exist only as alignment evidence.
        if post_rows or day0_rows:
            notes.append(
                f"Saved rows on or after Day 0: {len(day0_rows) + len(post_rows)}. They are excluded from the pre-event count."
            )

        if record["special_event_review_flag"] == "YES":
            add_issue(
                issues, candidate_id=candidate_id, offeree=row["offeree"],
                issue_category="SPECIAL_EVENT_CAPITAL_REDUCTION_TENDER", issue_severity="MEDIUM",
                affected_dates=day0, source_file=rel(path), observed_values=event.get("commencement_type", ""),
                explanation="The Panel commencement is a capital reduction and tender offer. Market data do not decide whether this meets the dissertation's takeover definition.",
                human_review_required="YES",
            )
            review_reasons.append("special_event")

        if usable < MIN_ANALYTICAL:
            record["internal_qc_status"] = "INSUFFICIENT_HISTORY"
        elif review_reasons:
            record["internal_qc_status"] = "REVIEW_REQUIRED"
        else:
            record["internal_qc_status"] = "PASS_INTERNAL_QC"
            notes.append(
                "Internal QC pass means the saved series is internally consistent under the stated rules. "
                "It does not confirm the price against another vendor, and the LiveCharts price unit remains unconfirmed."
            )
        record["qc_notes"] = " ".join(notes)
        record["_usable_dates"] = usable_dates
        record["_review_reasons"] = review_reasons
        record["_provider"] = provider
        record["_source_period"] = row["source_period"]
        record["_market_classification"] = row["market_classification"]
        record["_announcement_type"] = row["announcement_type"]
        record["_lifecycle"] = event.get("lifecycle_review_status", "")
        record["_isin"] = row["isin"]
        record["_prior_style"] = str(selected["prior"])
        register_rows.append(record)

    # Overlap after every window is known.
    by_id: dict[str, Record] = {row["candidate_id"]: row for row in register_rows}
    overlap_pairs: list[tuple[str, str, bool, str | bool | None, str | bool]] = []
    for left in register_rows:
        left_dates: list[str] = left.get("_usable_dates") or []
        if not left_dates:
            continue
        window_start = left_dates[-MIN_ANALYTICAL] if len(left_dates) >= MIN_ANALYTICAL else left_dates[0]
        for right in register_rows:
            if right["candidate_id"] <= left["candidate_id"]:
                continue
            same_isin: str | bool | None = left.get("_isin") and left.get("_isin") == right.get("_isin")
            same_ticker: str | bool = left["historical_tidm"] and left["historical_tidm"] == right["historical_tidm"]
            same_name = strip_legal(left["offeree"]) == strip_legal(right["offeree"])
            if not (same_isin or same_ticker or same_name):
                continue
            right_day: str = right["verified_day0"]
            contaminates: bool = window_start <= right_day <= left["verified_day0"]
            right_dates: list[str] = right.get("_usable_dates") or []
            if right_dates:
                right_start = right_dates[-MIN_ANALYTICAL] if len(right_dates) >= MIN_ANALYTICAL else right_dates[0]
                contaminates = contaminates or right_start <= left["verified_day0"] <= right["verified_day0"]
            if contaminates or same_isin or same_ticker:
                overlap_pairs.append((left["candidate_id"], right["candidate_id"], contaminates, same_isin, same_ticker))
    for left_id, right_id, contaminates, same_isin, same_ticker in overlap_pairs:
        reason: list[str] = []
        if same_isin:
            reason.append("same ISIN")
        if same_ticker:
            reason.append("same TIDM")
        if contaminates:
            reason.append("event date falls inside the other case's 150-session window")
        explanation = (
            "These are separate candidate IDs and were not merged. "
            + (", ".join(reason) if reason else "Related names.")
            + ". Overlap is a review flag, not an exclusion."
        )
        for candidate_id in (left_id, right_id):
            by_id[candidate_id]["overlap_review_flag"] = "YES"
            if contaminates and by_id[candidate_id]["internal_qc_status"] == "PASS_INTERNAL_QC":
                by_id[candidate_id]["internal_qc_status"] = "REVIEW_REQUIRED"
                by_id[candidate_id]["_review_reasons"].append("overlap")
        add_issue(
            issues, candidate_id=left_id, offeree=by_id[left_id]["offeree"],
            issue_category="OVERLAP_OR_REPEATED_TARGET", issue_severity="MEDIUM" if contaminates else "LOW",
            affected_dates=f"{by_id[left_id]['verified_day0']}; {by_id[right_id]['verified_day0']}",
            source_file="", observed_values=right_id,
            explanation=explanation, human_review_required="YES" if contaminates or same_isin or same_ticker else "NO",
        )

    # Raw-to-processed reparse of the deterministic sample.
    for candidate_id in reparse_ids:
        record = by_id[candidate_id]
        pages = identity_page_cache.get(candidate_id) or []
        html_pages = [page for page in pages if page.get("html")]
        selected = series_by_id[candidate_id]["selected"]
        if not html_pages or not selected:
            reparse_results.append({
                "candidate_id": candidate_id,
                "pages": len(html_pages),
                "parsed_rows": 0,
                "disagreements": 0,
                "note": "No HTML page to reparse" if not html_pages else "No selected series",
            })
            continue
        parsed: list[Row] = []
        for page in html_pages:
            for item in parse_html_rows(page["html"]):
                item["source_url"] = page["url"]
                parsed.append(item)
        collapsed: dict[str, Row] = {}
        conflict = 0
        for item in parsed:
            previous = collapsed.get(item["date"])
            if previous is None:
                collapsed[item["date"]] = item
                continue
            if any(previous[field] != item[field] for field in ("open", "high", "low", "close", "volume")):
                conflict += 1
        processed: dict[str, Row] = {item["date"]: item for item in selected["rows"]}
        disagreements: list[str] = []
        for day, item in collapsed.items():
            saved = processed.get(day)
            if saved is None:
                continue
            for field in ("open", "high", "low", "close", "volume"):
                left = to_float(item[field])
                right = to_float(saved[field])
                if left is None and right is None:
                    continue
                if left is None or right is None or abs(left - right) > max(OHLC_TOLERANCE, 1e-6 * max(abs(right), 1)):
                    disagreements.append(f"{day} {field} page={item[field]} file={saved[field]}")
                    break
        missing_in_file = [day for day in collapsed if day not in processed]
        extra_in_file = [day for day in processed if day not in collapsed]
        reparse_results.append({
            "candidate_id": candidate_id,
            "pages": len(html_pages),
            "parsed_rows": len(parsed),
            "unique_dates": len(collapsed),
            "page_conflicts": conflict,
            "disagreements": len(disagreements),
            "examples": disagreements[:3],
            "dates_only_on_pages": len(missing_in_file),
            "dates_only_in_file": len(extra_in_file),
            "note": "",
        })
        if disagreements or conflict:
            add_issue(
                issues, candidate_id=candidate_id, offeree=record["offeree"],
                issue_category="RAW_PROCESSED_DISAGREEMENT", issue_severity="HIGH",
                affected_dates=dates_text([item.split(" ")[0] for item in disagreements]),
                source_file=record["processed_source_path"],
                observed_values="; ".join(disagreements[:3]),
                explanation="Reparsing the saved HTML with the collection-page row pattern did not match the processed CSV.",
                human_review_required="YES",
            )
            if record["internal_qc_status"] == "PASS_INTERNAL_QC":
                record["internal_qc_status"] = "REVIEW_REQUIRED"

    # Stooq raw comparison for the one Stooq series, if present.
    stooq_note = "No Stooq series was selected."
    stooq_record = by_id.get("CAND0466")
    stooq_raw = GF_RAW / "Stooq" / "CAND0466"
    if stooq_record and stooq_raw.exists() and series_by_id["CAND0466"]["selected"]:
        raw_rows: dict[str, list[str]] = {}
        for text_path in stooq_raw.glob("*.txt"):
            lines = text_path.read_text(encoding="utf-8", errors="replace").splitlines()[1:]
            for line in lines:
                parts = line.split(",")
                if len(parts) < 9:
                    continue
                iso = f"{parts[2][0:4]}-{parts[2][4:6]}-{parts[2][6:8]}"
                raw_rows[iso] = parts
        saved_rows: dict[str, Row] = {item["date"]: item for item in series_by_id["CAND0466"]["selected"]["rows"]}
        mismatches = 0
        for day, parts in raw_rows.items():
            saved = saved_rows.get(day)
            if saved is None:
                mismatches += 1
                continue
            for index, field in ((4, "open"), (5, "high"), (6, "low"), (7, "close"), (8, "volume")):
                if abs((to_float(parts[index]) or 0) - (to_float(saved[field]) or 0)) > 1e-6:
                    mismatches += 1
                    break
        stooq_note = (
            f"CAND0466 Stooq raw text rows {len(raw_rows)}, processed rows {len(saved_rows)}, "
            f"value or coverage mismatches {mismatches}."
        )

    # History and short-case tables.
    history_rows: list[Row] = []
    short_rows: list[Row] = []
    for record in register_rows:
        event = register.get(record["candidate_id"], {})
        queue_row = next(item for item in queue if item["candidate_id"] == record["candidate_id"])
        usable_text: str = record["pre_day0_usable_sessions"]
        history_rows.append({
            "candidate_id": record["candidate_id"],
            "offeree": record["offeree"],
            "historical_tidm": record["historical_tidm"],
            "verified_day0": record["verified_day0"],
            "source_period": queue_row["source_period"],
            "market_classification": queue_row["market_classification"],
            "provider": record["market_data_provider"],
            "pre_day0_usable_sessions": usable_text,
            "prior_style_numeric_closes": record.get("_prior_style", ""),
            "history_category": record["history_category"],
            "training_window_available": record["training_window_available"],
            "reference_window_available": record["reference_window_available"],
            "pre_event_window_available": record["pre_event_window_available"],
            "feature_warmup_history_available": record["feature_warmup_history_available"],
            "internal_qc_status": record["internal_qc_status"],
        })
        usable_value = int(usable_text) if str(usable_text).isdigit() else 0
        if record["history_category"] != "HISTORY_200_PLUS":
            attempted = ""
            if record["candidate_id"] in unavailable:
                attempted = unavailable[record["candidate_id"]].get("tried_sources", "")
            elif record["candidate_id"] in gf_summary:
                attempted = gf_summary[record["candidate_id"]].get("retrieval_notes", "")
            elif record["candidate_id"] in lc_summary:
                attempted = lc_summary[record["candidate_id"]].get("retrieval_notes", "")
            if record["history_category"] == "NO_DATA":
                short_class = "NO_DATA"
            elif record["history_category"] == "DATA_UNREADABLE":
                short_class = "DATA_UNREADABLE"
            elif record["history_category"] == "HISTORY_150_TO_199":
                short_class = "HISTORY_150_TO_199"
            else:
                short_class = "HISTORY_BELOW_150" if usable_value > 0 or record["processed_source_path"] else "NO_DATA"
            if record["historical_tidm"].endswith(".") and not record["processed_source_path"]:
                short_class = "MAPPING_UNRESOLVED"
            short_rows.append({
                "candidate_id": record["candidate_id"],
                "offeree": record["offeree"],
                "historical_tidm": record["historical_tidm"],
                "verified_market": record["verified_market"],
                "verified_day0": record["verified_day0"],
                "market_classification": queue_row["market_classification"],
                "max_pre_day0_usable_sessions": usable_text if usable_text != "" else "0",
                "history_category": record["history_category"],
                "short_case_class": short_class,
                "partial_series": "YES" if record["processed_source_path"] else "NO",
                "sources_attempted": attempted,
                "identity_evidence_level": record["identity_evidence_level"],
                "mapping_note": record["identity_issue"],
                "day0_anchor": "verified_day0",
            })

    # Drop helper keys before writing the register.
    public_rows: list[Row] = []
    for record in register_rows:
        public_rows.append({field: record.get(field, "") for field in REGISTER_FIELDS})

    write_dicts(OUT / "market_data_quality_register.csv", public_rows, REGISTER_FIELDS)
    write_dicts(OUT / "market_data_qc_issues.csv", issues, ISSUE_FIELDS)
    write_dicts(
        OUT / "market_data_history_summary.csv",
        history_rows,
        list(history_rows[0].keys()) if history_rows else ["candidate_id"],
    )
    short_fields = list(short_rows[0].keys()) if short_rows else ["candidate_id"]
    write_dicts(OUT / "missing_and_short_market_data_review.csv", short_rows, short_fields)

    status_counts = Counter(row["internal_qc_status"] for row in public_rows)
    history_counts = Counter(row["history_category"] for row in public_rows)
    identity_counts = Counter(row["identity_evidence_level"] for row in public_rows)
    frame = pd.DataFrame(history_rows)
    frame["usable"] = pd.to_numeric(frame["pre_day0_usable_sessions"], errors="coerce")
    frame["history_band"] = np.where(
        frame["history_category"] == "HISTORY_200_PLUS",
        "200 or more",
        np.where(frame["history_category"] == "HISTORY_150_TO_199", "150 to 199", "below 150 or no usable history"),
    )
    frame["market_group"] = frame["market_classification"].map(market_group)
    frame["lifecycle"] = [register[row["candidate_id"]].get("lifecycle_review_status", "") for row in history_rows]

    def crosstab(column: str) -> pd.DataFrame:
        table = pd.crosstab(frame[column], frame["history_band"], dropna=False)
        for band in ("200 or more", "150 to 199", "below 150 or no usable history"):
            if band not in table.columns:
                table[band] = 0
        table = table[["200 or more", "150 to 199", "below 150 or no usable history"]]
        table["All"] = table.sum(axis=1)
        return table.sort_index()

    year_table = crosstab("source_period")
    market_table = crosstab("market_group")
    life_table = crosstab("lifecycle")

    def markdown_table(table: pd.DataFrame) -> str:
        headers = ["Group"] + list(table.columns)
        lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
        for index, values in table.iterrows():
            cells = [str(index)] + [str(int(value)) for value in values]
            lines.append("| " + " | ".join(cells) + " |")
        return "\n".join(lines)

    def ids_with(predicate: Callable[[Row], bool]) -> list[str]:  # pyright: ignore[reportUnusedFunction]
        return [row["candidate_id"] for row in public_rows if predicate(row)]

    major_ohlc = [
        issue for issue in issues
        if issue["issue_category"] == "OHLC_INCONSISTENCY" and issue["issue_severity"] == "HIGH"
    ]
    major_volume = [
        issue for issue in issues
        if issue["issue_category"] in {"VOLUME_INVALID", "VOLUME_NOT_SHARE_COUNT", "ZERO_VOLUME", "MISSING_VOLUME"}
        and issue["issue_severity"] in {"HIGH", "MEDIUM"}
    ]
    identity_concerns = [
        row for row in public_rows
        if row["identity_evidence_level"] != "STRONG" and row["history_category"] == "HISTORY_200_PLUS"
    ]
    unit_cases = [row for row in public_rows if "UNIT_SCALE" in row["possible_unit_issue"] or "FRACTIONAL" in row["possible_unit_issue"]]
    corporate_cases = [row for row in public_rows if row["possible_corporate_action_issue"].startswith("POSSIBLE")]
    day0_concerns = [row for row in public_rows if row["day0_alignment_status"] == "GAP_BEFORE_DAY0"]
    reparse_bad = [item for item in reparse_results if item.get("disagreements") or item.get("page_conflicts")]
    special_rows = [row for row in public_rows if row["special_event_review_flag"] == "YES"]
    contaminating = [pair for pair in overlap_pairs if pair[2]]

    short_classes = Counter(row["short_case_class"] for row in short_rows)
    recoverable = [row for row in short_rows if row["short_case_class"] == "HISTORY_150_TO_199"]

    retrieval_livecharts = log_date(LC_LOG)
    retrieval_gap = log_date(GF_LOG)
    reported_200 = sum(1 for row in coverage.values() if row.get("at_least_200") == "YES")
    reported_150 = sum(1 for row in coverage.values() if row.get("at_least_150") == "YES")

    def example_list(rows: list[Row], limit: int = 12) -> str:
        if not rows:
            return "None."
        parts: list[str] = []
        for row in rows[:limit]:
            parts.append(
                f"{row['candidate_id']} {row.get('offeree', '')} ({row.get('observed_values') or row.get('identity_evidence_level') or row.get('possible_unit_issue') or ''})"
            )
        suffix = "" if len(rows) <= limit else f" Plus {len(rows) - limit} further cases in the issues register."
        return "; ".join(parts) + "." + suffix

    discrepancy_text = (
        f"The collection coverage file records {reported_200} cases with at least 200 pre-Day-0 numeric closes, "
        f"and {reported_150} with at least 150. Recounting the same numeric-close definition from the price files, "
        f"using the collection rule that keeps a LiveCharts queue file once it has 150 such closes, gives "
        f"{reproduced_200} at or above 200 and {reproduced_150} at or above 150."
    )
    if gained or lost:
        discrepancy_text += (
            f" IDs in the file recount but not in the coverage flag: {', '.join(gained) or 'none'}. "
            f"IDs in the coverage flag but not in the file recount: {', '.join(lost) or 'none'}."
        )
    else:
        discrepancy_text += " The case IDs match the coverage file. No case was added or removed to force that result."

    usable_200 = history_counts["HISTORY_200_PLUS"]
    usable_150 = history_counts["HISTORY_150_TO_199"]
    usable_below = history_counts["HISTORY_BELOW_150"]
    no_data = history_counts["NO_DATA"]
    unreadable = history_counts["DATA_UNREADABLE"]

    report = f"""# Market-data quality audit

Audit date: {date.today().isoformat()}. This is a read-only quality-assurance report. It does not decide the final analytical sample, and it does not construct features or fit a model.

## 1. Purpose and scope

The audit sits between market-data collection and the later statistical and machine-learning work. It asks whether the saved daily open, high, low, close and volume files can support that work. The population is the provisional London queue of ordinary-share targets. A place in that queue is not final eligibility.

The questions are:

- whether the reported history counts can be reproduced from the price files;
- whether the prices and volumes are internally consistent;
- whether each series can be tied to the verified takeover target;
- whether the pre-announcement history covers the planned windows;
- which cases still need a human decision;
- whether any shorter series still meets the 150-session minimum;
- which methodological choices remain open.

Verified facts below come from the saved files and the frozen event register. Automated QC observations are the checks in `05_Code/15_market_quality.py`. Unresolved points are stated as such. Nothing in this audit changes Day 0, a ticker, or an event-verification status.

## 2. Input files and source hierarchy

The event register is the authority for the company, the historical TIDM, the market and Day 0. The queue and the scope register are the authority for membership of the London price-and-volume population. Price files are evidence of what was saved. They are not a reason to change the event record.

| Role | Path | SHA-256 |
| --- | --- | --- |
| Provisional queue | `{rel(QUEUE_PATH)}` | `{input_hashes['queue']}` |
| Event register | `{rel(REGISTER_PATH)}` | `{input_hashes['register']}` |
| Scope register | `{rel(SCOPE_PATH)}` | `{input_hashes['scope']}` |
| Prior coverage file | `{rel(COVERAGE_PATH)}` | `{input_hashes['coverage']}` |

Price files were read from `{rel(LC_PROCESSED)}` and `{rel(GF_PROCESSED)}`. Raw LiveCharts pages were read from `{rel(LC_RAW)}`. Gap-fill pages and the Stooq text copy were read from `{rel(GF_RAW)}`.

Where a LiveCharts queue file already has at least 150 pre-Day-0 numeric closes, that file is the series used for QC. That is the rule in the gap-fill script. Otherwise the longest available gap-fill file is used. The usable-session count in this audit is stricter than that earlier numeric-close count: a usable session is a unique Monday-to-Friday date, strictly before the verified Day 0, with a positive numeric close. Weekend rows, non-positive closes and repeated dates are not counted twice. Rows on or after Day 0 are kept for alignment only.

The London session calendar used for gaps is the England and Wales bank-holiday list embedded in the collection script, extended through 2018. It is not an official exchange calendar file. A missing weekday is therefore a possible omission or suspension, not a confirmed suspension.

Link checks against the queue: {len(link_problems)} problems. {" ".join(link_problems) if link_problems else "Every queued ID is in the event register, is VERIFIED, has the same Day 0 and historical TIDM, and is classified as a London line."}

Orphan price files whose candidate ID is not in the queue: {len(orphan_files)}. {" ".join(orphan_files) if orphan_files else "None were accepted as queue cases."}

Panel offer-period start and verified Day 0 differ for {len(panel_day0_diff)} queued cases. The history counts use `verified_day0` only. The Panel date was not used as a substitute. Those IDs are: {", ".join(panel_day0_diff)}.

## 3. Data provenance

LiveCharts retrieval is logged as {retrieval_livecharts or "date not stated"}. Gap-fill retrieval is logged as {retrieval_gap or "date not stated"}. The providers named in the saved files are LiveCharts and, for one case, Stooq. No selected series is labelled Yahoo.

The deep LiveCharts folder contains {raw_html_count} HTML pages and {raw_url_count} URL sidecar files across {raw_candidate_dirs} candidate folders. Together those files are the archive previously described as about 6,100 raw files. They are not 6,100 HTML pages. Gap-fill LiveCharts folders add {gf_html_count} further HTML pages.

Page titles and table headings were read for every saved HTML page of the selected series. Start offsets were checked for repeated pages and for breaks in the 30-row step. Repeated offsets found: {navigation_notes['repeated_offset']}. Offset sequences that skip a 30-row step: {navigation_notes['skipped_offset']}. A skipped step is recorded as a low-severity note. It can be the end of a crawl rather than a missing page, so it does not by itself fail internal QC.

A deterministic sample of {len(reparse_ids)} cases was reparsed. The sample takes the first available case in each study-year and market-classification cell, then adds the punctuation TIDMs, the Stooq case, and gap-fill cases that used a looser name match. The parser is the same date and OHLC pattern as the collection scripts. It was copied into this audit so the check does not execute the download code.

Reparse disagreements: {len(reparse_bad)} of {len(reparse_results)} sampled cases. {"No sampled page disagreed with the processed file on date, open, high, low, close or volume." if not reparse_bad else "Disagreements are listed in market_data_qc_issues.csv under RAW_PROCESSED_DISAGREEMENT."}

{stooq_note}

LiveCharts pages label the columns Date, Open, High, Low, Close and Volume. They do not state whether price is in pence or pounds, or whether volume is shares traded or turnover. Every LiveCharts series is therefore marked `PRICE_UNIT_UNCONFIRMED` and `VOLUME_UNIT_UNCONFIRMED`. No series was multiplied or divided by 100.

## 4. Independently recalculated coverage

The queue has {len(public_rows)} rows and {len(set(queue_ids))} unique candidate IDs.

{discrepancy_text}

The usable-session definition, which drops weekends, non-positive closes and duplicate dates, gives:

| History category | Cases |
| --- | ---: |
| HISTORY_200_PLUS | {usable_200} |
| HISTORY_150_TO_199 | {usable_150} |
| HISTORY_BELOW_150 | {usable_below} |
| NO_DATA | {no_data} |
| DATA_UNREADABLE | {unreadable} |
| Total | {sum(history_counts.values())} |

The 200-session figure is a preferred buffer. It is not an exclusion rule. Cases with 150 to 199 usable sessions remain in the review set for a later decision. They are not rejected by this audit.

## 5. Historical identifier matching

Identity is graded from the saved source page, not from the ticker alone.

- `STRONG`: the page ticker equals the historical TIDM, including any full stop, and the page company name supports the offeree.
- `PARTIAL`: the ticker matches but the name is only a partial or renamed match, or the name matches and the ticker does not.
- `UNVERIFIED`: there is no usable page, the pages disagree, or the only evidence is a ticker or a vendor symbol.

A relaxed name match in the gap-fill log is not upgraded to `STRONG` unless the saved page itself supports the offeree.

| Identity level | Cases |
| --- | ---: |
| STRONG | {identity_counts['STRONG']} |
| PARTIAL | {identity_counts['PARTIAL']} |
| UNVERIFIED | {identity_counts['UNVERIFIED']} |

Among cases with at least 200 usable sessions, {len(identity_concerns)} do not have strong identity evidence. Examples: {example_list(identity_concerns)}

Punctuation-bearing TIDMs were compared exactly. `AA.` is not accepted as `AA`, and `DX.` is not accepted as `DX`, unless the saved page prints the same characters.

## 6. OHLC quality

The tolerance for a rounding difference is {OHLC_TOLERANCE} price units. A raw violation is any high below low, or any open or close outside the high-low range. The register stores the count that remains after the tolerance.

Cases with a pre-Day-0 violation after that tolerance: {len(major_ohlc)}. {example_list(major_ohlc)}

Non-positive or non-numeric pre-Day-0 prices are excluded from the usable count and are listed as issues. They were not replaced.

Large moves of at least 50 percent, but below a fivefold jump, are recorded as observations. They are not treated as data errors. March 2020 and the days around an announcement can move by that much.

## 7. Trading-volume quality

Blank volume stays blank. It is not written as zero. A printed zero stays a zero and is not interpreted as a suspension.

Medium or high volume issues: {len(major_volume)} grouped issue rows. The main patterns are blocks of printed zero-volume days, any negative or non-numeric volume, and fractional Stooq volume. {example_list(major_volume)}

Stooq volume for the one Stooq series is fractional. That cannot be a count of shares. It is flagged as not share volume and is not converted.

## 8. Trading dates and Day 0

Dates were parsed as YYYY-MM-DD. Usable history is strictly before verified Day 0. The {len(panel_day0_diff)} cases whose Panel offer-period start differs from Day 0 still use the verified Day 0.

| Day 0 alignment | Cases |
| --- | ---: |
| Day 0 row present | {sum(row['day0_alignment_status']=='DAY0_ROW_PRESENT' for row in public_rows)} |
| Day 0 is not a London session in this calendar | {sum(row['day0_alignment_status']=='DAY0_NOT_A_LONDON_SESSION' for row in public_rows)} |
| Prior session present, Day 0 row absent | {sum(row['day0_alignment_status']=='PRIOR_SESSION_PRESENT_DAY0_ROW_ABSENT' for row in public_rows)} |
| Gap before Day 0 | {sum(row['day0_alignment_status']=='GAP_BEFORE_DAY0' for row in public_rows)} |
| No pre-event session | {sum(row['day0_alignment_status']=='NO_PRE_EVENT_SESSION' for row in public_rows)} |

A gap of five or more London sessions before Day 0 is a review item. It is not called a suspension. Affected cases include: {", ".join(row['candidate_id'] + ' ' + row['offeree'] for row in day0_concerns[:15]) or "none"}.

## 9. Required history windows

The planned order is 120 training sessions, then 20 reference sessions, then the final 10 sessions before Day 0. That is 150 usable sessions before any extra warm-up. A further 20 sessions are treated here as enough for a 20-day rolling window to be formed before the training block, without using a date after Day 0. That warm-up length is a working rule for this audit because the protocol has not fixed it. Cases with 150 to 169 sessions stay in review for that reason.

| Window | Cases with the window available |
| --- | ---: |
| Final 10 pre-announcement sessions | {sum(row['pre_event_window_available']=='YES' for row in public_rows)} |
| Preceding 20-session reference block | {sum(row['reference_window_available']=='YES' for row in public_rows)} |
| 120-session training block inside the 150 | {sum(row['training_window_available']=='YES' for row in public_rows)} |
| At least 20 further sessions for warm-up | {sum(row['feature_warmup_history_available']=='YES' for row in public_rows)} |

No rolling feature was calculated.

## 10. Corporate actions and price units

No local corporate-action file was found, so none was applied. A possible split or consolidation is recorded only when a pre-Day-0 close ratio sits within 3 percent of a common factor and the next open moves in a similar way. These are hypotheses, not confirmed actions. Prices were not adjusted.

Cases with that pattern: {len(corporate_cases)}. {example_list(corporate_cases)}

Cases with a fivefold pre-Day-0 price break, or with fractional volume: {len(unit_cases)}. {example_list(unit_cases)}

The provider-level price unit remains unconfirmed for LiveCharts. That uncertainty is not the same as a proven pence-to-pounds error inside a series. A series is marked with a unit-scale discontinuity only where the saved closes themselves jump by a factor of five or more.

## 11. Special events and overlap

CAND0280 Holders Technology and CAND0304 Gama Aviation are in the London queue because their verified market is AIM. Both remain capital-reduction and tender-offer cases. Their market data do not decide that question. Special-event flag is YES for: {", ".join(row['candidate_id'] + ' ' + row['offeree'] for row in special_rows) or "none"}.

Repeated targets were not merged. Related pairs, by ISIN, TIDM or the same normalised name: {len(overlap_pairs)}. Pairs whose Day 0 falls inside the other case's 150-session window: {len(contaminating)}.

Examples: {"; ".join(left + " / " + right for left, right, *_rest in overlap_pairs[:12]) or "none"}.

## 12. Missing and short cases

The earlier unavailable file has {len(unavailable)} rows. This audit's below-200 file has {len(short_rows)} rows, because membership follows the usable-session recount rather than the earlier file. Classes:

| Short-case class | Cases |
| --- | ---: |
| HISTORY_150_TO_199 | {short_classes['HISTORY_150_TO_199']} |
| HISTORY_BELOW_150 | {short_classes['HISTORY_BELOW_150']} |
| NO_DATA | {short_classes['NO_DATA']} |
| MAPPING_UNRESOLVED | {short_classes['MAPPING_UNRESOLVED']} |
| DATA_UNREADABLE | {short_classes['DATA_UNREADABLE']} |

Cases that miss the preferred 200-session buffer but still have 150 to 199 usable sessions: {", ".join(row['candidate_id'] + ' ' + row['offeree'] + ' (' + row['max_pre_day0_usable_sessions'] + ')' for row in recoverable) or "none"}. They are not excluded.

No new provider was searched and no file was downloaded.

## 13. Possible coverage bias

These are counts, not a test of significance. Missingness may be concentrated without any claim that the market or the year caused it.

### By Panel reporting year

{markdown_table(year_table)}

### By market group

{markdown_table(market_table)}

### By firm-offer progression group

{markdown_table(life_table)}

## 14. Cases requiring further investigation

Internal status totals:

| Internal QC status | Cases |
| --- | ---: |
| PASS_INTERNAL_QC | {status_counts['PASS_INTERNAL_QC']} |
| REVIEW_REQUIRED | {status_counts['REVIEW_REQUIRED']} |
| INSUFFICIENT_HISTORY | {status_counts['INSUFFICIENT_HISTORY']} |
| NO_DATA | {status_counts['NO_DATA']} |
| DATA_UNREADABLE | {status_counts['DATA_UNREADABLE']} |
| Total | {sum(status_counts.values())} |

`PASS_INTERNAL_QC` requires strong page identity, no conflicting duplicate dates, no pre-Day-0 OHLC violation after the tolerance, no invalid price or volume, no fivefold unit break, no split-like ratio, fewer than the stated zero-volume review threshold, at least 150 usable sessions, at least 20 further sessions for warm-up, and no contaminating overlap or open special-event question.

That pass is internal consistency only. It is not external price validation, and it is not final eligibility. `REVIEW_REQUIRED` was not converted into a pass.

The issues file groups repeated problems. It does not list every zero-volume day as its own row. Counts remain on the case register.

## 15. Readiness

The market-data stage is not ready for a final eligibility decision. History has been measured, but identity is not strong for every long series, the LiveCharts price and volume units are still unconfirmed, possible corporate actions have not been confirmed or adjusted, two special-event cases remain open, and overlap flags have not been decided. Final eligibility stays undecided.

The dataset is not ready for feature engineering. Returns would depend on a price unit and on an adjustment policy that this audit deliberately does not set. Volume features would depend on share-count volume, which is unconfirmed on LiveCharts and not established for the fractional Stooq series. No feature, Welch test, Isolation Forest or matched control was run.

## 16. Recommended next step

The next step is a short methodological decision, before any cleaning:

1. Confirm, from a primary source, whether these LiveCharts prices are in pence and whether volume is shares traded.
2. Decide the corporate-action policy for the flagged ratios, without silent rescaling.
3. Decide whether 150 to 199 sessions, and series with only 150 to 169 sessions, stay in the study.
4. Review the partial and unverified identities, the special-event pair, and the contaminating overlaps.
5. Only after those decisions, build a separate adjusted file. Do not overwrite the raw or processed files audited here.

## Status reconciliation

Queue IDs: {len(queue_ids)}. Register rows written: {len(public_rows)}. Unique register IDs: {len({row['candidate_id'] for row in public_rows})}. History categories sum to {sum(history_counts.values())}. Internal statuses sum to {sum(status_counts.values())}.
"""

    (OUT / "MARKET_DATA_FULL_QC_AUDIT.md").write_text(report, encoding="utf-8")
    print(f"queue {len(public_rows)}")
    print(f"history {dict(history_counts)}")
    print(f"status {dict(status_counts)}")
    print(f"identity {dict(identity_counts)}")
    print(f"reproduced_prior_style_200 {reproduced_200} reported {reported_200}")
    print(f"reparse_bad {len(reparse_bad)} of {len(reparse_results)}")
    print(f"issues {len(issues)}")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
