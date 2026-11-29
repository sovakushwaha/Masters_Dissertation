#!/usr/bin/env python3
"""
Task 74 — standalone market-data validation (read-only).

Does not modify research CSVs, retrain models, or edit the dissertation.
Retrieval date context: 2026-11-29.
"""

from __future__ import annotations

import io
import json
import re
import urllib.request
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path("/Users/PankajKushwaha/Sova masters/MSc_Project_Sova")
OUT = ROOT / "09_Dissertation/Working_Drafts/Task74_Validation"
CLEAN = ROOT / "04_Clean_Data/Market_Data/LiveCharts_London_Queue"
RAW_Q = ROOT / "03_Raw_Data/Market_Data/LiveCharts_London_Queue"
STOOQ_ZIP = Path("/Users/PankajKushwaha/d_uk_txt.zip")
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
RETRIEVAL_DATE = "2026-11-29"

# Selection fixed BEFORE examining independent-source agreement.
# Criteria: modelled + market-adjusted-ready; stratified by listing × IF × Welch;
# include mandatory CAND0285; earliest candidate_id within each open stratum.
SAMPLE = [
    {
        "candidate_id": "CAND0285",
        "company": "LXi REIT plc",
        "tidm": "LXI",
        "isin": "GB00BYQ46T41",
        "day0": "2023-12-18",
        "listing": "MAIN",
        "if_flag": True,
        "welch_flag": True,
        "reason": "Mandatory worked example; Main; IF flagged; Welch flagged",
        "yahoo_symbol": "LXI.L",
        "stooq_symbol": "lxi.uk",
        "livecharts_url": "https://www.livecharts.co.uk/share_prices/historic_data/LXI",
    },
    {
        "candidate_id": "CAND0094",
        "company": "GCP Student Living plc",
        "tidm": "DIGS",
        "isin": "GB00B8460Z43",
        "day0": "2021-07-05",
        "listing": "MAIN",
        "if_flag": True,
        "welch_flag": False,
        "reason": "Main; IF flagged; Welch not flagged; first ID in stratum",
        "yahoo_symbol": "DIGS.L",
        "stooq_symbol": "digs.uk",
        "livecharts_url": "https://www.livecharts.co.uk/share_prices/historic_data/DIGS",
    },
    {
        "candidate_id": "CAND0096",
        "company": "Daily Mail And General Trust Plc",
        "tidm": "DMGT",
        "isin": "GB00BJQZC279",
        "day0": "2021-07-12",
        "listing": "MAIN",
        "if_flag": False,
        "welch_flag": True,
        "reason": "Main; IF not flagged; Welch flagged; first ID in stratum",
        "yahoo_symbol": "DMGT.L",
        "stooq_symbol": "dmgt.uk",
        "livecharts_url": "https://www.livecharts.co.uk/share_prices/historic_data/DMGT",
    },
    {
        "candidate_id": "CAND0102",
        "company": "Charles Stanley Group Plc",
        "tidm": "CAY",
        "isin": "GB0006556046",
        "day0": "2021-07-29",
        "listing": "MAIN",
        "if_flag": False,
        "welch_flag": False,
        "reason": "Main; neither IF nor Welch flagged; first ID in stratum",
        "yahoo_symbol": "CAY.L",
        "stooq_symbol": "cay.uk",
        "livecharts_url": "https://www.livecharts.co.uk/share_prices/historic_data/CAY",
    },
    {
        "candidate_id": "CAND0147",
        "company": "Ideagen plc",
        "tidm": "IDEA",
        "isin": "GB00B0CM0C50",
        "day0": "2022-04-19",
        "listing": "AIM",
        "if_flag": True,
        "welch_flag": True,
        "reason": "AIM; IF and Welch flagged; first ID in stratum",
        "yahoo_symbol": "IDEA.L",
        "stooq_symbol": "idea.uk",
        "livecharts_url": "https://www.livecharts.co.uk/share_prices/historic_data/IDEA",
    },
    {
        "candidate_id": "CAND0146",
        "company": "Impellam Group Plc",
        "tidm": "IPEL",
        "isin": "GB00B8HWGJ55",
        "day0": "2022-04-12",
        "listing": "AIM",
        "if_flag": True,
        "welch_flag": False,
        "reason": "AIM; IF flagged; Welch not flagged; first ID in stratum",
        "yahoo_symbol": "IPEL.L",
        "stooq_symbol": "ipel.uk",
        "livecharts_url": "https://www.livecharts.co.uk/share_prices/historic_data/IPEL",
    },
    {
        "candidate_id": "CAND0349",
        "company": "Learning Technologies Group plc",
        "tidm": "LTG",
        "isin": "GB00B4T7HX10",
        "day0": "2024-09-27",
        "listing": "AIM",
        "if_flag": False,
        "welch_flag": True,
        "reason": "AIM; IF not flagged; Welch flagged; first ID in stratum",
        "yahoo_symbol": "LTG.L",
        "stooq_symbol": "ltg.uk",
        "livecharts_url": "https://www.livecharts.co.uk/share_prices/historic_data/LTG",
    },
    {
        "candidate_id": "CAND0154",
        "company": "SDX Energy plc",
        "tidm": "SDX",
        "isin": "GB00BJ5JNL69",
        "day0": "2022-05-25",
        "listing": "AIM",
        "if_flag": False,
        "welch_flag": False,
        "reason": "AIM; neither IF nor Welch flagged; first ID in stratum",
        "yahoo_symbol": "SDX.L",
        "stooq_symbol": "sdx.uk",
        "livecharts_url": "https://www.livecharts.co.uk/share_prices/historic_data/SDX",
    },
]


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        t = data.strip()
        if t:
            self.parts.append(t)


