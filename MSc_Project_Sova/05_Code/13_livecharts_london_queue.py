#!/usr/bin/env python3
"""Deep LiveCharts retrieval for the provisional London market-data queue.

Reads the 289-case provisional queue. Paginates historic pages by start-offset
until about 200 pre-Day-0 sessions are collected (or the history ends).
Supports resume: completed cases in the summary are skipped; partial raw HTML
is reused and extended. Does not edit event verification, eligibility rules,
features, Welch test, or Isolation Forest.
"""

from __future__ import annotations

import csv
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from typing import TypedDict

ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT / "04_Clean_Data" / "Market_Data_Eligibility" / "provisional_london_market_data_queue.csv"
RAW_DIR = ROOT / "03_Raw_Data" / "Market_Data" / "LiveCharts_London_Queue"
PROCESSED_DIR = ROOT / "04_Clean_Data" / "Market_Data" / "LiveCharts_London_Queue"
SUMMARY_PATH = PROCESSED_DIR / "livecharts_london_queue_qc_summary.csv"
LOG_PATH = PROCESSED_DIR / "livecharts_london_queue_retrieval_log.txt"
PROGRESS_PATH = PROCESSED_DIR / "livecharts_london_queue_progress.json"

USER_AGENT = "MSc-dissertation-market-data-pilot/1.0 (academic research; public pages only)"
REQUEST_DELAY_SECONDS = 1.0
TIMEOUT_SECONDS = 30
MAX_PAGES = 100
TARGET_PRE_DAY0 = 200
BASE = "https://www.livecharts.co.uk/share_prices/"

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
MORE_RE = re.compile(r'href="(\./historic-data-[^"]+)"', re.I)
STOPWORDS = {"plc", "limited", "ltd", "group", "the", "and", "company", "holdings"}

SUMMARY_FIELDS = [
    "candidate_id", "offeree", "isin", "historical_tidm", "verified_day0",
    "market_classification", "livecharts_page", "page_name", "page_ticker",
    "identity_ok", "pages", "first_date", "last_date", "total_rows",
    "pre_day0_sessions", "at_least_150", "at_least_200", "day0_present",
    "missing_open", "missing_high", "missing_low", "missing_close", "missing_volume",
    "zero_volume", "duplicate_dates", "high_below_low", "close_above_high",
    "close_below_low", "nonpositive_prices", "jump_notes", "unit_notes",
    "gap_notes", "retrieval_notes", "major_qc_issue", "pilot_qc_status",
]

# One parsed price row (Date, Open, High, ... source_url), all as text.
PriceRow = dict[str, str]
# One row of the QC summary CSV. Counts are int when freshly calculated and
# text when read back from the saved summary.
SummaryRow = dict[str, str | int]


class CaseResult(TypedDict):
    """What download_case returns for one candidate."""

    pages: list[tuple[str, str]]
    rows: list[PriceRow]
    blocked: bool
    identity: bool
    page_name: str
    page_ticker: str
    notes: str


def log(lines: list[str], message: str) -> None:
    lines.append(message)
    print(message, flush=True)


def fetch(url: str) -> tuple[int | str, str, bytes]:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return response.status, response.geturl(), response.read()
    except urllib.error.HTTPError as exc:
        body = exc.read() if exc.fp else b""
        return exc.code, url, body
    except Exception as exc:  # noqa: BLE001
        return type(exc).__name__, url, str(exc).encode()


def blocked(status: int | str, body: bytes) -> bool:
    if status in {401, 403, 429, 503}:
        return True
    text = body.decode("utf-8", "replace").lower()
    if "verify your browser" in text or "access denied" in text:
        return True
    if "captcha" in text and b"historic share price" not in body.lower():
        return True
    return False


def page_identity(html: str) -> tuple[str, str]:
    match = TITLE_RE.search(html)
    if not match:
        return "", ""
    return re.sub(r"\s+", " ", match.group(1)).strip(), match.group(2).strip()


