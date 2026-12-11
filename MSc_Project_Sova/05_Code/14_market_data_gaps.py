#!/usr/bin/env python3
"""Fill LiveCharts London-queue gaps from LiveCharts retry, Stooq bulk, and Yahoo.

Targets cases with RETRIEVAL_FAILED or fewer than 150 pre-Day-0 sessions.
LiveCharts retry accepts an exact historical TIDM match even when the page
company name has been renamed (recorded in notes). Does not change event
verification or final eligibility decisions.
"""

from __future__ import annotations

import csv
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT / "04_Clean_Data" / "Market_Data_Eligibility" / "provisional_london_market_data_queue.csv"
LC_SUMMARY = ROOT / "04_Clean_Data" / "Market_Data" / "LiveCharts_London_Queue" / "livecharts_london_queue_qc_summary.csv"
RAW_DIR = ROOT / "03_Raw_Data" / "Market_Data" / "Gap_Fill"
PROCESSED_DIR = ROOT / "04_Clean_Data" / "Market_Data" / "Gap_Fill"
SUMMARY_PATH = PROCESSED_DIR / "gap_fill_qc_summary.csv"
COMBINED_PATH = PROCESSED_DIR / "combined_london_queue_coverage.csv"
LOG_PATH = PROCESSED_DIR / "gap_fill_retrieval_log.txt"
STOOQ_ZIP = Path.home() / "d_uk_txt.zip"

USER_AGENT = "MSc-dissertation-market-data-pilot/1.0 (academic research; public pages only)"
REQUEST_DELAY_SECONDS = 1.0
TIMEOUT_SECONDS = 30
MAX_PAGES = 100
TARGET_PRE_DAY0 = 200
MIN_PRE_DAY0 = 150
BASE = "https://www.livecharts.co.uk/share_prices/"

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

# One CSV row (queue, LiveCharts summary) or one daily price row; all values are text.
Row = dict[str, str]
# A provider result or summary row whose values mix text, ints, bools and nested rows.
Record = dict[str, Any]


def log(lines: list[str], message: str) -> None:
    lines.append(message)
    print(message, flush=True)


def fetch(url: str) -> tuple[int | str, str, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return response.status, response.geturl(), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, url, exc.read() if exc.fp else b""
    except Exception as exc:  # noqa: BLE001
        return type(exc).__name__, url, str(exc).encode()


def blocked(status: int | str, body: bytes) -> bool:
    if status in {401, 403, 429, 503}:
        return True
    text = body.decode("utf-8", "replace").lower()
    return "verify your browser" in text or "access denied" in text


def page_identity(html: str) -> tuple[str, str]:
    match = TITLE_RE.search(html)
    if not match:
        return "", ""
    return re.sub(r"\s+", " ", match.group(1)).strip(), match.group(2).strip()


def normalize_alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def name_matches(offeree: str, page_name: str) -> tuple[bool, str]:
    if not page_name:
        return False, "empty_page_name"
    lowered = page_name.lower()
    if offeree.strip().lower() == "aa plc":
        ok = lowered == "aa" and "american airlines" not in lowered
        return ok, "exact_aa" if ok else "aa_mismatch"
    words = re.findall(r"[a-z0-9]+", offeree.lower())
    tokens = [word for word in words if word not in STOPWORDS and len(word) >= 6]
    if not tokens:
        tokens = [word for word in words if word not in STOPWORDS and len(word) > 2]
    if tokens and all(token in lowered for token in tokens[:2]):
        return True, "token_match"
    off_n = normalize_alnum(offeree)
    page_n = normalize_alnum(page_name)
    if off_n and page_n and (off_n in page_n or page_n in off_n):
        return True, "normalized_contains"
    # Shared long stem (ContourGlobal / Contour Global, Cairn/Capricorn handled separately)
    for token in tokens[:2]:
        if token and token in lowered:
            return True, f"partial_token:{token}"
    return False, "name_mismatch"


def parse_number(value: str) -> str:
    text = value.strip().replace(",", "")
    return "" if text in {"", "-", "n/a", "na"} else text


def parse_rows(html: str, source_url: str, candidate_id: str, source: str) -> list[Row]:
    rows: list[Row] = []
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
            "source": source,
            "source_url": source_url,
        })
    return rows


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
    return f"{BASE}historic-data-{urllib.parse.quote(tidm, safe='.')}"


def to_float(value: str) -> float | None:
    if value == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None