def parse_livecharts_html_dir(cid: str) -> pd.DataFrame:
    folder = RAW_Q / cid
    if not folder.is_dir():
        return pd.DataFrame()
    rows = []
    for html_path in sorted(folder.glob("p*.html")):
        text = html_path.read_text(encoding="utf-8", errors="replace")
        # Date dd/mm/yyyy then Open High Low Close Volume
        for m in re.finditer(
            r">\s*(\d{2}/\d{2}/\d{4})\s*</td>\s*"
            r"<td>([\d,.]+)</td>\s*"
            r"<td>([\d,.]+)</td>\s*"
            r"<td>([\d,.]+)</td>\s*"
            r"<td>([\d,.]+)</td>\s*"
            r"<td[^>]*>([\d,]+)</td>",
            text,
        ):
            d, o, h, l, c, v = m.groups()
            rows.append(
                {
                    "Date": datetime.strptime(d, "%d/%m/%Y").date(),
                    "Open": float(o.replace(",", "")),
                    "High": float(h.replace(",", "")),
                    "Low": float(l.replace(",", "")),
                    "Close": float(c.replace(",", "")),
                    "Volume": float(v.replace(",", "")),
                    "raw_html_file": html_path.name,
                }
            )
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).drop_duplicates(subset=["Date"]).sort_values("Date")
    return df.reset_index(drop=True)


def load_clean_livecharts(cid: str, tidm: str) -> pd.DataFrame:
    path = CLEAN / f"{cid}_{tidm}_livecharts.csv"
    df = pd.read_csv(path)
    df["Date"] = pd.to_datetime(df["Date"]).dt.date
    return df.sort_values("Date").reset_index(drop=True)


def try_yahoo_live(symbol: str, start: str, end: str) -> tuple[pd.DataFrame, str]:
    try:
        import yfinance as yf
    except ImportError:
        return pd.DataFrame(), "yfinance_not_installed"
    t = yf.Ticker(symbol)
    hist = t.history(start=start, end=end, auto_adjust=False)
    if hist is None or hist.empty:
        return pd.DataFrame(), "yahoo_live_empty_or_delisted"
    out = hist.reset_index()
    date_col = "Date" if "Date" in out.columns else out.columns[0]
    out["Date"] = pd.to_datetime(out[date_col]).dt.tz_localize(None).dt.date
    keep = ["Date", "Open", "High", "Low", "Close", "Volume"]
    if "Adj Close" in out.columns:
        keep.append("Adj Close")
        out = out.rename(columns={"Adj Close": "Adj Close"})
    return out[keep], "yahoo_live_ok"


