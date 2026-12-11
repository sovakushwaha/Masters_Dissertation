#!/usr/bin/env python3
"""Pilot 04: public LiveCharts UK historical pages for the 12 Pilot 01 cases.

Reads pilot membership from CSV. Saves raw HTML once and does not overwrite it.
Writes processed tables separately. Does not edit event verification, the queue,
or eligibility. Does not calculate features or statistical tests.
"""

from __future__ import annotations

import csv
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast

# One parsed LiveCharts price row or one membership CSV row: column name -> text.
Row = dict[str, str]
# A result or summary record whose values mix types (text, counts, flags, page lists).
Record = dict[str, Any]

ROOT = Path(__file__).resolve().parents[1]
MEMBERSHIP = ROOT / "04_Clean_Data" / "Market_Data" / "pilot_01_membership.csv"
RAW_DIR = ROOT / "03_Raw_Data" / "Market_Data" / "Pilot_04_LiveCharts"
PROCESSED_DIR = ROOT / "04_Clean_Data" / "Market_Data" / "Pilot_04_LiveCharts"
SUMMARY_PATH = PROCESSED_DIR / "pilot_04_qc_summary.csv"
LOG_PATH = PROCESSED_DIR / "pilot_04_retrieval_log.txt"

USER_AGENT = "MSc-dissertation-market-data-pilot/1.0 (academic research; public pages only)"
REQUEST_DELAY_SECONDS = 1.5
TIMEOUT_SECONDS = 30
MAX_PAGES = 60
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


def log(lines: list[str], message: str) -> None:
    lines.append(message)
    print(message)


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


def parse_number(value: str) -> str:
    text = value.strip().replace(",", "")
    if text in {"", "-", "n/a", "na"}:
        return ""
    return text


def parse_rows(html: str, source_url: str, candidate_id: str) -> list[Row]:
    rows: list[Row] = []
    for date_text, open_, high, low, close, volume in cast(list[tuple[str, str, str, str, str, str]], ROW_RE.findall(html)):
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


def next_page(html: str, current_url: str) -> str:
    current_offset = offset_of(current_url)
    candidates: list[tuple[int, str]] = []
    for href in cast(list[str], MORE_RE.findall(html)):
        absolute = urllib.parse.urljoin(current_url, href)
        new_offset = offset_of(absolute)
        if new_offset > current_offset:
            candidates.append((new_offset, absolute))
    if not candidates:
        return ""
    candidates.sort()
    return candidates[0][1]


def offset_of(url: str) -> int:
    match = re.search(r"-start-(\d+)", url)
    return int(match.group(1)) if match else 0


def historic_url(tidm: str) -> str:
    slug = urllib.parse.quote(tidm, safe=".")
    return f"{BASE}historic-data-{slug}"


def lookup_deliveroo(lines: list[str]) -> str:
    """Use LiveCharts' own A-Z page. Return a historic URL only if Deliveroo is listed."""
    time.sleep(REQUEST_DELAY_SECONDS)
    status, final, body = fetch("https://www.livecharts.co.uk/share_prices/company_look_up.php?letter=d")
    log(lines, f"lookup letter=d status {status} url {final} bytes {len(body)}")
    if blocked(status, body):
        log(lines, "lookup blocked")
        return ""
    html = body.decode("utf-8", "replace")
    if "deliveroo" not in html.lower():
        log(lines, "lookup letter=d does not list Deliveroo")
        return ""
    for symbol, label in cast(list[tuple[str, str]], re.findall(r'symbol-([^"\']+)[^>]*>([^<]+)', html)):
        if "deliveroo" in label.lower():
            log(lines, f"lookup found symbol {symbol} label {label.strip()}")
            return historic_url(symbol)
    log(lines, "Deliveroo text was present but no symbol link was accepted")
    return ""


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


