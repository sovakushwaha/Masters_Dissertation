#!/usr/bin/env python3
"""First exploratory anomaly experiment.

Selects a provisional subset from the local London queue, builds
pre-announcement features, and fits a price-only Isolation Forest, a
volume-proxy Isolation Forest, and a one-sided Welch volume test.

The inclusion rules are fixed in this file before any score is read.
No prices are downloaded and no source file is edited.
"""

from __future__ import annotations

# matplotlib and scipy leave some keyword arguments untyped, so strict
# checking reports every plotting call as "partially unknown". Silence
# only that report; all other strict checks stay on.
# pyright: reportUnknownMemberType=false

import csv
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.patches import Rectangle
from scipy import stats  # pyright: ignore[reportMissingTypeStubs]
from sklearn.ensemble import IsolationForest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark_utils import (  # noqa: E402
    MAIN_FEATURES,
    apply_market_adjusted_column,
    load_benchmark_returns,
    load_listing_segments,
    training_event_market_adjusted_complete,
)
QUEUE_PATH = ROOT / "04_Clean_Data" / "Market_Data_Eligibility" / "provisional_london_market_data_queue.csv"
QC_PATH = ROOT / "04_Clean_Data" / "Market_Data" / "Quality_Audit" / "market_data_quality_register.csv"
WINDOW_PATH = ROOT / "04_Clean_Data" / "Market_Data" / "Quality_Audit" / "event_window_readiness.csv"
RESULT_DIR = ROOT / "06_Results" / "Exploratory_Model_01"
FIGURE_DIR = ROOT / "07_Figures" / "Exploratory_Model_01"

# Positions are trading sessions before verified Day 0. Day 0 is excluded.
LAG_POSITION = -171
WARMUP = range(-170, -150)
TRAINING = range(-150, -30)
REFERENCE = range(-30, -10)
EVENT = range(-10, 0)
MODEL_POSITIONS = list(TRAINING) + list(EVENT)
VOL_LOOKBACK = 20
OHLC_TOLERANCE = 0.005
SCALE_RATIO = 5.0
N_ESTIMATORS = 200
RANDOM_STATE = 42
CONTAMINATION = 0.05
WELCH_THRESHOLD = 0.05
VOLUME_LABEL = "EXPLORATORY_UNVERIFIED_VOLUME_PROXY"

# Evidence review of 11 November 2026. These are input rules, not result filters.
IDENTITY_SUPPORTED_DESPITE_PARTIAL_PAGE = {
    "CAND0156",  # Countryside Properties renamed to Countryside Partnerships
    "CAND0158",  # Cairn Energy renamed to Capricorn; price scale is held separately
    "CAND0255",  # DX. is the admitted TIDM; the register omits the stop
    "CAND0311",  # BMO Commercial Property Trust renamed; ticker BCPT unchanged
    "CAND0408",  # First Derivatives renamed to FD Technologies
    "CAND0442",  # Inspects is a one-letter page spelling of Inspecs
}
IDENTITY_CONFLICT = {"CAND0328", "CAND0406", "CAND0289"}
IDENTITY_UNRESOLVED = {"CAND0466"}
CROSS_SOURCE_PRICE_HOLD = {"CAND0158"}  # about 4.05 times the Yahoo GBp close
SPECIAL_EVENT_HOLD = {"CAND0280", "CAND0304"}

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

PRICE_FEATURES = [
    "daily_return",
    "absolute_daily_return",
    "high_low_range",
    "rolling_volatility",
]
VOLUME_FEATURES = ["relative_volume", "log1p_reported_volume"]
# Main model: existing six features plus market-adjusted return.
PRICE_VOLUME_MARKET_FEATURES = list(MAIN_FEATURES)


def read_dicts(path: Path) -> list[dict[str, str]]:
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
        number = float(text)
    except ValueError:
        return None
    if not np.isfinite(number):
        return None
    return number


def required_float(value: str) -> float:
    """Read a number that an earlier check has already confirmed is present."""
    number = to_float(value)
    if number is None:
        raise ValueError(f"expected a number, found {value!r}")
    return number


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


def period_for(position: int) -> str:
    if position == LAG_POSITION:
        return "LAG_CLOSE"
    if position in WARMUP:
        return "WARMUP"
    if position in TRAINING:
        return "TRAINING"
    if position in REFERENCE:
        return "REFERENCE"
    if position in EVENT:
        return "EVENT"
    return "OUTSIDE"


def load_price_map(path: Path) -> dict[date, dict[str, str]]:
    grouped: dict[date, list[dict[str, str]]] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            item_day = parse_iso(row.get("Date", ""))
            if item_day is None:
                continue
            grouped.setdefault(item_day, []).append(row)
    cleaned: dict[date, dict[str, str]] = {}
    duplicates: list[date] = []
    for item_day, rows in grouped.items():
        if len(rows) > 1:
            signatures = {
                (row.get("Open"), row.get("High"), row.get("Low"), row.get("Close"), row.get("Volume"))
                for row in rows
            }
            if len(signatures) > 1:
                duplicates.append(item_day)
                continue
        cleaned[item_day] = rows[0]
    if duplicates:
        raise ValueError("conflicting duplicate dates: " + ",".join(day.isoformat() for day in duplicates[:5]))
    return cleaned


def ohlc_bad(row: dict[str, str]) -> bool:
    high = to_float(row.get("High", ""))
    low = to_float(row.get("Low", ""))
    open_ = to_float(row.get("Open", ""))
    close = to_float(row.get("Close", ""))
    if high is None or low is None or open_ is None or close is None:
        return True
    if min(high, low, open_, close) <= 0:
        return True
    if high + OHLC_TOLERANCE < low:
        return True
    for probe in (open_, close):
        if probe > high + OHLC_TOLERANCE or probe < low - OHLC_TOLERANCE:
            return True
    return False