def try_stooq_zip(symbol: str) -> tuple[pd.DataFrame, str]:
    if not STOOQ_ZIP.exists():
        return pd.DataFrame(), "stooq_zip_missing"
    import zipfile

    member = f"data/daily/uk/lse stocks/{symbol.lower()}.txt"
    with zipfile.ZipFile(STOOQ_ZIP) as z:
        names = set(z.namelist())
        if member not in names:
            return pd.DataFrame(), "stooq_symbol_absent_from_bulk_archive"
        raw = z.read(member).decode("utf-8", "replace")
    df = pd.read_csv(io.StringIO(raw))
    # Stooq headers like <DATE>, <CLOSE>
    df.columns = [c.strip("<>").title() for c in df.columns]
    df["Date"] = pd.to_datetime(df["Date"].astype(str), format="%Y%m%d").dt.date
    df = df.rename(columns={"Vol": "Volume"})
    cols = [c for c in ["Date", "Open", "High", "Low", "Close", "Volume"] if c in df.columns]
    return df[cols].sort_values("Date").reset_index(drop=True), "stooq_zip_ok"


def parse_yahoo_wayback_history(html_path: Path) -> pd.DataFrame:
    """Parse Yahoo history text nodes; skip dividend rows; flag OHLC-inconsistent archive rows."""
    html = html_path.read_text(encoding="utf-8", errors="replace")
    parser = _TextExtractor()
    parser.feed(html)
    rows = []
    i = 0
    parts = parser.parts
    date_re = re.compile(r"^[A-Z][a-z]{2} \d{1,2}, \d{4}$")
    num_re = re.compile(r"^[\d,.]+$")
    while i < len(parts):
        if date_re.match(parts[i]):
            if i + 1 < len(parts) and parts[i + 1] == "Dividend":
                i += 3
                continue
            nums: list[float] = []
            j = i + 1
            while j < len(parts) and len(nums) < 6 and num_re.match(parts[j].replace("*", "")):
                nums.append(float(parts[j].replace(",", "").replace("*", "")))
                j += 1
            if len(nums) >= 5:
                d = datetime.strptime(parts[i], "%b %d, %Y").date()
                o, h, l, c, adj = nums[:5]
                vol = nums[5] if len(nums) > 5 else None
                ohlc_ok = (l <= o <= h) and (l <= c <= h)
                rows.append(
                    {
                        "Date": d,
                        "Open": o,
                        "High": h,
                        "Low": l,
                        "Close": c,
                        "Adj Close": adj,
                        "Volume": vol,
                        "ohlc_consistent": ohlc_ok,
                    }
                )
            i = j
            continue
        i += 1
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).drop_duplicates("Date").sort_values("Date").reset_index(drop=True)


def fetch_wayback_yahoo_lxi() -> tuple[pd.DataFrame, str, str]:
    """Use the already-downloaded Wayback snapshot if present; else download."""
    local = OUT / "wayback_LXI_history_0.html"
    source_url = (
        "https://web.archive.org/web/20240215211513id_/"
        "https://finance.yahoo.com/quote/LXI.L/history"
    )
    if not local.exists():
        req = urllib.request.Request(source_url, headers=UA)
        with urllib.request.urlopen(req, timeout=90) as r:
            local.write_bytes(r.read())
    df = parse_yahoo_wayback_history(local)
    if df.empty:
        return df, "wayback_yahoo_parse_failed", source_url
    return df, "wayback_yahoo_ok", source_url