def collapse_duplicates(rows: list[Row]) -> list[Row]:
    rows = sorted(rows, key=lambda row: (row["Date"], row["source_url"]))
    kept: list[Row] = []
    seen: set[str] = set()
    for row in rows:
        if row["Date"] in seen:
            continue
        seen.add(row["Date"])
        kept.append(row)
    return kept


def save_page(candidate_id: str, provider: str, index: int, url: str, body: bytes) -> None:
    folder = RAW_DIR / provider / candidate_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"p{index:03d}.html").write_bytes(body)
    (folder / f"p{index:03d}.url").write_text(url + "\n")


def pre_count(rows: list[Row], day0: str) -> int:
    return sum(1 for row in rows if row["Date"] < day0 and to_float(row["Close"]) is not None)


def qc_summary(rows: list[Row], day0: str, meta: Record) -> Record:
    dates = [row["Date"] for row in rows]
    pre = pre_count(rows, day0)
    day0_present = any(row["Date"] == day0 for row in rows)
    missing_volume = sum(row["Volume"] == "" for row in rows)
    zero_volume = sum(to_float(row["Volume"]) == 0 for row in rows)
    issues: list[str] = []
    if not day0_present:
        issues.append("Day 0 session absent")
    if missing_volume:
        issues.append(f"missing volume {missing_volume}")
    if zero_volume:
        issues.append(f"zero volume {zero_volume}")
    if pre < MIN_PRE_DAY0:
        issues.append(f"pre-Day-0 sessions {pre} below {MIN_PRE_DAY0}")
    elif pre < TARGET_PRE_DAY0:
        issues.append(f"pre-Day-0 sessions {pre} below {TARGET_PRE_DAY0}")
    status = "PASS" if not issues else "REVIEW_REQUIRED"
    out: Record = {
        **meta,
        "first_date": dates[0] if dates else "",
        "last_date": dates[-1] if dates else "",
        "total_rows": len(rows),
        "pre_day0_sessions": pre,
        "at_least_150": "YES" if pre >= MIN_PRE_DAY0 else "NO",
        "at_least_200": "YES" if pre >= TARGET_PRE_DAY0 else "NO",
        "day0_present": "YES" if day0_present else "NO",
        "major_qc_issue": "; ".join(issues),
        "pilot_qc_status": status,
    }
    return out