def name_matches(offeree: str, page_name: str) -> bool:
    if not page_name:
        return False
    lowered = page_name.lower()
    if offeree.strip().lower() == "aa plc":
        return lowered == "aa" and "american airlines" not in lowered
    words = re.findall(r"[a-z0-9]+", offeree.lower())
    tokens = [word for word in words if word not in STOPWORDS and len(word) >= 6]
    if not tokens:
        tokens = [word for word in words if word not in STOPWORDS and len(word) > 2]
    if not tokens:
        return False
    return all(token in lowered for token in tokens[:2])

# ---------------parsing and cleaning------------------------------------------
def parse_number(value: str) -> str:
    text = value.strip().replace(",", "")
    if text in {"", "-", "n/a", "na"}:
        return ""
    return text


def parse_rows(html: str, source_url: str, candidate_id: str) -> list[PriceRow]:
    rows: list[PriceRow] = []
    for date_text, open_, high, low, close, volume in ROW_RE.findall(html):
        day, month, year = date_text.split("/")
        rows.append({
            "Date": f"{year}-{month}-{day}",
            "Open": parse_number(open_),
            "High": parse_number(high),
            "Low": parse_number(low),
            "Close": parse_number(close),
            "Volume": parse_number(volume),
            "candidate_id": candidate_id,
            "source": "LiveCharts",
            "source_url": source_url,
        })
    return rows
# -------------------------------------------------------------

def offset_of(url: str) -> int:
    match = re.search(r"-start-(\d+)", url)
    return int(match.group(1)) if match else 0


def next_page(html: str, current_url: str) -> str:
    current_offset = offset_of(current_url)
    candidates: list[tuple[int, str]] = []
    for href in MORE_RE.findall(html):
        absolute = urllib.parse.urljoin(current_url, href)
        new_offset = offset_of(absolute)
        if new_offset > current_offset:
            candidates.append((new_offset, absolute))
    if candidates:
        candidates.sort()
        return candidates[0][1]
    base = re.sub(r"-start-\d+$", "", current_url)
    return f"{base}-start-{current_offset + 30}"


def historic_url(tidm: str) -> str:
    slug = urllib.parse.quote(tidm, safe=".")
    return f"{BASE}historic-data-{slug}"


def to_float(value: str) -> float | None:
    if value == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None

# ------------------------------duplicate handeling----------------------------
def collapse_duplicates(rows: list[PriceRow]) -> tuple[list[PriceRow], int]:
    rows = sorted(rows, key=lambda row: (row["Date"], row["source_url"]))
    kept: list[PriceRow] = []
    removed = 0
    seen: dict[str, PriceRow] = {}
    for row in rows:
        previous = seen.get(row["Date"])
        if previous is None:
            seen[row["Date"]] = row
            kept.append(row)
            continue
        removed += 1
        same = all(previous[field] == row[field] for field in ("Open", "High", "Low", "Close", "Volume"))
        if not same:
            previous["duplicate_conflict"] = "YES"
    return kept, removed


def raw_paths(candidate_id: str) -> list[Path]:
    folder = RAW_DIR / candidate_id
    if not folder.exists():
        return []
    return sorted(folder.glob("p*.html"))


def save_page(candidate_id: str, index: int, url: str, body: bytes) -> Path:
    folder = RAW_DIR / candidate_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"p{index:03d}.html"
    path.write_bytes(body)
    (folder / f"p{index:03d}.url").write_text(url + "\n")
    return path


def load_existing_summary() -> dict[str, SummaryRow]:
    if not SUMMARY_PATH.exists():
        return {}
    with SUMMARY_PATH.open(newline="") as handle:
        return {row["candidate_id"]: dict(row) for row in csv.DictReader(handle)}


def write_summary(rows: list[SummaryRow]) -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    ordered = sorted(rows, key=lambda row: row["candidate_id"])
    with SUMMARY_PATH.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SUMMARY_FIELDS, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(ordered)


def write_progress(done: int, total: int, current: str, counts: dict[str, int]) -> None:
    payload: dict[str, object] = {
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "done": done,
        "total": total,
        "current": current,
        "counts": counts,
        "summary_path": str(SUMMARY_PATH),
    }
    PROGRESS_PATH.write_text(json.dumps(payload, indent=2) + "\n")


