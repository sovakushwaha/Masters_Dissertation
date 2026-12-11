#!/usr/bin/env python3
"""Download FTSE All-Share and AIM All-Share closes and build the Day 0 listing register.

Listing segments for the 124 vague "London Stock Exchange" events come from the
completed Task 41 Day 0 RNS/scheme/delisting classifications. Explicit AIM /
Main Market labels already in the modelling manifest are kept. Missing Yahoo
index days are recorded; prices are not invented.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd
import yfinance as yf  # pyright: ignore[reportMissingTypeStubs]

from benchmark_utils import (
    BENCHMARK_DIR,
    FTAI_PATH,
    FTAS_PATH,
    LISTING_PATH,
    ROOT,
    index_return_map,
    load_index_close_map,
    parse_iso,
)

MANIFEST = ROOT / "06_Results" / "Exploratory_Model_01" / "exploratory_input_manifest.csv"
FEATURES = ROOT / "06_Results" / "Exploratory_Model_01" / "exploratory_daily_features.csv"
QC_PATH = BENCHMARK_DIR / "benchmark_coverage_qc.csv"
README_PATH = BENCHMARK_DIR / "README.md"
TASK41_TRANSCRIPT = (
    ROOT / "04_Clean_Data" / "Market_Data_Eligibility" / "task41_day0_listing_segments.md"
)
DOWNLOAD_START = "2020-09-01"
DOWNLOAD_END = "2026-03-10"

# --------------dowloading and saving the FTSE All-Share and AIM All-Share closes----------------
def download_index(ticker: str, path: Path) -> pd.DataFrame:
    # yfinance types the result as DataFrame | None; it is a DataFrame here.
    raw = cast(pd.DataFrame, yf.download(  # pyright: ignore[reportUnknownMemberType]
        ticker,
        start=DOWNLOAD_START,
        end=DOWNLOAD_END,
        progress=False,
        auto_adjust=False,
    ))
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    if raw.empty:
        raise SystemExit(f"No rows downloaded for {ticker}.")
    frame = raw.reset_index()
    frame["Date"] = pd.to_datetime(frame["Date"]).dt.strftime("%Y-%m-%d")
    keep = ["Date", "Open", "High", "Low", "Close", "Adj Close", "Volume"]
    for column in keep:
        if column not in frame.columns:
            frame[column] = np.nan
    out = frame[keep].copy()
    out.insert(1, "Ticker", ticker)
    # Drop rows with a non-positive or missing close. Do not invent values.
    closes = pd.to_numeric(out["Close"], errors="coerce")
    out = out[closes.notna() & (closes > 0)].copy()
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False)
    return out


def parse_task41_segments(path: Path) -> dict[tuple[str, str], str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    pattern = re.compile(
        r"^\| ([^|]+) \| ([A-Z0-9.\']+) \| (\d{4}-\d{2}-\d{2}) \| (AIM|Main Market[^|]*) \|",
        re.M,
    )
    mapping: dict[tuple[str, str], str] = {}
    for _company, ticker, day0, market in pattern.findall(text):
        segment = "AIM" if market.strip().startswith("AIM") else "MAIN"
        mapping[(ticker.strip(), day0)] = segment
    if len(mapping) != 124:
        raise SystemExit(f"Expected 124 Task 41 ticker-day pairs, found {len(mapping)}.")
    return mapping


def task41_from_listing_register(path: Path) -> dict[tuple[str, str], str]:
    """Reuse Task 41 segments already saved in the listing register."""
    frame = pd.read_csv(path, dtype=str)
    part = frame[frame["classification_source"] == "TASK41_DAY0_RNS"]
    mapping: dict[tuple[str, str], str] = {}
    for item in part.itertuples(index=False):
        key = (str(item.historical_tidm).strip(), str(item.verified_day0)[:10])
        mapping[key] = str(item.listing_segment).strip()
    if len(mapping) != 124:
        raise SystemExit(
            f"Expected 124 Task 41 rows in listing register, found {len(mapping)}."
        )
    return mapping


def load_task41_segments() -> dict[tuple[str, str], str]:
    if TASK41_TRANSCRIPT.exists():
        return parse_task41_segments(TASK41_TRANSCRIPT)
    if LISTING_PATH.exists():
        return task41_from_listing_register(LISTING_PATH)
    raise SystemExit(
        "Need task41_day0_listing_segments.md or an existing listing register."
    )


def segment_from_manifest_market(market: str) -> str | None:
    text = (market or "").strip()
    if text.startswith("AIM"):
        return "AIM"
    if "Specialist Fund" in text or text.startswith("Main Market"):
        return "MAIN"
    return None


def build_listing_register(task41: dict[tuple[str, str], str]) -> pd.DataFrame:
    manifest = pd.read_csv(MANIFEST, dtype=str)
    modelled = manifest[manifest["price_model_included"] == "YES"].copy()
    if len(modelled) != 177:
        raise SystemExit(f"Expected 177 modelled events, found {len(modelled)}.")
    rows: list[dict[str, object]] = []
    for item in modelled.itertuples(index=False):
        explicit = segment_from_manifest_market(cast(str, item.market))
        source = "MANIFEST_EXPLICIT"
        segment = explicit
        if segment is None:
            key = (str(item.historical_tidm).strip(), str(item.verified_day0)[:10])
            segment = task41.get(key) or task41.get((key[0].rstrip("."), key[1]))
            source = "TASK41_DAY0_RNS"
        if segment not in {"AIM", "MAIN"}:
            raise SystemExit(f"No listing segment for {item.candidate_id}.")
        ticker = "^FTAI" if segment == "AIM" else "^FTAS"
        rows.append({
            "candidate_id": item.candidate_id,
            "company": item.company,
            "verified_day0": item.verified_day0,
            "historical_tidm": item.historical_tidm,
            "source_market_label": item.market,
            "listing_segment": segment,
            "benchmark_ticker": ticker,
            "classification_source": source,
            "notes": (
                "Specialist Fund Segment assigned to FTSE All-Share."
                if "Specialist Fund" in str(item.market)
                else ""
            ),
        })
    frame = pd.DataFrame(rows)
    if frame["candidate_id"].nunique() != 177:
        raise SystemExit("Listing register is not unique by candidate_id.")
    counts = Counter(frame["listing_segment"])
    if counts["AIM"] != 95 or counts["MAIN"] != 82:
        raise SystemExit(f"Unexpected segment counts: {counts}")
    LISTING_PATH.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(LISTING_PATH, index=False)
    return frame


def write_coverage_qc(listing: pd.DataFrame) -> pd.DataFrame:
    features = pd.read_csv(FEATURES, dtype=str)
    returns = {
        "^FTAS": index_return_map(load_index_close_map(FTAS_PATH)),
        "^FTAI": index_return_map(load_index_close_map(FTAI_PATH)),
    }
    rows: list[dict[str, object]] = []
    for item in listing.itertuples(index=False):
        part = features[features["candidate_id"] == item.candidate_id]
        index_returns = returns[cast(str, item.benchmark_ticker)]
        missing_dates: list[str] = []
        for row in part.itertuples(index=False):
            if row.period == "LAG_CLOSE":
                continue
            day = parse_iso(row.trading_date)
            company_return = pd.to_numeric(pd.Series([row.daily_return]), errors="coerce").iloc[0]
            if day is None or not np.isfinite(company_return):
                continue
            if day not in index_returns:
                missing_dates.append(f"{row.trading_date}:{row.period}")
        training_event_missing = [
            item_date for item_date in missing_dates
            if item_date.endswith(":TRAINING") or item_date.endswith(":EVENT")
        ]
        rows.append({
            "candidate_id": item.candidate_id,
            "company": item.company,
            "listing_segment": item.listing_segment,
            "benchmark_ticker": item.benchmark_ticker,
            "n_feature_rows": len(part),
            "n_missing_index_returns_all_periods": len(missing_dates),
            "n_missing_index_returns_training_event": len(training_event_missing),
            "market_adjusted_model_ready": "YES" if not training_event_missing else "NO",
            "missing_training_event_dates": "|".join(training_event_missing),
        })
    frame = pd.DataFrame(rows)
    frame.to_csv(QC_PATH, index=False)
    return frame


def write_readme(listing: pd.DataFrame, qc: pd.DataFrame) -> None:
    ready = int((qc["market_adjusted_model_ready"] == "YES").sum())
    text = f"""# Market benchmarks