def download_case(member: Row, lines: list[str]) -> Record:
    candidate_id = member["candidate_id"]
    tidm = member["historical_tidm"]
    existing = raw_paths(candidate_id)
    pages: list[tuple[str, str]] = []
    if existing:
        log(lines, f"{candidate_id} reused {len(existing)} raw pages")
        for path in existing:
            url = path.with_suffix(".url").read_text().strip()
            pages.append((url, path.read_text(encoding="utf-8", errors="replace")))
    else:
        url = historic_url(tidm)
        window_start = (
            datetime.strptime(member["verified_day0"], "%Y-%m-%d").date() - timedelta(days=450)
        ).isoformat()
        for index in range(MAX_PAGES):
            if index:
                time.sleep(REQUEST_DELAY_SECONDS)
            status, final, body = fetch(url)
            log(lines, f"{candidate_id} page {index} status {status} bytes {len(body)} url {url}")
            if blocked(status, body):
                log(lines, f"{candidate_id} blocked at {url}")
                return {
                    "pages": pages,
                    "blocked": True,
                    "identity": False,
                    "page_name": "",
                    "page_ticker": "",
                    "notes": "PAGINATION_ACCESS_FAILED" if pages else "access blocked",
                }
            html = body.decode("utf-8", "replace")
            page_name, page_ticker = page_identity(html)
            matched = page_ticker == tidm and name_matches(member["offeree"], page_name)
            if not matched:
                log(lines, f"{candidate_id} page identity rejected name={page_name!r} ticker={page_ticker!r}")
                if index == 0 and member["offeree"].lower().startswith("deliveroo"):
                    alternative = lookup_deliveroo(lines)
                    if alternative and alternative != url:
                        url = alternative
                        continue
                return {
                    "pages": pages,
                    "blocked": False,
                    "identity": False,
                    "page_name": page_name,
                    "page_ticker": page_ticker,
                    "notes": "Page identity did not match this offeree and historical TIDM.",
                }
            save_page(candidate_id, len(pages), final or url, body)
            pages.append((final or url, html))
            rows = parse_rows(html, final or url, candidate_id)
            oldest = min((row["Date"] for row in rows), default="")
            if not rows:
                log(lines, f"{candidate_id} page {index} had no data rows")
                break
            if oldest and oldest <= window_start:
                log(lines, f"{candidate_id} reached {oldest} which covers {window_start}")
                break
            url = next_page(html, final or url)
            if not url:
                log(lines, f"{candidate_id} no further pagination link")
                break
        else:
            log(lines, f"{candidate_id} stopped at the page limit")

    if not pages:
        return {
            "pages": [],
            "blocked": False,
            "identity": False,
            "page_name": "",
            "page_ticker": "",
            "notes": "No historical page was saved.",
        }
    page_name, page_ticker = page_identity(pages[0][1])
    identity = page_ticker == tidm and name_matches(member["offeree"], page_name)
    return {
        "pages": pages,
        "blocked": False,
        "identity": identity,
        "page_name": page_name,
        "page_ticker": page_ticker,
        "notes": "Page title ticker and company name match." if identity else "Saved pages failed the identity check.",
    }


def to_float(value: str) -> float | None:
    if value == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None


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