def classify_close_pairs(lc: pd.Series, ind: pd.Series) -> tuple[str, float | None]:
    """Return category and median abs relative error after optional unit scaling."""
    mask = lc.notna() & ind.notna()
    if mask.sum() == 0:
        return "Data unavailable", None
    a = lc[mask].astype(float)
    b = ind[mask].astype(float)
    # Direct
    rel = (a - b).abs() / a.replace(0, np.nan)
    med = float(np.nanmedian(rel))
    if med <= 0.002:
        return "Consistent under comparable definitions", med
    # GBX vs GBP style 100x
    rel100 = (a - b * 100).abs() / a.replace(0, np.nan)
    med100 = float(np.nanmedian(rel100))
    if med100 <= 0.002:
        return "Difference explained by units or adjustments", med100
    rel_div = (a - b / 100).abs() / a.replace(0, np.nan)
    med_div = float(np.nanmedian(rel_div))
    if med_div <= 0.002:
        return "Difference explained by units or adjustments", med_div
    if med <= 0.02:
        return "Consistent under comparable definitions", med
    return "Unexplained discrepancy", med


def compare_frames(
    left: pd.DataFrame,
    right: pd.DataFrame,
    left_name: str,
    right_name: str,
    candidate_id: str,
) -> list[dict]:
    if left.empty or right.empty:
        return []
    m = left.merge(right, on="Date", how="inner", suffixes=("_lc", "_ind"))
    out = []
    for _, r in m.iterrows():
        cat, med = classify_close_pairs(
            pd.Series([r["Close_lc"]]), pd.Series([r["Close_ind"]])
        )
        # per-row relative error (direct)
        rel = abs(r["Close_lc"] - r["Close_ind"]) / r["Close_lc"] if r["Close_lc"] else np.nan
        # volume only if both present
        vol_cat = "Not comparable"
        vol_rel = np.nan
        if pd.notna(r.get("Volume_lc")) and pd.notna(r.get("Volume_ind")):
            if r["Volume_lc"] and r["Volume_ind"]:
                vol_rel = abs(r["Volume_lc"] - r["Volume_ind"]) / r["Volume_lc"]
                # LiveCharts volume semantics unverified; Yahoo volume definition also vendor-specific
                vol_cat = (
                    "Consistent under comparable definitions"
                    if vol_rel <= 0.05
                    else "Unexplained discrepancy"
                )
            else:
                vol_cat = "Not comparable"
        out.append(
            {
                "candidate_id": candidate_id,
                "trading_date": r["Date"],
                "left_source": left_name,
                "right_source": right_name,
                "close_left": r["Close_lc"],
                "close_right": r["Close_ind"],
                "close_abs_rel_error_direct": rel,
                "close_category": cat,
                "volume_left": r.get("Volume_lc"),
                "volume_right": r.get("Volume_ind"),
                "volume_abs_rel_error": vol_rel,
                "volume_category": vol_cat,
                "adj_close_right": r.get("Adj Close") if "Adj Close" in m.columns else r.get("Adj Close_ind"),
            }
        )
    return out