def identity_status(candidate_id: str, qc_level: str) -> str:
    if candidate_id in IDENTITY_CONFLICT:
        return "IDENTITY_CONFLICT"
    if candidate_id in IDENTITY_UNRESOLVED:
        return "IDENTITY_UNRESOLVED"
    if qc_level == "STRONG" or candidate_id in IDENTITY_SUPPORTED_DESPITE_PARTIAL_PAGE:
        return "IDENTITY_SUPPORTED"
    if not qc_level:
        return "IDENTITY_NOT_ASSESSED"
    return "IDENTITY_NOT_SUFFICIENTLY_SUPPORTED"


def blank_number(value: float | None) -> str:
    if value is None or not np.isfinite(value):
        return ""
    return f"{value:.10g}"


def choose_example(candidate_ids: list[str]) -> str:
    ordered = sorted(candidate_ids)
    return ordered[len(ordered) // 2]

# --------model creation for isolation forest-------------
def fit_forest(frame: pd.DataFrame, features: list[str]) -> tuple[IsolationForest, np.ndarray, np.ndarray]:
    model = IsolationForest(
        n_estimators=N_ESTIMATORS,
        contamination=CONTAMINATION,
        random_state=RANDOM_STATE,
        n_jobs=1,
    )
    # -----------Selecting training and evaluation data
    training = frame.loc[frame["period"] == "TRAINING", features].to_numpy(dtype=float)
    evaluation = frame.loc[frame["period"] == "EVENT", features].to_numpy(dtype=float)
    if training.shape != (120, len(features)) or evaluation.shape != (10, len(features)):
        raise ValueError(f"unexpected shape training={training.shape} evaluation={evaluation.shape}")
    if not np.isfinite(training).all() or not np.isfinite(evaluation).all():
        raise ValueError("non-finite model input")
    # ----------training, scoring and prediction
    model.fit(training)
    scores = -model.decision_function(evaluation)
    flags = (model.predict(evaluation) == -1).astype(int)
    return model, scores, flags


def welch_row(candidate_id: str, company: str, reference: np.ndarray, event: np.ndarray) -> dict[str, object]:
    row: dict[str, object] = {
        "candidate_id": candidate_id,
        "company": company,
        "volume_status": VOLUME_LABEL,
        "reference_n": 20,
        "event_n": 10,
        "reference_start_session": -30,
        "reference_end_session": -11,
        "event_start_session": -10,
        "event_end_session": -1,
        "mean_reference_volume": "",
        "mean_event_volume": "",
        "mean_difference": "",
        "event_reference_mean_ratio": "",
        "t_statistic": "",
        "degrees_of_freedom": "",
        "one_sided_p_value": "",
        "comparison_threshold": WELCH_THRESHOLD,
        "above_threshold": "",
        "welch_status": "",
        "result_label": VOLUME_LABEL,
        "alternative_hypothesis": "mean event volume > mean reference volume",
    }
    if reference.shape != (20,) or event.shape != (10,) or not np.isfinite(reference).all() or not np.isfinite(event).all():
        row["welch_status"] = "NOT_CALCULATED_INVALID_INPUT"
        return row
    mean_reference = float(np.mean(reference))
    mean_event = float(np.mean(event))
    row["mean_reference_volume"] = blank_number(mean_reference)
    row["mean_event_volume"] = blank_number(mean_event)
    row["mean_difference"] = blank_number(mean_event - mean_reference)
    if mean_reference > 0:
        row["event_reference_mean_ratio"] = blank_number(mean_event / mean_reference)
    reference_variance = float(np.var(reference, ddof=1))
    event_variance = float(np.var(event, ddof=1))
    if reference_variance == 0 and event_variance == 0:
        row["welch_status"] = "UNDEFINED_ZERO_VARIANCE"
        return row

    # ---------------------performing actual welch test ------below in line 658 there is two datasets selection--------
    result = stats.ttest_ind(event, reference, equal_var=False, alternative="greater")
    # scipy ships without type information, so read the result fields by name.
    statistic = float(getattr(result, "statistic"))
    p_value = float(getattr(result, "pvalue"))
    degrees = float(getattr(result, "df"))
    if not np.isfinite(statistic) or not np.isfinite(p_value):
        row["welch_status"] = "UNDEFINED_TEST_STATISTIC"
        return row
    row["t_statistic"] = blank_number(statistic)
    row["degrees_of_freedom"] = blank_number(degrees)
    row["one_sided_p_value"] = blank_number(p_value)
    row["above_threshold"] = "YES" if p_value < WELCH_THRESHOLD else "NO"
    row["welch_status"] = "CALCULATED"
    return row


def shade_periods(axis: Axes, dates: list[pd.Timestamp], positions: list[int]) -> None:
    spans = [("WARMUP", "#d9d9d9"), ("TRAINING", "#c6dbef"), ("REFERENCE", "#fdd0a2"), ("EVENT", "#fcbba1")]
    for name, colour in spans:
        chosen = [dates[i] for i, position in enumerate(positions) if period_for(position) == name]
        if chosen:
            # matplotlib accepts dates here, although its type hints only list float.
            axis.axvspan(min(chosen), max(chosen), color=colour, alpha=0.35, label=name.title())  # pyright: ignore[reportArgumentType]


def main() -> None:
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    queue = read_dicts(QUEUE_PATH)
    qc = {row["candidate_id"]: row for row in read_dicts(QC_PATH)}
    windows = {row["candidate_id"]: row for row in read_dicts(WINDOW_PATH)}
    listing = load_listing_segments()
    benchmark_returns = load_benchmark_returns()
    if len(queue) != 289 or len({row["candidate_id"] for row in queue}) != 289:
        raise SystemExit("The queue does not contain 289 unique candidate IDs.")

    manifest: list[dict[str, str]] = []
    prepared: dict[str, pd.DataFrame] = {}
    for row in queue:
        candidate_id = row["candidate_id"]
        quality = qc[candidate_id]
        window = windows[candidate_id]
        if quality["verified_day0"] != row["verified_day0"] or window["verified_day0"] != row["verified_day0"]:
            raise SystemExit(f"{candidate_id} Day 0 does not match the queue.")
        identity = identity_status(candidate_id, quality.get("identity_evidence_level", ""))
        special = "YES" if candidate_id in SPECIAL_EVENT_HOLD or quality.get("special_event_review_flag") == "YES" else "NO"
        record: dict[str, str] = {
            "candidate_id": candidate_id,
            "company": row["offeree"],
            "verified_day0": row["verified_day0"],
            "historical_tidm": row["historical_ticker"],
            "market": row["verified_market"],
            "event_window_status": window["window_status"],
            "historical_identity_status": identity,
            "price_data_status": "",
            "volume_data_status": "",
            "special_event_review": special,
            "price_model_included": "NO",
            "volume_model_included": "NO",
            "welch_included": "NO",
            "listing_segment": listing.get(candidate_id, {}).get("listing_segment", ""),
            "benchmark_ticker": listing.get(candidate_id, {}).get("benchmark_ticker", ""),
            "market_adjusted_model_ready": "",
            "hold_reason": "",
            "notes": "",
        }
        if window["window_status"] == "NO_DATA" or not quality.get("processed_source_path"):
            record["price_data_status"] = "NO_SERIES"
            record["volume_data_status"] = "NO_SERIES"
            record["hold_reason"] = "NO_USABLE_PRICE_FILE"
            manifest.append(record)
            continue
        if window["window_status"] != "WINDOW_COMPLETE":
            record["price_data_status"] = "WINDOW_NOT_COMPLETE"
            record["volume_data_status"] = "NOT_ASSESSED"
            record["hold_reason"] = window["window_status"]
            manifest.append(record)
            continue
        if candidate_id in SPECIAL_EVENT_HOLD:
            record["price_data_status"] = "HELD_SPECIAL_EVENT"
            record["volume_data_status"] = "NOT_ASSESSED"
            record["hold_reason"] = "SPECIAL_EVENT_SUITABILITY_NOT_DECIDED"
            record["notes"] = "Capital-reduction and tender-offer suitability is still open."
            manifest.append(record)
            continue
        if identity == "IDENTITY_CONFLICT":
            record["price_data_status"] = "HELD_IDENTITY_CONFLICT"
            record["volume_data_status"] = "NOT_ASSESSED"
            record["hold_reason"] = "KNOWN_WRONG_SECURITY_CONFLICT"
            manifest.append(record)
            continue
        if identity != "IDENTITY_SUPPORTED":
            record["price_data_status"] = "HELD_IDENTITY"
            record["volume_data_status"] = "NOT_ASSESSED"
            record["hold_reason"] = identity
            manifest.append(record)
            continue
        if candidate_id in CROSS_SOURCE_PRICE_HOLD:
            record["price_data_status"] = "UNRESOLVED_CROSS_SOURCE_PRICE_SCALE"
            record["volume_data_status"] = "NOT_ASSESSED"
            record["hold_reason"] = "UNRESOLVED_CROSS_SOURCE_PRICE_SCALE"
            record["notes"] = "The rename is supported. The LiveCharts level is about 4.05 times the Yahoo GBp close on the checked dates."
            manifest.append(record)
            continue

        day0 = parse_iso(row["verified_day0"])
        if day0 is None:
            raise SystemExit(f"{candidate_id} has an unreadable verified Day 0.")
        path = ROOT / quality["processed_source_path"]
        try:
            prices = load_price_map(path)
        except (OSError, ValueError, csv.Error) as exc:
            record["price_data_status"] = "UNREADABLE"
            record["volume_data_status"] = "NOT_ASSESSED"
            record["hold_reason"] = "PRICE_FILE_UNREADABLE"
            record["notes"] = str(exc)
            manifest.append(record)
            continue
        expected = sessions_before(day0, 171)
        missing = [day for day in expected if day not in prices]
        if len(expected) != 171 or missing:
            record["price_data_status"] = "WARMUP_NOT_CONTIGUOUS"
            record["volume_data_status"] = "NOT_ASSESSED"
            record["hold_reason"] = "CONTIGUOUS_170_SESSION_WINDOW_OR_LAG_MISSING"
            record["notes"] = f"Missing {len(missing)} of the 171 sessions from Day -171 to Day -1."
            manifest.append(record)
            continue
        selected: list[tuple[int, date, dict[str, str]]] = []
        for offset, item_day in enumerate(expected):
            position = LAG_POSITION + offset
            price_row = prices[item_day]
            if ohlc_bad(price_row):
                record["price_data_status"] = "OHLC_INCONSISTENCY_IN_WINDOW"
                record["volume_data_status"] = "NOT_ASSESSED"
                record["hold_reason"] = "OHLC_INCONSISTENCY_IN_ANALYTICAL_WINDOW"
                record["notes"] = item_day.isoformat()
                selected = []
                break
            selected.append((position, item_day, price_row))
        if not selected:
            manifest.append(record)
            continue
        # ohlc_bad has already rejected any missing or non-positive close.
        closes = [required_float(item[2]["Close"]) for item in selected]
        scale_break = ""
        for earlier, later, left, right in zip(selected, selected[1:], closes, closes[1:]):
            if left in (None, 0) or right in (None, 0):
                continue
            ratio = right / left
            if ratio >= SCALE_RATIO or ratio <= 1 / SCALE_RATIO:
                scale_break = f"{earlier[1].isoformat()}->{later[1].isoformat()} ratio {ratio:.2f}"
                break
        if scale_break:
            record["price_data_status"] = "PRICE_SCALE_DISCONTINUITY_IN_WINDOW"
            record["volume_data_status"] = "NOT_ASSESSED"
            record["hold_reason"] = "PRICE_SCALE_DISCONTINUITY_IN_ANALYTICAL_WINDOW"
            record["notes"] = scale_break
            manifest.append(record)
            continue

# ----------7 featuresssssssssssssss


        feature_rows: list[dict[str, object]] = []
        returns: list[float] = [np.nan]
# -----------1st daily return-------
        for index in range(1, len(selected)):
            returns.append((closes[index] - closes[index - 1]) / closes[index - 1])
        volumes: list[float] = []
        for position, item_day, price_row in selected:
            volume = to_float(price_row.get("Volume", ""))
            volumes.append(np.nan if volume is None else volume)
            feature_rows.append({
                "candidate_id": candidate_id,
                "company": row["offeree"],
                "trading_date": item_day.isoformat(),
                "verified_day0": row["verified_day0"],
                "relative_session": position,
                "period": period_for(position),
                "close": closes[selected.index((position, item_day, price_row))] if False else None,
            })
        # Rebuild cleanly without the unused lookup above.
        feature_rows = []
        for index, (position, item_day, price_row) in enumerate(selected):
            close = closes[index]
            high = required_float(price_row["High"])
            low = required_float(price_row["Low"])
            volume = volumes[index]
            daily_return = returns[index]
# -----------4th rolling volatility-------
            prior_returns = [value for value in returns[max(0, index - VOL_LOOKBACK):index] if np.isfinite(value)]
            volatility = float(np.std(prior_returns, ddof=1)) if len(prior_returns) == VOL_LOOKBACK else np.nan
# -----------5th relative volume-------
            prior_volumes = [value for value in volumes[max(0, index - VOL_LOOKBACK):index] if np.isfinite(value)]
            if len(prior_volumes) == VOL_LOOKBACK and float(np.mean(prior_volumes)) > 0 and np.isfinite(volume):
                relative_volume = float(volume / np.mean(prior_volumes))
            else:
                relative_volume = np.nan
# -----------6th log1p reported volume-------
            log_volume = float(np.log1p(volume)) if np.isfinite(volume) and volume >= 0 else np.nan
            feature_rows.append({
                "candidate_id": candidate_id,
                "company": row["offeree"],
                "trading_date": item_day.isoformat(),
                "verified_day0": row["verified_day0"],
                "relative_session": position,
                "period": period_for(position),
                "close": close,
                "daily_return": daily_return,
# -----------2nd absolute daily return-------
                "absolute_daily_return": abs(daily_return) if np.isfinite(daily_return) else np.nan,
# -----------3rd high low range-------
                "high_low_range": (high - low) / close,
                "rolling_volatility": volatility,
                "reported_volume": volume,
                "log1p_reported_volume": log_volume,
                "relative_volume": relative_volume,
                "market_adjusted_return": np.nan,
                "volume_semantic_status": VOLUME_LABEL,
                "source_file": quality["processed_source_path"],
            })
        frame = pd.DataFrame(feature_rows)
        if candidate_id not in listing:
            record["price_data_status"] = "LISTING_SEGMENT_MISSING"
            record["volume_data_status"] = "NOT_ASSESSED"
            record["hold_reason"] = "LISTING_SEGMENT_MISSING"
            manifest.append(record)
            continue
# -----------7th market adjusted return-------
        frame = apply_market_adjusted_column(
            frame,
            listing[candidate_id]["benchmark_ticker"],
            benchmark_returns,
        )
        model_frame = frame[frame["period"].isin(["TRAINING", "EVENT"])]
        price_ready = np.isfinite(model_frame[PRICE_FEATURES].to_numpy(dtype=float)).all()
        if not price_ready or (frame["trading_date"] >= frame["verified_day0"]).any():
            record["price_data_status"] = "PRICE_FEATURES_NOT_FINITE"
            record["volume_data_status"] = "NOT_ASSESSED"
            record["hold_reason"] = "PRICE_FEATURES_NOT_FINITE"
            manifest.append(record)
            continue
        record["price_data_status"] = "USABLE_FOR_EXPLORATORY_PRICE_MODEL"
        record["price_model_included"] = "YES"
        record["listing_segment"] = listing[candidate_id]["listing_segment"]
        record["benchmark_ticker"] = listing[candidate_id]["benchmark_ticker"]
        record["market_adjusted_model_ready"] = (
            "YES" if training_event_market_adjusted_complete(frame) else "NO"
        )
        analytical_volumes = frame.loc[frame["period"].isin(["TRAINING", "REFERENCE", "EVENT"]), "reported_volume"]
        fractional = bool((np.abs(analytical_volumes - np.round(analytical_volumes)) > 1e-6).any())
        volume_ready = np.isfinite(model_frame[VOLUME_FEATURES].to_numpy(dtype=float)).all()
        if fractional:
            record["volume_data_status"] = "FRACTIONAL_VOLUME_WITHOUT_ESTABLISHED_SCALE"
            record["notes"] = "Volume was not forced into the proxy model."
        elif not volume_ready or (analytical_volumes < 0).any():
            record["volume_data_status"] = "RELATIVE_VOLUME_UNDEFINED"
            record["notes"] = "At least one training or evaluation day has no positive 20-session volume average. No substitute was inserted."
        else:
            record["volume_data_status"] = VOLUME_LABEL
            record["volume_model_included"] = "YES"
            record["welch_included"] = "YES"
            record["notes"] = "Volume is the provider field, not a confirmed share count."
        if "POST_DAY0_UNIT_SCALE" in quality.get("possible_unit_issue", ""):
            record["notes"] = (record["notes"] + " A fivefold price break exists on or after Day 0 and is outside this model.").strip()
        prepared[candidate_id] = frame
        manifest.append(record)

    manifest_frame = pd.DataFrame(manifest)
    price_ids = manifest_frame.loc[manifest_frame["price_model_included"] == "YES", "candidate_id"].tolist()
    volume_ids = manifest_frame.loc[manifest_frame["volume_model_included"] == "YES", "candidate_id"].tolist()
    # Example events are fixed from the inclusion lists, before scores exist.
    price_example = choose_example(price_ids)
    volume_example = choose_example(volume_ids) if volume_ids else ""

    assignments: list[dict[str, object]] = []
    feature_frames: list[pd.DataFrame] = []
    for candidate_id in price_ids:
        frame = prepared[candidate_id]
        feature_frames.append(frame)
        for item in frame.itertuples(index=False):
            assignments.append({
                "candidate_id": candidate_id,
                "company": item.company,
                "verified_day0": item.verified_day0,
                "trading_date": item.trading_date,
                "relative_session": item.relative_session,
                "period": item.period,
                "used_in_price_model": "YES" if item.period in {"TRAINING", "EVENT"} else "NO",
                "used_in_volume_model": "YES" if candidate_id in set(volume_ids) and item.period in {"TRAINING", "EVENT"} else "NO",
            })
    features = pd.concat(feature_frames, ignore_index=True)
    if (pd.to_datetime(features["trading_date"]) >= pd.to_datetime(features["verified_day0"])).any():
        raise SystemExit("A modelling date is not before Day 0.")

    score_rows: list[dict[str, object]] = []
    summary_rows: list[dict[str, object]] = []
    failures: list[dict[str, str]] = []
    for candidate_id in price_ids:
        frame = prepared[candidate_id].sort_values("relative_session")
        company = frame["company"].iloc[0]
        variants = [("PRICE_ONLY", PRICE_FEATURES)]
        if candidate_id in set(volume_ids):
            # Seventh feature is market-adjusted return. Skip clearly when blanks remain.
            if training_event_market_adjusted_complete(frame):
                variants.append(("PRICE_AND_VOLUME_PROXY", PRICE_VOLUME_MARKET_FEATURES))
            else:
                failures.append({
                    "candidate_id": candidate_id,
                    "model_variant": "PRICE_AND_VOLUME_PROXY",
                    "reason": "MISSING_BENCHMARK_INDEX_RETURN_ON_TRAINING_OR_EVENT_DAY",
                })
        for variant, columns in variants:
            try:
                _model, scores, flags = fit_forest(frame, columns)
            except ValueError as exc:
                failures.append({"candidate_id": candidate_id, "model_variant": variant, "reason": str(exc)})
                continue
            event = frame[frame["period"] == "EVENT"]
            training = frame[frame["period"] == "TRAINING"]
            if len(training) != 120 or len(event) != 10:
                failures.append({"candidate_id": candidate_id, "model_variant": variant, "reason": "window length"})
                continue
            for item, score, flag in zip(event.itertuples(index=False), scores, flags):
                score_rows.append({
                    "candidate_id": candidate_id,
                    "company": company,
                    "trading_date": item.trading_date,
                    "verified_day0": item.verified_day0,
                    "relative_session": item.relative_session,
                    "model_variant": variant,
                    "anomaly_score": float(score),
                    "anomaly_flag": "YES" if flag == 1 else "NO",
                    "score_orientation": "HIGHER_MEANS_MORE_ANOMALOUS",
                    "score_definition": "negative IsolationForest decision_function",
                    "n_estimators": N_ESTIMATORS,
                    "random_state": RANDOM_STATE,
                    "contamination": CONTAMINATION,
                    "features": "|".join(columns),
                })
            summary_rows.append({
                "candidate_id": candidate_id,
                "company": company,
                "model_variant": variant,
                "n_training_observations": 120,
                "n_evaluated_observations": 10,
                "training_start": training["trading_date"].iloc[0],
                "training_end": training["trading_date"].iloc[-1],
                "evaluation_start": event["trading_date"].iloc[0],
                "evaluation_end": event["trading_date"].iloc[-1],
                "n_flagged_sessions": int(flags.sum()),
                "max_anomaly_score": float(np.max(scores)),
                "mean_anomaly_score": float(np.mean(scores)),
                "any_flag": "YES" if flags.sum() else "NO",
                "n_estimators": N_ESTIMATORS,
                "random_state": RANDOM_STATE,
                "contamination": CONTAMINATION,
                "score_orientation": "HIGHER_MEANS_MORE_ANOMALOUS",
                "volume_status": VOLUME_LABEL if variant == "PRICE_AND_VOLUME_PROXY" else "NOT_USED",
                "benchmark_ticker": listing.get(candidate_id, {}).get("benchmark_ticker", ""),
                "features": "|".join(columns),
            })
# -------------------Welch test for volume change between reference and event periods-------------------------- 
    welch_rows: list[dict[str, object]] = []
    for candidate_id in manifest_frame.loc[manifest_frame["welch_included"] == "YES", "candidate_id"]:
        frame = prepared[candidate_id]
        reference = frame.loc[frame["period"] == "REFERENCE", "reported_volume"].to_numpy(dtype=float)
        event = frame.loc[frame["period"] == "EVENT", "reported_volume"].to_numpy(dtype=float)
        welch_rows.append(welch_row(candidate_id, frame["company"].iloc[0], reference, event))

    scores = pd.DataFrame(score_rows)
    summaries = pd.DataFrame(summary_rows)
    welch = pd.DataFrame(welch_rows)
    assignments_frame = pd.DataFrame(assignments)

    # Validation. These checks stop the script rather than quietly accepting a leak.
    forbidden = IDENTITY_CONFLICT | SPECIAL_EVENT_HOLD | CROSS_SOURCE_PRICE_HOLD | IDENTITY_UNRESOLVED
    if set(price_ids) & forbidden:
        raise SystemExit(f"A held case entered the price model: {set(price_ids) & forbidden}")
    if not set(price_ids).issubset(set(windows)):
        raise SystemExit("A modelled case is outside the queue window file.")
    for candidate_id in price_ids:
        frame = prepared[candidate_id]
        if (frame["relative_session"] >= 0).any():
            raise SystemExit(f"{candidate_id} includes Day 0 or later.")
        training = frame[frame["period"] == "TRAINING"]
        event = frame[frame["period"] == "EVENT"]
        if len(training) != 120 or len(event) != 10 or len(frame[frame["period"] == "REFERENCE"]) != 20:
            raise SystemExit(f"{candidate_id} does not have 120, 20 and 10 sessions.")
        if not np.isfinite(training[PRICE_FEATURES].to_numpy(dtype=float)).all():
            raise SystemExit(f"{candidate_id} has a non-finite price feature.")
    if not scores.empty:
        counted = scores.groupby(["candidate_id", "model_variant"]).size()
        if (counted != 10).any():
            raise SystemExit("An evaluated event does not have 10 scores.")
        if (summaries["n_training_observations"] != 120).any():
            raise SystemExit("A fitted model does not record 120 training rows.")

    manifest_frame.to_csv(RESULT_DIR / "exploratory_input_manifest.csv", index=False)
    assignments_frame.to_csv(RESULT_DIR / "event_window_assignments.csv", index=False)

    # ----------------this line saves those main final data to csv which is in 06_results/exploratory_model_01--------------------------
    features.to_csv(RESULT_DIR / "exploratory_daily_features.csv", index=False)
    scores.to_csv(RESULT_DIR / "isolation_forest_daily_scores.csv", index=False)
    summaries.to_csv(RESULT_DIR / "isolation_forest_event_summary.csv", index=False)
    welch.to_csv(RESULT_DIR / "welch_exploratory_results.csv", index=False)
    pd.DataFrame(failures).to_csv(RESULT_DIR / "model_fit_failures.csv", index=False)

    write_figures(features, scores, welch, summaries, price_example, volume_example)
    write_report(manifest_frame, summaries, welch, failures, price_example, volume_example)
    print("price_models", int((summaries["model_variant"] == "PRICE_ONLY").sum()) if not summaries.empty else 0)
    print("volume_models", int((summaries["model_variant"] == "PRICE_AND_VOLUME_PROXY").sum()) if not summaries.empty else 0)
    print("welch_calculated", int((welch["welch_status"] == "CALCULATED").sum()) if not welch.empty else 0)
    print("failures", len(failures))
    print("price_example", price_example, "volume_example", volume_example)
    print("hold_reasons")
    print(manifest_frame["hold_reason"].replace("", "INCLUDED").value_counts().to_string())


def write_figures(
    features: pd.DataFrame,
    scores: pd.DataFrame,
    welch: pd.DataFrame,
    summaries: pd.DataFrame,
    price_example: str,
    volume_example: str,
) -> None:
    plt.rcParams.update({"font.size": 10, "axes.titlesize": 12})
    example = features[features["candidate_id"] == price_example].sort_values("relative_session")
    plot_frame = example[example["period"] != "LAG_CLOSE"]
    dates = pd.to_datetime(plot_frame["trading_date"])
    figure, axis = plt.subplots(figsize=(11, 5.5))
    shade_periods(axis, list(dates), list(plot_frame["relative_session"]))
    axis.plot(dates, plot_frame["close"], color="#08306b", linewidth=1.4, label="Close")
    axis.set_title(f"{example['company'].iloc[0]} ({price_example}): close before Day 0")
    axis.set_xlabel("Trading date")
    axis.set_ylabel("Provider close (unit not confirmed on the source page)")
    axis.annotate(
        f"Day 0 {example['verified_day0'].iloc[0]} excluded",
        xy=(dates.iloc[-1], plot_frame["close"].iloc[-1]),  # pyright: ignore[reportArgumentType]
        xytext=(10, 12),
        textcoords="offset points",
        fontsize=8,
    )
    axis.legend(loc="upper left", frameon=False)
    figure.text(0.01, 0.01, "Source: saved LiveCharts or Stooq file selected by the earlier audit. No post-Day-0 price is plotted.", fontsize=8)
    figure.tight_layout(rect=(0, 0.03, 1, 1))
    figure.savefig(FIGURE_DIR / "figure_01_event_centred_price.png", dpi=150)  # pyright: ignore[reportArgumentType]
    plt.close(figure)

    figure, axis = plt.subplots(figsize=(10, 5.5))
    event_scores = scores[scores["candidate_id"] == price_example]
    for variant, colour in (("PRICE_ONLY", "#08306b"), ("PRICE_AND_VOLUME_PROXY", "#a50f15")):
        part = event_scores[event_scores["model_variant"] == variant]
        if part.empty:
            continue
        label = "Price only" if variant == "PRICE_ONLY" else "Price and unverified volume proxy"
        axis.plot(part["relative_session"], part["anomaly_score"], marker="o", color=colour, label=label)
    axis.axhline(0, color="#636363", linewidth=0.8)
    axis.set_title(f"{example['company'].iloc[0]} ({price_example}): pre-announcement anomaly scores")
    axis.set_xlabel("Trading session relative to Day 0")
    axis.set_ylabel("Anomaly score (higher means more anomalous)")
    axis.legend(frameon=False)
    figure.text(0.01, 0.01, "Score = negative scikit-learn decision function. The volume variant is not confirmed share volume.", fontsize=8)
    figure.tight_layout(rect=(0, 0.04, 1, 1))
    figure.savefig(FIGURE_DIR / "figure_02_isolation_forest_scores.png", dpi=150)  # pyright: ignore[reportArgumentType]
    plt.close(figure)

    volume_case = features[features["candidate_id"] == volume_example].sort_values("relative_session")
    volume_plot = volume_case[volume_case["period"].isin(["REFERENCE", "EVENT"])]
    figure, axis = plt.subplots(figsize=(10, 5.5))
    colours = ["#fd8d3c" if period == "REFERENCE" else "#cb181d" for period in volume_plot["period"]]
    axis.bar(pd.to_datetime(volume_plot["trading_date"]), volume_plot["reported_volume"], color=colours, width=1.2)
    axis.set_title(f"{volume_case['company'].iloc[0]} ({volume_example}): provider-reported volume")
    axis.set_xlabel("Trading date")
    axis.set_ylabel("Provider-reported volume (not verified as shares traded)")
    axis.legend(
        handles=[
            Rectangle((0, 0), 1, 1, color="#fd8d3c", label="Reference, Day -30 to -11"),
            Rectangle((0, 0), 1, 1, color="#cb181d", label="Pre-announcement, Day -10 to -1"),
        ],
        frameon=False,
    )
    figure.text(0.01, 0.01, "LiveCharts volume semantics are unverified. This chart is a proxy demonstration.", fontsize=8)
    figure.tight_layout(rect=(0, 0.04, 1, 1))
    figure.savefig(FIGURE_DIR / "figure_03_reported_volume.png", dpi=150)  # pyright: ignore[reportArgumentType]
    plt.close(figure)

    price_summary = summaries[summaries["model_variant"] == "PRICE_ONLY"]
    figure, axes = plt.subplots(1, 2, figsize=(11, 5))
    axes[0].hist(price_summary["n_flagged_sessions"], bins=np.arange(-0.5, 11.5, 1), color="#08306b", edgecolor="white")
    axes[0].set_title("Price-only flags in the final 10 sessions")
    axes[0].set_xlabel("Flagged sessions out of 10")
    axes[0].set_ylabel("Events")
    calculated = welch[welch["welch_status"] == "CALCULATED"]
    if not calculated.empty:
        axes[1].hist(calculated["one_sided_p_value"].astype(float), bins=20, color="#a50f15", edgecolor="white")
    axes[1].axvline(WELCH_THRESHOLD, color="#252525", linestyle="--", linewidth=1, label="0.05 threshold")
    axes[1].set_title("Exploratory Welch p-values")
    axes[1].set_xlabel("One-sided p-value (unverified volume proxy)")
    axes[1].set_ylabel("Events")
    axes[1].legend(frameon=False)
    figure.suptitle("Exploratory event-level summary, not detection accuracy")
    figure.text(0.01, 0.01, "No insider-trading labels are available. Flags are not true-positive counts.", fontsize=8)
    figure.tight_layout(rect=(0, 0.04, 1, 0.94))
    figure.savefig(FIGURE_DIR / "figure_04_exploratory_event_summary.png", dpi=150)  # pyright: ignore[reportArgumentType]
    plt.close(figure)


def write_report(
    manifest: pd.DataFrame,
    summaries: pd.DataFrame,
    welch: pd.DataFrame,
    failures: list[dict[str, str]],
    price_example: str,
    volume_example: str,
) -> None:
    holds = manifest.loc[manifest["price_model_included"] == "NO", "hold_reason"].value_counts()
    price_n = int((summaries["model_variant"] == "PRICE_ONLY").sum())
    volume_n = int((summaries["model_variant"] == "PRICE_AND_VOLUME_PROXY").sum())
    price = summaries[summaries["model_variant"] == "PRICE_ONLY"]
    calculated = welch[welch["welch_status"] == "CALCULATED"].copy()
    undefined = int((welch["welch_status"] != "CALCULATED").sum()) if not welch.empty else 0
    flagged = int((price["any_flag"] == "YES").sum()) if not price.empty else 0
    welch_flagged = int((calculated["above_threshold"] == "YES").sum()) if not calculated.empty else 0
    both = price.merge(
        calculated[["candidate_id", "above_threshold"]],
        on="candidate_id",
        how="inner",
    )
    both_yes = int(((both["any_flag"] == "YES") & (both["above_threshold"] == "YES")).sum()) if not both.empty else 0
    price_only_flag = int(((both["any_flag"] == "YES") & (both["above_threshold"] == "NO")).sum()) if not both.empty else 0
    welch_only_flag = int(((both["any_flag"] == "NO") & (both["above_threshold"] == "YES")).sum()) if not both.empty else 0
    neither = int(((both["any_flag"] == "NO") & (both["above_threshold"] == "NO")).sum()) if not both.empty else 0
    hold_lines = "\n".join(f"| {reason} | {count} |" for reason, count in holds.items())
    failure_text = "None." if not failures else "; ".join(f"{item['candidate_id']} {item['model_variant']}: {item['reason']}" for item in failures)
    text = f"""# Exploratory model 01

This is an internal experimental report. It is not the dissertation Results chapter, and it is not a final evaluation.

## A. Why this run was started

The London queue, the event-window audit and the evidence review are already on file. Cases with a complete 150-session pre-announcement window and a defensible price series can now be put through a working pipeline. The run was not used to choose the sample.

## B. Cases used

The inclusion rules were fixed before fitting:

- the case is in the 289-row London queue;
- verified Day 0 is the queue date;
- identity is `STRONG` in the quality register, or the evidence review supported the page despite a former name or a one-letter spelling (Countryside, Capricorn, DX, Balanced Commercial Property Trust, FD Technologies, Inspecs);
- the 150 sessions immediately before Day 0 are complete, and sessions Day -170 to Day -151 plus the Day -171 lag close are also present;
- open, high, low and close are positive and internally consistent, within a tolerance of 0.005, on those sessions;
- no close-to-close ratio of 5 or more, or 0.2 or less, occurs inside Day -171 to Day -1;
- CAND0158 is held out because its LiveCharts level disagreed with Yahoo by a factor of about 4.05;
- CAND0328, CAND0406 and CAND0289 are held out as identity conflicts;
- CAND0466 is held out because the Stooq file does not name the company and its volume is fractional;
- CAND0280 and CAND0304 are held out until the capital-reduction suitability decision is made.

| Quantity | Cases |
| --- | ---: |
| Queue | {len(manifest)} |
| Complete event windows in the previous audit | {int((manifest['event_window_status']=='WINDOW_COMPLETE').sum())} |
| Accepted for price-only Isolation Forest | {int((manifest['price_model_included']=='YES').sum())} |
| Accepted for the provisional volume model and Welch test | {int((manifest['volume_model_included']=='YES').sum())} |
| Held out of the price model | {int((manifest['price_model_included']=='NO').sum())} |

Hold reasons for cases not entered in the price model:

| Hold reason | Cases |
| --- | ---: |
{hold_lines}

These holds are not permanent exclusions from the dissertation.

## C. Features

Trading-session positions, not calendar-day offsets:

- Day -171 is the lag close used only to form the first return.
- Day -170 to Day -151 is the 20-session warm-up.
- Day -150 to Day -31 is the 120-session training window.
- Day -30 to Day -11 is the Welch reference window.
- Day -10 to Day -1 is the evaluation window.
- Day 0 and later are excluded.

Daily return is the change in close divided by the previous close. Absolute return is its absolute value. The high-low range is `(High - Low) / Close`. Rolling volatility is the sample standard deviation of the previous 20 daily returns, excluding the current return. Relative volume is the current provider volume divided by the mean of the previous 20 provider volumes, excluding the current day. If that mean is zero or undefined, the feature is left blank. The volume model also uses `log(1 + reported volume)`, because the raw provider numbers are strongly right-skewed. That transformation does not establish the unit.

Market-adjusted return is company daily return minus the matched index daily return on the same date. AIM events use FTSE AIM All-Share (`^FTAI`). Main Market and Specialist Fund Segment events use FTSE All-Share (`^FTAS`). Missing index closes are left blank and are not filled.

## D. Isolation Forest

Each event has its own model, fitted on that event's 120 training sessions and applied to that event's final 10 sessions. Settings, chosen in advance: 200 trees, contamination 0.05, random state 42. The reported anomaly score is the negative of scikit-learn's decision function, so a higher score means more anomalous. A session is flagged when the fitted model classifies it as an outlier under the 0.05 contamination offset.

| Result | Count |
| --- | ---: |
| Price-only models fitted | {price_n} |
| Price-and-volume-proxy models fitted | {volume_n} |
| Price-only events with at least one flagged session | {flagged} |
| Failed fits | {len(failures)} |

Failed fits: {failure_text}

The median price-only maximum score in the final 10 sessions is {float(price['max_anomaly_score'].median()) if not price.empty else 'not available'}. The median number of flagged sessions is {float(price['n_flagged_sessions'].median()) if not price.empty else 'not available'}.

The illustrative event for the price and score figures is {price_example}, chosen as the middle candidate ID in the sorted price-model list. It was not chosen because its scores were large.

## E. Welch test

The test compares mean provider volume on Day -10 to Day -1 with mean provider volume on Day -30 to Day -11. It is a one-sided Welch two-sample t-test. The alternative is that the pre-announcement mean is greater. The 0.05 threshold is a starting point, not a multiplicity-adjusted finding. Every row is labelled `{VOLUME_LABEL}`.

| Result | Count |
| --- | ---: |
| Tests with a finite statistic | {len(calculated)} |
| Tests left undefined | {undefined} |
| Finite tests with one-sided p below 0.05 | {welch_flagged} |

A zero-variance or non-finite result is left blank. It is not replaced with zero.

## F. Preliminary comparison

Among events with both a price-only Isolation Forest flag summary and a finite Welch result:

| Pattern | Events |
| --- | ---: |
| At least one price flag and Welch p below 0.05 | {both_yes} |
| Price flag only | {price_only_flag} |
| Welch threshold only | {welch_only_flag} |
| Neither | {neither} |

This is a count of agreement between two exploratory flags. It is not accuracy, sensitivity or specificity. There are no confirmed insider-trading labels.

## G. Limitations

- LiveCharts volume semantics remain unverified. Volume results are a proxy demonstration.
- Market-adjusted return uses Yahoo Finance index closes. Some AIM events still lack a complete training or evaluation index series and are reported as failed fits rather than dropped quietly.
- Price unit and corporate-action adjustment are not established for the archive. Cases with a scale break inside the modelling window were held out. That does not prove the retained closes are the exchange's official prices.
- The sample is provisional. Held cases are not permanently excluded.
- An anomaly flag is unusual behaviour relative to the same company's earlier 120 sessions. It does not identify the cause, and it is not evidence of insider dealing or information leakage.
- These results do not answer the research question conclusively.

## H. Next requirements

Before a final evaluation, the remaining work is narrow:

1. Decide the volume definition, or keep volume results permanently labelled as a proxy.
2. Decide the two capital-reduction cases and the quarantined identity conflicts.
3. Confirm how AIM index gaps should be treated in the dissertation text.
4. Update the dissertation Results chapter after the experiments are frozen.

Another general population audit is not the next step.

Illustrative volume chart: {volume_example}, the middle candidate ID among volume-proxy cases.
"""
    (RESULT_DIR / "EXPLORATORY_MODEL_01_REPORT.md").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