def qc_rows(rows: list[Row], day0: str) -> Record:
    dates = [row["Date"] for row in rows]
    duplicate_dates = len(dates) - len(set(dates))
    day0_date = datetime.strptime(day0, "%Y-%m-%d").date()  # pyright: ignore[reportUnusedVariable]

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
        values = {name: to_float(row[name]) for name in ("Open", "High", "Low", "Close", "Volume")}
        if values["Volume"] == 0:
            zero_volume += 1
        for name in ("Open", "High", "Low", "Close"):
            if values[name] is not None and cast(float, values[name]) <= 0:
                nonpositive += 1
        if values["High"] is not None and values["Low"] is not None and values["High"] < values["Low"]:
            high_below_low += 1
        if None not in (values["Close"], values["High"], values["Low"]):
            if cast(float, values["Close"]) > cast(float, values["High"]):
                close_above += 1
            if cast(float, values["Close"]) < cast(float, values["Low"]):
                close_below += 1
        if previous_close not in (None, 0) and values["Close"] not in (None, 0):
            ratio = values["Close"] / previous_close
            if ratio >= 5 or ratio <= 0.2:
                unit_breaks.append(f"{previous_date}->{row['Date']} ratio {ratio:.2f}")
            elif ratio >= 1.5 or ratio <= (1 / 1.5):
                jumps.append(f"{previous_date}->{row['Date']} ratio {ratio:.2f}")
        if values["Close"] not in (None, 0):
            previous_close = values["Close"]
            previous_date = row["Date"]

    pre = [
        row for row in rows
        if row["Date"] < day0 and to_float(row["Close"]) is not None
    ]
    day0_present = any(row["Date"] == day0 for row in rows)
    gaps = weekday_gaps(dates)
    issues: list[str] = []
    if duplicate_dates:
        issues.append(f"duplicate dates {duplicate_dates}")
    if not day0_present:
        issues.append("Day 0 session absent")
    if missing("Open"):
        issues.append(f"missing open {missing('Open')}")
    if missing("High"):
        issues.append(f"missing high {missing('High')}")
    if missing("Low"):
        issues.append(f"missing low {missing('Low')}")
    if missing("Close"):
        issues.append(f"missing close {missing('Close')}")
    if missing("Volume"):
        issues.append(f"missing volume {missing('Volume')}")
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
    status = "PASS" if not issues else "REVIEW_REQUIRED"
    return {
        "first_date": dates[0] if dates else "",
        "last_date": dates[-1] if dates else "",
        "total_rows": len(rows),
        "pre_day0_sessions": len(pre),
        "at_least_150": "YES" if len(pre) >= 150 else "NO",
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


def collapse_duplicates(rows: list[Row]) -> tuple[list[Row], int]:
    rows = sorted(rows, key=lambda row: (row["Date"], row["source_url"]))
    kept: list[Row] = []
    removed = 0
    seen: dict[str, Row] = {}
    for row in rows:
        previous = seen.get(row["Date"])
        if previous is None:
            seen[row["Date"]] = row
            kept.append(row)
            continue
        same = all(previous[field] == row[field] for field in ("Open", "High", "Low", "Close", "Volume"))
        removed += 1
        if not same:
            previous["duplicate_conflict"] = "YES"
    return kept, removed


def main() -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    members: list[Row] = list(csv.DictReader(MEMBERSHIP.open(newline="")))
    lines = [
        f"retrieval_date {datetime.now().date().isoformat()}",
        "provider LiveCharts UK public historical pages",
        f"membership {MEMBERSHIP}",
        f"delay_seconds {REQUEST_DELAY_SECONDS}",
    ]
    summaries: list[Record] = []
    for index, member in enumerate(members):
        if index and not raw_paths(member["candidate_id"]):
            time.sleep(REQUEST_DELAY_SECONDS)
        result = download_case(member, lines)
        candidate_id = member["candidate_id"]
        tidm = member["historical_tidm"]
        if not result["identity"] or not result["pages"]:
            status = "RETRIEVAL_FAILED"
            if result["blocked"] and result["pages"]:
                status = "REVIEW_REQUIRED"
            summaries.append({
                "candidate_id": candidate_id,
                "offeree": member["offeree"],
                "historical_tidm": tidm,
                "verified_day0": member["verified_day0"],
                "market_classification": member["market_classification"],
                "livecharts_page": historic_url(tidm),
                "page_name": result["page_name"],
                "page_ticker": result["page_ticker"],
                "identity_ok": "NO",
                "total_rows": 0,
                "pre_day0_sessions": 0,
                "at_least_150": "NO",
                "day0_present": "NO",
                "first_date": "",
                "last_date": "",
                "missing_volume": "",
                "zero_volume": "",
                "major_qc_issue": result["notes"],
                "pilot_qc_status": status,
            })
            continue
        combined: list[Row] = []
        for url, html in cast(list[tuple[str, str]], result["pages"]):
            combined.extend(parse_rows(html, url, candidate_id))
        combined, removed = collapse_duplicates(combined)
        conflicts = sum(1 for row in combined if row.get("duplicate_conflict") == "YES")
        processed_rows: list[Row] = []
        for row in combined:
            processed_rows.append({key: row[key] for key in (
                "Date", "Open", "High", "Low", "Close", "Volume", "candidate_id", "source", "source_url"
            )})
        out_path = PROCESSED_DIR / f"{candidate_id}_{tidm.replace('/', '_')}_livecharts.csv"
        with out_path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(processed_rows[0].keys()), lineterminator="\n")
            writer.writeheader()
            writer.writerows(processed_rows)
        summary = qc_rows(processed_rows, member["verified_day0"])
        if removed:
            summary["major_qc_issue"] = (
                f"pagination overlap rows removed {removed}; conflicts {conflicts}; " + summary["major_qc_issue"]
            ).strip("; ")
            if conflicts and summary["pilot_qc_status"] == "PASS":
                summary["pilot_qc_status"] = "REVIEW_REQUIRED"
        if result["blocked"]:
            summary["pilot_qc_status"] = "REVIEW_REQUIRED"
            summary["major_qc_issue"] = "PAGINATION_ACCESS_FAILED; " + summary["major_qc_issue"]
        summary.update({
            "candidate_id": candidate_id,
            "offeree": member["offeree"],
            "historical_tidm": tidm,
            "verified_day0": member["verified_day0"],
            "market_classification": member["market_classification"],
            "livecharts_page": result["pages"][0][0],
            "page_name": result["page_name"],
            "page_ticker": result["page_ticker"],
            "identity_ok": "YES",
            "pages": len(result["pages"]),
        })
        summaries.append(summary)
        log(lines, f"{candidate_id} rows {summary['total_rows']} pre {summary['pre_day0_sessions']} status {summary['pilot_qc_status']}")

    preferred = [
        "candidate_id", "offeree", "historical_tidm", "verified_day0", "market_classification",
        "livecharts_page", "page_name", "page_ticker", "identity_ok", "pages",
        "first_date", "last_date", "total_rows", "pre_day0_sessions", "at_least_150", "day0_present",
        "missing_open", "missing_high", "missing_low", "missing_close", "missing_volume",
        "zero_volume", "duplicate_dates", "high_below_low", "close_above_high", "close_below_low",
        "nonpositive_prices", "jump_notes", "unit_notes", "gap_notes", "major_qc_issue", "pilot_qc_status",
    ]
    with SUMMARY_PATH.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=preferred, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(summaries)
    LOG_PATH.write_text("\n".join(lines) + "\n")
    print(f"summary {SUMMARY_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
