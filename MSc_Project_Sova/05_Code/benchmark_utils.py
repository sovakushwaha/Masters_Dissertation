"""Shared helpers for FTSE All-Share / AIM All-Share market-adjusted returns.

Used by the exploratory model and follow-up scripts. Does not invent missing
index values. Specialist Fund Segment events use the Main Market All-Share.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BENCHMARK_DIR = ROOT / "04_Clean_Data" / "Market_Data" / "Benchmarks"
LISTING_PATH = ROOT / "04_Clean_Data" / "Market_Data_Eligibility" / "day0_listing_segment_register.csv"
FTAS_PATH = BENCHMARK_DIR / "ftse_all_share_daily.csv"
FTAI_PATH = BENCHMARK_DIR / "ftse_aim_all_share_daily.csv"



# ------7 features used in the anomaly detection models--------------
MAIN_FEATURES = [
    "daily_return",
    "absolute_daily_return",
    "high_low_range",
    "rolling_volatility",
    "relative_volume",
    "log1p_reported_volume",
    "market_adjusted_return",
]


def parse_iso(value: object) -> date | None:
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


# pandas types every itertuples() cell as a general "Scalar" (which could even
# be bytes or complex), so the type checker rejects it for str() or float()
# uses. These two helpers state what the cells hold; nothing is converted.
def cell_text(value: object) -> str:
    """A cell from read_csv(dtype=str). A blank cell would still be NaN, as before."""
    return cast(str, value)


def cell_float(value: object) -> float:
    """float() of one cell. Raises TypeError or ValueError exactly like float()."""
    return float(cast(float, value))


def load_listing_segments(path: Path = LISTING_PATH) -> dict[str, dict[str, str]]:
    frame = pd.read_csv(path, dtype=str)
    required = {"candidate_id", "listing_segment", "benchmark_ticker"}
    missing = required - set(frame.columns)
    if missing:
        raise SystemExit(f"Listing register is missing columns: {sorted(missing)}")
    return {
        cell_text(row.candidate_id): {
            "listing_segment": cell_text(row.listing_segment),
            "benchmark_ticker": cell_text(row.benchmark_ticker),
            "classification_source": cell_text(getattr(row, "classification_source", "")),
        }
        for row in frame.itertuples(index=False)
    }


def load_index_close_map(path: Path) -> dict[date, float]:
    frame = pd.read_csv(path)
    if "Date" not in frame.columns or "Close" not in frame.columns:
        raise SystemExit(f"{path} must contain Date and Close columns.")
    closes: dict[date, float] = {}
    for row in frame.itertuples(index=False):
        day = parse_iso(row.Date)
        try:
            close = cell_float(row.Close)
        except (TypeError, ValueError):
            continue
        if day is None or not np.isfinite(close) or close <= 0:
            continue
        closes[day] = close
    return closes


def index_return_map(closes: dict[date, float]) -> dict[date, float]:
    ordered = sorted(closes.items())
    returns: dict[date, float] = {}
    for index in range(1, len(ordered)):
        day, close = ordered[index]
        previous = ordered[index - 1][1]
        if previous > 0 and np.isfinite(previous) and np.isfinite(close):
            returns[day] = (close / previous) - 1.0
    return returns

# --------------------market adjusted return calculations-------------------------
def load_benchmark_returns() -> dict[str, dict[date, float]]:
    return {
        "^FTAS": index_return_map(load_index_close_map(FTAS_PATH)),
        "^FTAI": index_return_map(load_index_close_map(FTAI_PATH)),
    }


def market_adjusted_return(
    company_return: float | None,
    trading_day: date | None,
    index_returns: dict[date, float],
) -> float:
    if trading_day is None or company_return is None:
        return np.nan
    if not np.isfinite(company_return):
        return np.nan
    index_return = index_returns.get(trading_day)
    if index_return is None or not np.isfinite(index_return):
        return np.nan
    return float(company_return - index_return)


def apply_market_adjusted_column(
    frame: pd.DataFrame,
    benchmark_ticker: str,
    benchmark_returns: dict[str, dict[date, float]],
) -> pd.DataFrame:
    returns = benchmark_returns[benchmark_ticker]
    values: list[float] = []
    for row in frame.itertuples(index=False):
        day = parse_iso(row.trading_date)
        try:
            company_return = cell_float(row.daily_return)
        except (TypeError, ValueError):
            company_return = np.nan
        values.append(market_adjusted_return(company_return, day, returns))
    out = frame.copy()
    out["market_adjusted_return"] = values
    out["benchmark_ticker"] = benchmark_ticker
    return out


def training_event_market_adjusted_complete(frame: pd.DataFrame) -> bool:
    used = frame.loc[frame["period"].isin(["TRAINING", "EVENT"]), "market_adjusted_return"]
    values = pd.to_numeric(used, errors="coerce").to_numpy(dtype=float)
    return len(values) == 130 and bool(np.isfinite(values).all())