def case_complete(existing: SummaryRow | None) -> bool:
    if not existing:
        return False
    status = existing.get("pilot_qc_status", "")
    if status == "RETRIEVAL_FAILED":
        return True
    try:
        pre = int(existing.get("pre_day0_sessions") or 0)
    except ValueError:
        pre = 0
    if existing.get("at_least_200") == "YES" or pre >= TARGET_PRE_DAY0:
        return True
    if status in {"PASS", "REVIEW_REQUIRED"} and existing.get("identity_ok") == "YES":
        return True
    return False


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
        if len(missing) >= 3:
            gaps.append(f"{earlier.isoformat()}->{later.isoformat()}: {len(missing)} weekday dates")
    return gaps


def qc_rows(rows: list[PriceRow], day0: str) -> SummaryRow:
    dates = [row["Date"] for row in rows]
    duplicate_dates = len(dates) - len(set(dates))

    def missing(field: str) -> int:
        return sum(row[field] == "" for row in rows)

    zero_volume = 0
    nonpositive = 0
    high_below_low = 0
    close_above = 0
    close_below = 0
    jumps: list[str] = []
    unit_breaks: list[str] = []
    previous_close: float | None = None
    previous_date = ""
    for row in rows:
        open_ = to_float(row["Open"])
        high = to_float(row["High"])
        low = to_float(row["Low"])
        close = to_float(row["Close"])
        volume = to_float(row["Volume"])
        if volume == 0:
            zero_volume += 1
        for price in (open_, high, low, close):
            if price is not None and price <= 0:
                nonpositive += 1
        if high is not None and low is not None and high < low:
            high_below_low += 1
        if close is not None and high is not None and low is not None:
            if close > high:
                close_above += 1
            if close < low:
                close_below += 1
        if previous_close is not None and previous_close != 0 and close is not None and close != 0:
            ratio = close / previous_close
            if ratio >= 5 or ratio <= 0.2:
                unit_breaks.append(f"{previous_date}->{row['Date']} ratio {ratio:.2f}")
            elif ratio >= 1.5 or ratio <= (1 / 1.5):
                jumps.append(f"{previous_date}->{row['Date']} ratio {ratio:.2f}")
        if close is not None and close != 0:
            previous_close = close
            previous_date = row["Date"]

    pre = [row for row in rows if row["Date"] < day0 and to_float(row["Close"]) is not None]
    day0_present = any(row["Date"] == day0 for row in rows)
    gaps = weekday_gaps(dates)
    issues: list[str] = []
    if duplicate_dates:
        issues.append(f"duplicate dates {duplicate_dates}")
    if not day0_present:
        issues.append("Day 0 session absent")
    for field, label in (("Open", "open"), ("High", "high"), ("Low", "low"), ("Close", "close"), ("Volume", "volume")):
        count = missing(field)
        if count:
            issues.append(f"missing {label} {count}")
    if zero_volume:
        issues.append(f"zero volume {zero_volume}")
    if nonpositive:
        issues.append(f"non-positive prices {nonpositive}")
    if high_below_low:
        issues.append(f"high below low {high_below_low}")
    if close_above or close_below:
        issues.append(f"close above high {close_above}; close below low {close_below}")
    if unit_breaks:
        issues.append("unit-scale break: " + "; ".join(unit_breaks[:4]))
    pre_jumps = [item for item in jumps if item.split("->")[1][:10] < day0]
    if pre_jumps:
        issues.append("pre-Day-0 price jump: " + "; ".join(pre_jumps[:3]))
    if gaps:
        issues.append("suspension-like gaps: " + " | ".join(gaps[:4]))
    if len(pre) < 150:
        issues.append(f"pre-Day-0 sessions {len(pre)} below 150")
    elif len(pre) < TARGET_PRE_DAY0:
        issues.append(f"pre-Day-0 sessions {len(pre)} below {TARGET_PRE_DAY0}")
    status = "PASS" if not issues else "REVIEW_REQUIRED"
    return {
        "first_date": dates[0] if dates else "",
        "last_date": dates[-1] if dates else "",
        "total_rows": len(rows),
        "pre_day0_sessions": len(pre),
        "at_least_150": "YES" if len(pre) >= 150 else "NO",
        "at_least_200": "YES" if len(pre) >= TARGET_PRE_DAY0 else "NO",
        "day0_present": "YES" if day0_present else "NO",
        "missing_open": missing("Open"),
        "missing_high": missing("High"),
        "missing_low": missing("Low"),
        "missing_close": missing("Close"),
        "missing_volume": missing("Volume"),
        "zero_volume": zero_volume,
        "duplicate_dates": duplicate_dates,
        "high_below_low": high_below_low,
        "close_above_high": close_above,
        "close_below_low": close_below,
        "nonpositive_prices": nonpositive,
        "jump_notes": "; ".join(jumps[:6]),
        "unit_notes": "; ".join(unit_breaks[:6]),
        "gap_notes": " | ".join(gaps[:6]),
        "major_qc_issue": "; ".join(issues),
        "pilot_qc_status": status,
    }