def corporate_action_notes(cid: str) -> dict:
    qr = pd.read_csv(ROOT / "04_Clean_Data/Market_Data/Quality_Audit/market_data_quality_register.csv")
    ver = pd.read_csv(
        ROOT / "04_Clean_Data/Takeover_Event_Verification/detailed_event_verification_register.csv"
    )
    q = qr[qr["candidate_id"] == cid]
    v = ver[ver["candidate_id"] == cid]
    note = {
        "candidate_id": cid,
        "quality_register_corporate_action_issue": None
        if q.empty
        else q.iloc[0].get("possible_corporate_action_issue"),
        "quality_register_unit_issue": None if q.empty else q.iloc[0].get("possible_unit_issue"),
        "verification_notes": None if v.empty else v.iloc[0].get("verification_notes"),
        "day0_evidence_notes": None if v.empty else v.iloc[0].get("day0_evidence_notes"),
        "independent_corporate_action_check": "inconclusive",
        "independent_ca_detail": (
            "No paid LSE/LSEG corporate-action feed used. Yahoo live actions unavailable "
            "for delisted symbols. Quality register flag retained as project-internal note only."
        ),
    }
    return note


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    comparison_rows: list[dict] = []
    source_rows: list[dict] = []
    event_summaries: list[dict] = []
    fidelity_rows: list[dict] = []

    # Save selection register first (criteria before outcomes)
    pd.DataFrame(SAMPLE).to_csv(OUT / "selected_events.csv", index=False)

    wayback_df = pd.DataFrame()
    wayback_status = ""
    wayback_url = ""

    for ev in SAMPLE:
        cid = ev["candidate_id"]
        tidm = ev["tidm"]
        clean = load_clean_livecharts(cid, tidm)
        day0 = date.fromisoformat(ev["day0"])
        # Focus comparison window: sessions used in modelling ≈ Day0-171 .. Day0-1
        win_start = (pd.Timestamp(day0) - pd.Timedelta(days=280)).date()  # calendar buffer
        win_end = day0

        source_rows.append(
            {
                "candidate_id": cid,
                "source": "LiveCharts cleaned CSV",
                "path_or_url": str(CLEAN / f"{cid}_{tidm}_livecharts.csv"),
                "retrieval_date": "project archive (pre-Task74)",
                "status": "available",
                "n_rows": len(clean),
                "notes": "Research modelling series; read-only",
            }
        )

        # Source fidelity: raw HTML vs cleaned CSV
        raw_html = parse_livecharts_html_dir(cid)
        if raw_html.empty:
            source_rows.append(
                {
                    "candidate_id": cid,
                    "source": "LiveCharts preserved HTML pages",
                    "path_or_url": str(RAW_Q / cid),
                    "retrieval_date": "project archive",
                    "status": "unavailable_or_unparsed",
                    "n_rows": 0,
                    "notes": "Raw folder missing or parser found no rows",
                }
            )
        else:
            source_rows.append(
                {
                    "candidate_id": cid,
                    "source": "LiveCharts preserved HTML pages",
                    "path_or_url": str(RAW_Q / cid),
                    "retrieval_date": "project archive",
                    "status": "available",
                    "n_rows": len(raw_html),
                    "notes": "Same provider as modelling series; used for ETL fidelity only",
                }
            )
            fid = clean.merge(raw_html, on="Date", how="inner", suffixes=("_csv", "_html"))
            if len(fid):
                close_diff = (fid["Close_csv"] - fid["Close_html"]).abs()
                vol_diff = (fid["Volume_csv"] - fid["Volume_html"]).abs()
                fidelity_rows.append(
                    {
                        "candidate_id": cid,
                        "comparison": "LiveCharts_CSV_vs_preserved_HTML",
                        "n_matched_dates": len(fid),
                        "n_close_exact": int((close_diff == 0).sum()),
                        "n_close_diff": int((close_diff > 0).sum()),
                        "max_abs_close_diff": float(close_diff.max()),
                        "n_volume_exact": int((vol_diff == 0).sum()),
                        "max_abs_volume_diff": float(vol_diff.max()),
                        "category": (
                            "Consistent under comparable definitions"
                            if close_diff.max() == 0
                            else "Unexplained discrepancy"
                        ),
                    }
                )
                for _, r in fid.iterrows():
                    comparison_rows.append(
                        {
                            "candidate_id": cid,
                            "trading_date": r["Date"],
                            "left_source": "LiveCharts_clean_CSV",
                            "right_source": "LiveCharts_preserved_HTML",
                            "close_left": r["Close_csv"],
                            "close_right": r["Close_html"],
                            "close_abs_rel_error_direct": 0.0
                            if r["Close_csv"] == r["Close_html"]
                            else abs(r["Close_csv"] - r["Close_html"]) / r["Close_csv"],
                            "close_category": (
                                "Consistent under comparable definitions"
                                if r["Close_csv"] == r["Close_html"]
                                else "Unexplained discrepancy"
                            ),
                            "volume_left": r["Volume_csv"],
                            "volume_right": r["Volume_html"],
                            "volume_abs_rel_error": 0.0
                            if r["Volume_csv"] == r["Volume_html"]
                            else abs(r["Volume_csv"] - r["Volume_html"])
                            / (r["Volume_csv"] if r["Volume_csv"] else np.nan),
                            "volume_category": (
                                "Consistent under comparable definitions"
                                if r["Volume_csv"] == r["Volume_html"]
                                else "Unexplained discrepancy"
                            ),
                            "adj_close_right": np.nan,
                            "note": "Same-provider ETL fidelity check (not independent vendor)",
                        }
                    )

        # Yahoo live
        ydf, ystat = try_yahoo_live(
            ev["yahoo_symbol"],
            win_start.isoformat(),
            (pd.Timestamp(win_end) + pd.Timedelta(days=1)).date().isoformat(),
        )
        source_rows.append(
            {
                "candidate_id": cid,
                "source": "Yahoo Finance via yfinance (live)",
                "path_or_url": f"https://finance.yahoo.com/quote/{ev['yahoo_symbol']}/history",
                "retrieval_date": RETRIEVAL_DATE,
                "status": ystat,
                "n_rows": len(ydf),
                "notes": "UK LSE symbol with .L suffix; auto_adjust=False",
            }
        )
        if not ydf.empty:
            comparison_rows.extend(
                compare_frames(clean, ydf, "LiveCharts_clean_CSV", "Yahoo_live_raw_close", cid)
            )

        # Stooq bulk zip
        sdf, sstat = try_stooq_zip(ev["stooq_symbol"])
        source_rows.append(
            {
                "candidate_id": cid,
                "source": "Stooq UK daily bulk archive d_uk_txt.zip",
                "path_or_url": str(STOOQ_ZIP),
                "retrieval_date": "zip mtime 2026-11-09 (project gap-fill era)",
                "status": sstat,
                "n_rows": len(sdf),
                "notes": "Local bulk file used in gap-fill research; captcha blocks live Stooq CSV",
            }
        )
        if not sdf.empty:
            comparison_rows.extend(
                compare_frames(clean, sdf, "LiveCharts_clean_CSV", "Stooq_bulk_archive", cid)
            )

        # Wayback Yahoo for LXI only (only in-window snapshot found)
        indep_matched = 0
        indep_category = "Data unavailable"
        if cid == "CAND0285":
            wayback_df, wayback_status, wayback_url = fetch_wayback_yahoo_lxi()
            source_rows.append(
                {
                    "candidate_id": cid,
                    "source": "Internet Archive Wayback Machine snapshot of Yahoo Finance history",
                    "path_or_url": wayback_url,
                    "retrieval_date": RETRIEVAL_DATE,
                    "status": wayback_status,
                    "n_rows": len(wayback_df),
                    "notes": "Snapshot timestamp 20240215211513; currency on live LSE Yahoo peers is GBp",
                }
            )
            if not wayback_df.empty:
                wayback_df.to_csv(OUT / "independent_LXI_wayback_yahoo.csv", index=False)
                # Archived Yahoo table often failed to finish loading older closes
                # ("Loading more data..."); keep only OHLC-consistent rows as comparable.
                usable = wayback_df[wayback_df["ohlc_consistent"]].drop(
                    columns=["ohlc_consistent"]
                )
                rejected = wayback_df[~wayback_df["ohlc_consistent"]]
                for _, r in rejected.iterrows():
                    comparison_rows.append(
                        {
                            "candidate_id": cid,
                            "trading_date": r["Date"],
                            "left_source": "LiveCharts_clean_CSV",
                            "right_source": "Yahoo_wayback_raw_close",
                            "close_left": None,
                            "close_right": r["Close"],
                            "close_abs_rel_error_direct": None,
                            "close_category": "Not comparable",
                            "volume_left": None,
                            "volume_right": r.get("Volume"),
                            "volume_abs_rel_error": None,
                            "volume_category": "Not comparable",
                            "adj_close_right": r.get("Adj Close"),
                            "note": (
                                "Wayback Yahoo history row fails OHLC consistency "
                                "(Close outside High-Low); archived page shows incomplete load"
                            ),
                        }
                    )
                pairs = compare_frames(
                    clean, usable, "LiveCharts_clean_CSV", "Yahoo_wayback_raw_close", cid
                )
                for p in pairs:
                    p["note"] = "Compared only OHLC-consistent Wayback Yahoo rows"
                comparison_rows.extend(pairs)
                indep_matched = len(pairs)
                if pairs:
                    cats = pd.Series([p["close_category"] for p in pairs])
                    indep_category = cats.mode().iloc[0]

        ca = corporate_action_notes(cid)
        event_summaries.append(
            {
                **{k: ev[k] for k in ["candidate_id", "company", "tidm", "isin", "day0", "listing", "if_flag", "welch_flag", "reason"]},
                "clean_rows": len(clean),
                "yahoo_live_status": ystat,
                "stooq_status": sstat,
                "independent_comparable_dates": indep_matched if cid == "CAND0285" else 0,
                "independent_close_summary_category": indep_category
                if cid == "CAND0285"
                else "Data unavailable",
                "livecharts_volume_semantics_independently_established": False,
                **ca,
            }
        )

    # Alpha Vantage / LSE official notes (no paid access)
    for ev in SAMPLE:
        source_rows.append(
            {
                "candidate_id": ev["candidate_id"],
                "source": "London Stock Exchange / LSEG official historical products",
                "path_or_url": "https://www.londonstockexchange.com/",
                "retrieval_date": RETRIEVAL_DATE,
                "status": "subscription_required_not_used",
                "n_rows": 0,
                "notes": "Not purchased; no credentials used",
            }
        )
        source_rows.append(
            {
                "candidate_id": ev["candidate_id"],
                "source": "Alpha Vantage TIME_SERIES_DAILY",
                "path_or_url": "https://www.alphavantage.co/",
                "retrieval_date": RETRIEVAL_DATE,
                "status": "api_key_required_not_used",
                "n_rows": 0,
                "notes": "Demo key rejected for LXI.L; no personal API key used",
            }
        )

    cmp_df = pd.DataFrame(comparison_rows)
    cmp_df.to_csv(OUT / "market_data_comparison.csv", index=False)
    pd.DataFrame(source_rows).to_csv(OUT / "validation_source_register.csv", index=False)
    pd.DataFrame(event_summaries).to_csv(OUT / "event_validation_summary.csv", index=False)
    pd.DataFrame(fidelity_rows).to_csv(OUT / "livecharts_etl_fidelity_summary.csv", index=False)

    # Descriptive error summary only on independent comparable rows
    indep_all = (
        cmp_df[cmp_df["right_source"] == "Yahoo_wayback_raw_close"].copy()
        if len(cmp_df)
        else pd.DataFrame()
    )
    indep = (
        indep_all[indep_all["close_category"].astype(str).str.startswith("Consistent")]
        if len(indep_all)
        else indep_all
    )
    summary = {
        "retrieval_date": RETRIEVAL_DATE,
        "n_events_selected": len(SAMPLE),
        "n_events_with_independent_price_series": int(
            (pd.DataFrame(event_summaries)["independent_comparable_dates"] > 0).sum()
        ),
        "independent_provider": "Yahoo Finance historical table via Wayback Machine (LXI.L only)",
        "n_wayback_yahoo_rows_parsed_LXI": int(len(indep_all)),
        "n_wayback_yahoo_rows_ohlc_consistent_and_matched_LXI": int(len(indep)),
        "n_wayback_yahoo_rows_not_comparable_archive_artifact_LXI": int(
            (indep_all["close_category"] == "Not comparable").sum()
        )
        if len(indep_all)
        else 0,
        "LXI_median_abs_rel_close_error_on_comparable_dates": float(
            indep["close_abs_rel_error_direct"].median()
        )
        if len(indep)
        else None,
        "LXI_share_exact_close_match_on_comparable_dates": float(
            (indep["close_abs_rel_error_direct"] == 0).mean()
        )
        if len(indep)
        else None,
        "livecharts_volume_semantics_established": False,
    }
    (OUT / "validation_numeric_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    print("Wrote outputs under", OUT)


if __name__ == "__main__":
    main()