def write_csv(path: Path, rows: list[Row] | list[Record]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def livecharts_deep(member: Row, lines: list[str]) -> Record:
    candidate_id = member["candidate_id"]
    tidm = member["historical_ticker"]
    day0 = member["verified_day0"]
    window_start = (datetime.strptime(day0, "%Y-%m-%d").date() - timedelta(days=450)).isoformat()
    url = historic_url(tidm)
    pages: list[tuple[str, str]] = []
    combined: list[Row] = []
    notes: list[str] = []
    identity_mode = ""

    for index in range(MAX_PAGES):
        if index:
            time.sleep(REQUEST_DELAY_SECONDS)
        status, final, body = fetch(url)
        log(lines, f"{candidate_id} LC page {index} status {status} bytes {len(body)} url {url}")
        if blocked(status, body):
            notes.append("access blocked")
            break
        html = body.decode("utf-8", "replace")
        page_name, page_ticker = page_identity(html)
        if page_ticker != tidm:
            notes.append(f"ticker mismatch want={tidm} got={page_ticker}")
            log(lines, f"{candidate_id} LC ticker mismatch {page_ticker!r}")
            break
        matched, mode = name_matches(member["offeree"], page_name)
        if index == 0:
            identity_mode = mode if matched else f"ticker_only:{mode}"
            if not matched:
                notes.append(
                    f"Name soft-accept: offeree={member['offeree']!r} page={page_name!r} mode={mode}"
                )
        page_rows = parse_rows(html, final or url, candidate_id, "LiveCharts")
        if not page_rows and index == 0:
            notes.append("empty historic table")
            break
        if not page_rows:
            notes.append("empty page during pagination")
            break
        save_page(candidate_id, "LiveCharts", len(pages), final or url, body)
        pages.append((final or url, html))
        before = len(combined)
        before_oldest = min((row["Date"] for row in combined), default="")
        combined.extend(page_rows)
        combined = collapse_duplicates(combined)
        oldest = min(row["Date"] for row in combined)
        pre = pre_count(combined, day0)
        log(lines, f"{candidate_id} LC rows={len(combined)} oldest={oldest} pre={pre}")
        if len(combined) == before or (before_oldest and oldest >= before_oldest and len(pages) > 1):
            notes.append(f"no older rows at offset {offset_of(final or url)}")
            break
        if pre >= TARGET_PRE_DAY0 or oldest <= window_start:
            notes.append("depth target or window reached")
            break
        url = next_page(html, final or url)

    if not combined:
        return {
            "ok": False,
            "rows": [],
            "provider": "LiveCharts",
            "notes": "; ".join(notes) or "no rows",
            "page_name": "",
            "page_ticker": "",
            "identity_mode": identity_mode,
            "pages": 0,
        }
    page_name, page_ticker = page_identity(pages[0][1]) if pages else ("", "")
    return {
        "ok": True,
        "rows": combined,
        "provider": "LiveCharts",
        "notes": "; ".join(notes) or f"identity={identity_mode}",
        "page_name": page_name,
        "page_ticker": page_ticker,
        "identity_mode": identity_mode or "ticker_match",
        "pages": len(pages),
        "source_url": pages[0][0] if pages else historic_url(tidm),
    }


def stooq_rows(member: Row, lines: list[str]) -> Record:
    if not STOOQ_ZIP.exists():
        return {"ok": False, "rows": [], "provider": "Stooq", "notes": "d_uk_txt.zip missing"}
    tidm = member["historical_ticker"].strip().rstrip(".").lower()
    target = f"{tidm}.uk.txt"
    with zipfile.ZipFile(STOOQ_ZIP) as zf:
        matches = [name for name in zf.namelist() if name.lower().endswith("/" + target) and "/lse stocks/" in name]
        if not matches:
            return {"ok": False, "rows": [], "provider": "Stooq", "notes": f"{target} not in bulk zip"}
        name = matches[0]
        raw = zf.read(name)
    folder = RAW_DIR / "Stooq" / member["candidate_id"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / target).write_bytes(raw)
    text = raw.decode("utf-8", "replace")
    rows: list[Row] = []
    for line in text.splitlines()[1:]:
        if not line.strip():
            continue
        parts = line.split(",")
        if len(parts) < 9:
            continue
        date = parts[2]
        iso = f"{date[0:4]}-{date[4:6]}-{date[6:8]}"
        rows.append({
            "Date": iso,
            "Open": parts[4],
            "High": parts[5],
            "Low": parts[6],
            "Close": parts[7],
            "Volume": parts[8],
            "candidate_id": member["candidate_id"],
            "source": "Stooq",
            "source_url": f"stooq://{name}",
        })
    rows = collapse_duplicates(rows)
    log(lines, f"{member['candidate_id']} Stooq rows={len(rows)}")
    return {
        "ok": bool(rows),
        "rows": rows,
        "provider": "Stooq",
        "notes": f"from {name}",
        "page_name": "",
        "page_ticker": member["historical_ticker"],
        "identity_mode": "stooq_tidm_file",
        "pages": 1,
        "source_url": f"stooq://{name}",
    }


def yahoo_rows(member: Row, lines: list[str]) -> Record:
    try:
        import yfinance as yf  # pyright: ignore[reportMissingTypeStubs]
    except ImportError:
        return {"ok": False, "rows": [], "provider": "Yahoo", "notes": "yfinance not installed"}
    tidm = member["historical_ticker"].strip()
    symbol = tidm if tidm.endswith(".L") else f"{tidm.rstrip('.')}.L"
    if tidm.endswith("."):
        symbol = f"{tidm}.L"  # FA..L is wrong; Yahoo usually wants FA.L
        symbol = f"{tidm[:-1]}.L"
    day0 = member["verified_day0"]
    start = (datetime.strptime(day0, "%Y-%m-%d").date() - timedelta(days=500)).isoformat()
    end = (datetime.strptime(day0, "%Y-%m-%d").date() + timedelta(days=5)).isoformat()
    try:
        frame = yf.download(symbol, start=start, end=end, progress=False, threads=False, auto_adjust=False)  # pyright: ignore[reportUnknownMemberType]
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "rows": [], "provider": "Yahoo", "notes": f"download error {exc}"}
    if frame is None or getattr(frame, "empty", True):
        log(lines, f"{member['candidate_id']} Yahoo empty for {symbol}")
        return {"ok": False, "rows": [], "provider": "Yahoo", "notes": f"{symbol} empty/delisted"}
    if hasattr(frame.columns, "levels"):
        frame.columns = [col[0] if isinstance(col, tuple) else col for col in frame.columns]
    rows: list[Row] = []
    for idx, row in frame.iterrows():
        date = cast(datetime, idx).date().isoformat() if hasattr(idx, "date") else str(idx)[:10]
        def cell(name: str) -> str:
            value = row.get(name, "")
            if value == "" or value != value:
                return ""
            if name == "Volume":
                try:
                    return str(int(float(value)))
                except Exception:
                    return str(value)
            return str(float(value))
        rows.append({
            "Date": date,
            "Open": cell("Open"),
            "High": cell("High"),
            "Low": cell("Low"),
            "Close": cell("Close"),
            "Volume": cell("Volume"),
            "candidate_id": member["candidate_id"],
            "source": "Yahoo",
            "source_url": f"yfinance://{symbol}",
        })
    folder = RAW_DIR / "Yahoo" / member["candidate_id"]
    folder.mkdir(parents=True, exist_ok=True)
    write_csv(folder / f"{symbol.replace('.', '_')}_raw.csv", rows)
    log(lines, f"{member['candidate_id']} Yahoo {symbol} rows={len(rows)}")
    return {
        "ok": bool(rows),
        "rows": rows,
        "provider": "Yahoo",
        "notes": f"symbol {symbol}",
        "page_name": "",
        "page_ticker": symbol,
        "identity_mode": "yahoo_symbol",
        "pages": 1,
        "source_url": f"yfinance://{symbol}",
    }