Daily closing levels downloaded with open-source `yfinance` from Yahoo Finance.

| File | Index | Yahoo ticker |
| --- | --- | --- |
| `ftse_all_share_daily.csv` | FTSE All-Share | `^FTAS` |
| `ftse_aim_all_share_daily.csv` | FTSE AIM All-Share | `^FTAI` |

Download window: {DOWNLOAD_START} to {DOWNLOAD_END} (end exclusive in yfinance).

Listing segments for the 177 modelled events are in
`../Market_Data_Eligibility/day0_listing_segment_register.csv`.
Counts: AIM {int((listing['listing_segment']=='AIM').sum())},
Main Market family {int((listing['listing_segment']=='MAIN').sum())}.

Events with complete training and evaluation market-adjusted returns: {ready} of 177.
Missing AIM index closes are left blank. They are not filled.
"""
    README_PATH.write_text(text, encoding="utf-8")


def main() -> None:
    ftas = download_index("^FTAS", FTAS_PATH)
    ftai = download_index("^FTAI", FTAI_PATH)
    task41 = load_task41_segments()
    listing = build_listing_register(task41)
    qc = write_coverage_qc(listing)
    write_readme(listing, qc)
    print("ftas_rows", len(ftas), "range", ftas["Date"].min(), ftas["Date"].max())
    print("ftai_rows", len(ftai), "range", ftai["Date"].min(), ftai["Date"].max())
    print("listing", Counter(listing["listing_segment"]))
    print("model_ready", int((qc["market_adjusted_model_ready"] == "YES").sum()))
    print("model_not_ready", int((qc["market_adjusted_model_ready"] == "NO").sum()))
    print("wrote", FTAS_PATH)
    print("wrote", FTAI_PATH)
    print("wrote", LISTING_PATH)
    print("wrote", QC_PATH)


if __name__ == "__main__":
    main()