def download_case(member: dict[str, str], lines: list[str]) -> CaseResult:
    candidate_id = member["candidate_id"]
    tidm = member["historical_ticker"]
    day0 = member["verified_day0"]
    window_start = (
        datetime.strptime(day0, "%Y-%m-%d").date() - timedelta(days=450)
    ).isoformat()

    pages: list[tuple[str, str]] = []
    combined: list[PriceRow] = []
    notes = ""

    existing_raw = raw_paths(candidate_id)
    if existing_raw:
        log(lines, f"{candidate_id} reusing {len(existing_raw)} raw pages")
        for path in existing_raw:
            url = path.with_suffix(".url").read_text().strip()
            html = path.read_text(encoding="utf-8", errors="replace")
            pages.append((url, html))
            combined.extend(parse_rows(html, url, candidate_id))
        combined, _ = collapse_duplicates(combined)
        if combined:
            oldest = min(row["Date"] for row in combined)
            pre = sum(1 for row in combined if row["Date"] < day0 and to_float(row["Close"]) is not None)
            if pre >= TARGET_PRE_DAY0 or oldest <= window_start:
                page_name, page_ticker = page_identity(pages[0][1])
                identity = page_ticker == tidm and name_matches(member["offeree"], page_name)
                return {
                    "pages": pages,
                    "rows": combined,
                    "blocked": False,
                    "identity": identity,
                    "page_name": page_name,
                    "page_ticker": page_ticker,
                    "notes": "Reused saved raw pages that already meet the depth target or window.",
                }
            url = next_page(pages[-1][1], pages[-1][0])
            start_index = len(pages)
        else:
            url = historic_url(tidm)
            start_index = 0
    else:
        url = historic_url(tidm)
        start_index = 0

    for index in range(start_index, MAX_PAGES):
        if index:
            time.sleep(REQUEST_DELAY_SECONDS)
        status, final, body = fetch(url)
        log(lines, f"{candidate_id} page {index} status {status} bytes {len(body)} url {url}")
        if blocked(status, body):
            notes = "PAGINATION_ACCESS_FAILED" if pages else "access blocked"
            log(lines, f"{candidate_id} blocked at {url}")
            break
        html = body.decode("utf-8", "replace")
        page_name, page_ticker = page_identity(html)
        matched = page_ticker == tidm and name_matches(member["offeree"], page_name)
        if not matched:
            log(lines, f"{candidate_id} page identity rejected name={page_name!r} ticker={page_ticker!r}")
            notes = "Page identity did not match this offeree and historical TIDM."
            if not pages:
                return {
                    "pages": [],
                    "rows": [],
                    "blocked": False,
                    "identity": False,
                    "page_name": page_name,
                    "page_ticker": page_ticker,
                    "notes": notes,
                }
            break

        save_page(candidate_id, len(pages), final or url, body)
        pages.append((final or url, html))
        page_rows = parse_rows(html, final or url, candidate_id)
        if not page_rows:
            notes = "Empty historic table before the target window was reached."
            log(lines, f"{candidate_id} page {index} had no data rows")
            break

        before_count = len(combined)
        before_oldest = min((row["Date"] for row in combined), default="")
        combined.extend(page_rows)
        combined, _ = collapse_duplicates(combined)
        oldest = min(row["Date"] for row in combined)
        pre = sum(1 for row in combined if row["Date"] < day0 and to_float(row["Close"]) is not None)
        log(lines, f"{candidate_id} cumulative rows={len(combined)} oldest={oldest} pre_day0={pre}")

        if len(combined) == before_count or (before_oldest and oldest >= before_oldest and len(pages) > 1):
            notes = (
                f"Pagination stopped adding older sessions at offset {offset_of(final or url)}; "
                f"pre-Day-0 sessions {pre}."
            )
            break

        if pre >= TARGET_PRE_DAY0:
            notes = f"Reached {TARGET_PRE_DAY0}+ pre-Day-0 sessions."
            break
        if oldest <= window_start:
            notes = f"Reached window start {window_start}; pre-Day-0 sessions still {pre}."
            break

        url = next_page(html, final or url)
        if not url:
            notes = f"No further pagination URL; pre-Day-0 sessions {pre}."
            break
    else:
        notes = f"Stopped at page limit {MAX_PAGES}."

    if not pages:
        return {
            "pages": [],
            "rows": [],
            "blocked": "blocked" in notes.lower() or notes == "access blocked",
            "identity": False,
            "page_name": "",
            "page_ticker": "",
            "notes": notes or "No historical page was saved.",
        }

    page_name, page_ticker = page_identity(pages[0][1])
    identity = page_ticker == tidm and name_matches(member["offeree"], page_name)
    return {
        "pages": pages,
        "rows": combined,
        "blocked": notes.startswith("PAGINATION_ACCESS_FAILED") or notes == "access blocked",
        "identity": identity,
        "page_name": page_name,
        "page_ticker": page_ticker,
        "notes": notes or ("Page title ticker and company name match." if identity else "Saved pages failed the identity check."),
    }