def choose_best(results: list[Record], day0: str) -> Record | None:
    scored: list[tuple[int, int, Record]] = []
    for result in results:
        if not result.get("ok") or not result.get("rows"):
            continue
        pre = pre_count(result["rows"], day0)
        scored.append((pre, len(result["rows"]), result))
    if not scored:
        return None
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return scored[0][2]


def main() -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    queue = {row["candidate_id"]: row for row in csv.DictReader(QUEUE.open(newline=""))}
    lc_rows = list(csv.DictReader(LC_SUMMARY.open(newline="")))
    gaps: list[Row] = []
    for row in lc_rows:
        pre = int(row.get("pre_day0_sessions") or 0)
        if row.get("pilot_qc_status") == "RETRIEVAL_FAILED" or pre < MIN_PRE_DAY0:
            member = queue[row["candidate_id"]]
            gaps.append(member)

    lines = [
        f"retrieval_date {datetime.now().date().isoformat()}",
        f"gaps {len(gaps)}",
        f"stooq_zip {STOOQ_ZIP.exists()}",
    ]
    gap_summaries: list[Record] = []

    for index, member in enumerate(gaps):
        cid = member["candidate_id"]
        day0 = member["verified_day0"]
        log(lines, f"=== {cid} {member['historical_ticker']} {member['offeree']} ===")
        attempts: list[Record] = []

        # 1) LiveCharts retry with relaxed identity
        attempts.append(livecharts_deep(member, lines))
        best = choose_best(attempts, day0)
        if not best or pre_count(best["rows"], day0) < MIN_PRE_DAY0:
            attempts.append(stooq_rows(member, lines))
            best = choose_best(attempts, day0)
        if not best or pre_count(best["rows"], day0) < MIN_PRE_DAY0:
            attempts.append(yahoo_rows(member, lines))
            best = choose_best(attempts, day0)

        attempt_notes = " | ".join(
            f"{item['provider']}:{'OK' if item.get('ok') else 'NO'}({item.get('notes','')[:80]})"
            for item in attempts
        )
        if not best:
            gap_summaries.append({
                "candidate_id": cid,
                "offeree": member["offeree"],
                "historical_tidm": member["historical_ticker"],
                "verified_day0": day0,
                "provider": "",
                "identity_mode": "",
                "pages": 0,
                "first_date": "",
                "last_date": "",
                "total_rows": 0,
                "pre_day0_sessions": 0,
                "at_least_150": "NO",
                "at_least_200": "NO",
                "day0_present": "NO",
                "retrieval_notes": attempt_notes,
                "major_qc_issue": "No provider returned usable OHLCV",
                "pilot_qc_status": "RETRIEVAL_FAILED",
                "filled": "NO",
            })
            log(lines, f"{cid} FAILED all providers")
            continue

        rows: list[Row] = best["rows"]
        out = PROCESSED_DIR / f"{cid}_{member['historical_ticker'].replace('/', '_')}_{best['provider'].lower()}.csv"
        write_csv(out, [{k: row[k] for k in ("Date", "Open", "High", "Low", "Close", "Volume", "candidate_id", "source", "source_url")} for row in rows])
        summary = qc_summary(rows, day0, {
            "candidate_id": cid,
            "offeree": member["offeree"],
            "historical_tidm": member["historical_ticker"],
            "verified_day0": day0,
            "provider": best["provider"],
            "identity_mode": best.get("identity_mode", ""),
            "pages": best.get("pages", ""),
            "retrieval_notes": attempt_notes,
            "filled": "YES" if pre_count(rows, day0) >= MIN_PRE_DAY0 else "PARTIAL",
        })
        gap_summaries.append(summary)
        log(lines, f"{cid} BEST {best['provider']} pre={summary['pre_day0_sessions']} filled={summary['filled']}")
        if index < len(gaps) - 1:
            time.sleep(REQUEST_DELAY_SECONDS)

    write_csv(SUMMARY_PATH, gap_summaries)

    # Combined coverage: prefer original LiveCharts if >=150, else gap fill if better
    gap_by_id: dict[str, Record] = {row["candidate_id"]: row for row in gap_summaries}
    combined: list[Record] = []
    for row in lc_rows:
        cid = row["candidate_id"]
        pre = int(row.get("pre_day0_sessions") or 0)
        if pre >= MIN_PRE_DAY0:
            combined.append({
                "candidate_id": cid,
                "offeree": row["offeree"],
                "historical_tidm": row["historical_tidm"],
                "verified_day0": row["verified_day0"],
                "provider": "LiveCharts",
                "pre_day0_sessions": pre,
                "at_least_150": row.get("at_least_150"),
                "at_least_200": row.get("at_least_200"),
                "day0_present": row.get("day0_present"),
                "pilot_qc_status": row.get("pilot_qc_status"),
                "source_status": "LIVECHARTS_OK",
            })
        elif cid in gap_by_id:
            g = gap_by_id[cid]
            combined.append({
                "candidate_id": cid,
                "offeree": g["offeree"],
                "historical_tidm": g["historical_tidm"],
                "verified_day0": g["verified_day0"],
                "provider": g.get("provider") or "NONE",
                "pre_day0_sessions": g.get("pre_day0_sessions", 0),
                "at_least_150": g.get("at_least_150"),
                "at_least_200": g.get("at_least_200"),
                "day0_present": g.get("day0_present"),
                "pilot_qc_status": g.get("pilot_qc_status"),
                "source_status": f"GAP_{g.get('filled', 'NO')}_{g.get('provider') or 'NONE'}",
            })
        else:
            combined.append({
                "candidate_id": cid,
                "offeree": row["offeree"],
                "historical_tidm": row["historical_tidm"],
                "verified_day0": row["verified_day0"],
                "provider": "NONE",
                "pre_day0_sessions": pre,
                "at_least_150": "NO",
                "at_least_200": "NO",
                "day0_present": row.get("day0_present"),
                "pilot_qc_status": row.get("pilot_qc_status"),
                "source_status": "UNRESOLVED",
            })
    write_csv(COMBINED_PATH, combined)

    ok150 = sum(1 for row in combined if row.get("at_least_150") == "YES")
    ok200 = sum(1 for row in combined if row.get("at_least_200") == "YES")
    failed = sum(1 for row in combined if row.get("at_least_150") != "YES")
    filled = sum(1 for row in gap_summaries if row.get("filled") in {"YES", "PARTIAL"})
    log(lines, f"DONE_GAPS gaps={len(gaps)} filled_or_partial={filled} combined_>=150={ok150}/289 combined_>=200={ok200}/289 still_short={failed}")
    LOG_PATH.write_text("\n".join(lines) + "\n")
    PROGRESS = {
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "gaps": len(gaps),
        "filled_or_partial": filled,
        "combined_at_least_150": ok150,
        "combined_at_least_200": ok200,
        "still_short": failed,
    }
    (PROCESSED_DIR / "gap_fill_progress.json").write_text(json.dumps(PROGRESS, indent=2) + "\n")
    print(f"summary {SUMMARY_PATH}", flush=True)
    print(f"combined {COMBINED_PATH}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