def summarise_counts(summaries: dict[str, SummaryRow]) -> dict[str, int]:
    values = list(summaries.values())
    return {
        "completed": len(values),
        "at_least_150": sum(1 for row in values if row.get("at_least_150") == "YES"),
        "at_least_200": sum(1 for row in values if row.get("at_least_200") == "YES"),
        "pass": sum(1 for row in values if row.get("pilot_qc_status") == "PASS"),
        "review_required": sum(1 for row in values if row.get("pilot_qc_status") == "REVIEW_REQUIRED"),
        "retrieval_failed": sum(1 for row in values if row.get("pilot_qc_status") == "RETRIEVAL_FAILED"),
    }


def main() -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    members = list(csv.DictReader(QUEUE.open(newline="")))
    summaries = load_existing_summary()
    lines = [
        f"retrieval_date {datetime.now().date().isoformat()}",
        "provider LiveCharts UK public historical pages",
        f"queue {QUEUE}",
        f"delay_seconds {REQUEST_DELAY_SECONDS}",
        f"max_pages {MAX_PAGES}",
        f"target_pre_day0 {TARGET_PRE_DAY0}",
        f"resume_completed {sum(1 for member in members if case_complete(summaries.get(member['candidate_id'])))}",
    ]
    if LOG_PATH.exists():
        previous = LOG_PATH.read_text()
        if previous and not previous.endswith("\n"):
            previous += "\n"
    else:
        previous = ""

    total = len(members)
    for index, member in enumerate(members):
        candidate_id = member["candidate_id"]
        tidm = member["historical_ticker"]
        existing = summaries.get(candidate_id)
        if existing is not None and case_complete(existing):
            log(lines, f"{candidate_id} skip already complete status={existing.get('pilot_qc_status')} pre={existing.get('pre_day0_sessions')}")
            write_progress(index + 1, total, candidate_id, summarise_counts(summaries))
            continue

        if index:
            time.sleep(REQUEST_DELAY_SECONDS)
        result = download_case(member, lines)

        if not result["identity"] or not result["rows"]:
            status = "RETRIEVAL_FAILED"
            if result["blocked"] and result["pages"]:
                status = "REVIEW_REQUIRED"
            summary: SummaryRow = {
                "candidate_id": candidate_id,
                "offeree": member["offeree"],
                "isin": member.get("isin", ""),
                "historical_tidm": tidm,
                "verified_day0": member["verified_day0"],
                "market_classification": member.get("market_classification", ""),
                "livecharts_page": historic_url(tidm),
                "page_name": result["page_name"],
                "page_ticker": result["page_ticker"],
                "identity_ok": "NO",
                "pages": len(result["pages"]),
                "first_date": "",
                "last_date": "",
                "total_rows": 0,
                "pre_day0_sessions": 0,
                "at_least_150": "NO",
                "at_least_200": "NO",
                "day0_present": "NO",
                "missing_open": "",
                "missing_high": "",
                "missing_low": "",
                "missing_close": "",
                "missing_volume": "",
                "zero_volume": "",
                "duplicate_dates": "",
                "high_below_low": "",
                "close_above_high": "",
                "close_below_low": "",
                "nonpositive_prices": "",
                "jump_notes": "",
                "unit_notes": "",
                "gap_notes": "",
                "retrieval_notes": result["notes"],
                "major_qc_issue": result["notes"],
                "pilot_qc_status": status,
            }
            summaries[candidate_id] = summary
            write_summary(list(summaries.values()))
            write_progress(index + 1, total, candidate_id, summarise_counts(summaries))
            LOG_PATH.write_text(previous + "\n".join(lines) + "\n")
            continue

        processed_rows = [
            {key: row[key] for key in (
                "Date", "Open", "High", "Low", "Close", "Volume", "candidate_id", "source", "source_url"
            )}
            for row in result["rows"]
        ]
        out_path = PROCESSED_DIR / f"{candidate_id}_{tidm.replace('/', '_')}_livecharts.csv"
        with out_path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(processed_rows[0].keys()), lineterminator="\n")
            writer.writeheader()
            writer.writerows(processed_rows)

        summary = qc_rows(processed_rows, member["verified_day0"])
        if result["blocked"]:
            summary["pilot_qc_status"] = "REVIEW_REQUIRED"
            summary["major_qc_issue"] = f"PAGINATION_ACCESS_FAILED; {summary['major_qc_issue']}"
        summary.update({
            "candidate_id": candidate_id,
            "offeree": member["offeree"],
            "isin": member.get("isin", ""),
            "historical_tidm": tidm,
            "verified_day0": member["verified_day0"],
            "market_classification": member.get("market_classification", ""),
            "livecharts_page": result["pages"][0][0],
            "page_name": result["page_name"],
            "page_ticker": result["page_ticker"],
            "identity_ok": "YES",
            "pages": len(result["pages"]),
            "retrieval_notes": result["notes"],
        })
        summaries[candidate_id] = summary
        write_summary(list(summaries.values()))
        write_progress(index + 1, total, candidate_id, summarise_counts(summaries))
        log(
            lines,
            f"{candidate_id} rows {summary['total_rows']} pre {summary['pre_day0_sessions']} "
            f"150={summary['at_least_150']} 200={summary['at_least_200']} status {summary['pilot_qc_status']}",
        )
        LOG_PATH.write_text(previous + "\n".join(lines) + "\n")

    counts = summarise_counts(summaries)
    log(lines, f"DONE_QUEUE completed={counts['completed']} >=150={counts['at_least_150']} >=200={counts['at_least_200']} failed={counts['retrieval_failed']}")
    LOG_PATH.write_text(previous + "\n".join(lines) + "\n")
    write_progress(total, total, "DONE", counts)
    print(f"summary {SUMMARY_PATH}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
