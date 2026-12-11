#!/usr/bin/env python3
"""Provisional earlier-period comparison for the 157-event feasibility subset.

Selects the earliest structurally valid anchor at least 30 London sessions
before verified Day 0, then fits the existing Isolation Forest and Welch
specifications. This is an exploratory self-control. It is not a final
matching rule, and it does not edit the takeover results or the price files.
"""

from __future__ import annotations

import csv
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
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
MANIFEST = ROOT / "06_Results" / "Exploratory_Model_01" / "exploratory_input_manifest.csv"
FEATURES = ROOT / "06_Results" / "Exploratory_Model_01" / "exploratory_daily_features.csv"
SUMMARY = ROOT / "06_Results" / "Exploratory_Model_01" / "isolation_forest_event_summary.csv"
WELCH = ROOT / "06_Results" / "Exploratory_Model_01" / "welch_exploratory_results.csv"
QUALITY = ROOT / "04_Clean_Data" / "Market_Data" / "Quality_Audit" / "market_data_quality_register.csv"
REGISTER = ROOT / "04_Clean_Data" / "Takeover_Event_Verification" / "detailed_event_verification_register.csv"
FEASIBILITY = ROOT / "06_Results" / "Matched_Controls_Design" / "matched_control_feasibility.csv"
OUT = ROOT / "06_Results" / "Matched_Controls_Experiment_01"
FIGURES = ROOT / "07_Figures" / "Matched_Controls_Experiment_01"

PRIOR_SESSIONS = 171
MIN_SEPARATION = 30
OHLC_TOLERANCE = 0.005
SCALE_RATIO = 5.0
N_ESTIMATORS = 200
RANDOM_STATE = 42
CONTAMINATION = 0.05
WELCH_THRESHOLD = 0.05
VOLUME_LABEL = "EXPLORATORY_UNVERIFIED_VOLUME_PROXY"
CONTROL_LABEL = "PROVISIONAL_HISTORICAL_SELF_CONTROL"
LAG_POSITION = -171
WARMUP = range(-170, -150)
TRAINING = range(-150, -30)
REFERENCE = range(-30, -10)
EVENT = range(-10, 0)
VOL_LOOKBACK = 20
PRICE_FEATURES = ["daily_return", "absolute_daily_return", "high_low_range", "rolling_volatility"]
VOLUME_FEATURES = ["relative_volume", "log1p_reported_volume"]
PRICE_VOLUME_MARKET_FEATURES = list(MAIN_FEATURES)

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

# One CSV row as read by csv.DictReader.
Row = dict[str, str]
# One output row whose values mix text, numbers and dates.
Record = dict[str, Any]


def read_dicts(path: Path) -> list[Row]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def parse_iso(value: str) -> date | None:
    try:
        return datetime.strptime((value or "").strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def to_float(value: str) -> float | None:
    text = (value or "").strip().replace(",", "")
    if text.lower() in {"", "-", "n/a", "na", "null", "none"}:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    if not np.isfinite(number):
        return None
    return number


def is_london_session(day: date) -> bool:
    return day.weekday() < 5 and day.isoformat() not in UK_HOLIDAYS


def london_calendar(start: date, end: date) -> list[date]:
    days: list[date] = []
    cursor = start
    while cursor <= end:
        if is_london_session(cursor):
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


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


def scale_break(usable: dict[date, Row], window_days: list[date]) -> bool:
    closes = [to_float(usable[item]["Close"]) for item in window_days]
    for left, right in zip(closes, closes[1:]):
        if left in (None, 0) or right in (None, 0):
            return True
        ratio = right / left
        if ratio >= SCALE_RATIO or ratio <= 1 / SCALE_RATIO:
            return True
    return False


def build_frame(candidate_id: str, company: str, day0: date, anchor: date, rows: list[tuple[int, date, Row]]) -> pd.DataFrame:
    closes = cast(list[float], [to_float(item[2]["Close"]) for item in rows])
    volumes = cast(list[float], [to_float(item[2].get("Volume", "")) for item in rows])
    returns = [np.nan]
    for index in range(1, len(rows)):
        returns.append((closes[index] - closes[index - 1]) / closes[index - 1])
    built: list[Record] = []
    for index, (position, item_day, price_row) in enumerate(rows):
        close = closes[index]
        high = cast(float, to_float(price_row["High"]))
        low = cast(float, to_float(price_row["Low"]))
        volume = volumes[index]
        daily_return = returns[index]
        prior_returns = [value for value in returns[max(0, index - VOL_LOOKBACK):index] if np.isfinite(value)]
        volatility = float(np.std(prior_returns, ddof=1)) if len(prior_returns) == VOL_LOOKBACK else np.nan
        prior_volumes = [value for value in volumes[max(0, index - VOL_LOOKBACK):index] if np.isfinite(value)]
        if len(prior_volumes) == VOL_LOOKBACK and float(np.mean(prior_volumes)) > 0 and np.isfinite(volume):
            relative_volume = float(volume / np.mean(prior_volumes))
        else:
            relative_volume = np.nan
        log_volume = float(np.log1p(volume)) if np.isfinite(volume) and volume >= 0 else np.nan
        built.append({
            "candidate_id": candidate_id,
            "company": company,
            "trading_date": item_day.isoformat(),
            "verified_day0": day0.isoformat(),
            "control_anchor": anchor.isoformat(),
            "relative_session": position,
            "period": period_for(position),
            "close": close,
            "daily_return": daily_return,
            "absolute_daily_return": abs(daily_return) if np.isfinite(daily_return) else np.nan,
            "high_low_range": (high - low) / close,
            "rolling_volatility": volatility,
            "reported_volume": volume,
            "log1p_reported_volume": log_volume,
            "relative_volume": relative_volume,
            "market_adjusted_return": np.nan,
            "volume_semantic_status": VOLUME_LABEL,
            "control_label": CONTROL_LABEL,
        })
    return pd.DataFrame(built)


def volume_problem(frame: pd.DataFrame) -> str:
    model_frame = frame[frame["period"].isin(["TRAINING", "EVENT"])]
    analytical: np.ndarray[Any, np.dtype[np.float64]] = frame.loc[frame["period"].isin(["TRAINING", "REFERENCE", "EVENT"]), "reported_volume"].to_numpy(dtype=float)
    if not np.isfinite(analytical).all() or (analytical < 0).any():
        return "RELATIVE_VOLUME_UNDEFINED"
    if bool((np.abs(analytical - np.round(analytical)) > 1e-6).any()):
        return "FRACTIONAL_VOLUME_WITHOUT_ESTABLISHED_SCALE"
    if not np.isfinite(model_frame[VOLUME_FEATURES].to_numpy(dtype=float)).all():
        return "RELATIVE_VOLUME_UNDEFINED"
    reference = frame.loc[frame["period"] == "REFERENCE", "reported_volume"].to_numpy(dtype=float)
    event = frame.loc[frame["period"] == "EVENT", "reported_volume"].to_numpy(dtype=float)
    if reference.shape != (20,) or event.shape != (10,) or not np.isfinite(reference).all() or not np.isfinite(event).all():
        return "WELCH_INPUT_NOT_FINITE"
    return ""


def welch_values(reference: np.ndarray, event: np.ndarray) -> dict[str, str]:
    row = {
        "welch_status": "",
        "welch_t_statistic": "",
        "welch_degrees_of_freedom": "",
        "welch_one_sided_p_value": "",
        "welch_above_threshold": "",
        "welch_mean_reference_volume": "",
        "welch_mean_event_volume": "",
    }
    if reference.shape != (20,) or event.shape != (10,) or not np.isfinite(reference).all() or not np.isfinite(event).all():
        row["welch_status"] = "NOT_CALCULATED_INVALID_INPUT"
        return row
    if float(np.var(reference, ddof=1)) == 0 and float(np.var(event, ddof=1)) == 0:
        row["welch_status"] = "UNDEFINED_ZERO_VARIANCE"
        return row
    result = cast(Any, stats.ttest_ind(event, reference, equal_var=False, alternative="greater"))  # pyright: ignore[reportUnknownMemberType]
    statistic = float(result.statistic)
    p_value = float(result.pvalue)
    if not np.isfinite(statistic) or not np.isfinite(p_value):
        row["welch_status"] = "UNDEFINED_TEST_STATISTIC"
        return row
    row["welch_status"] = "CALCULATED"
    row["welch_t_statistic"] = f"{statistic:.10g}"
    row["welch_degrees_of_freedom"] = f"{float(result.df):.10g}"
    row["welch_one_sided_p_value"] = f"{p_value:.10g}"
    row["welch_above_threshold"] = "YES" if p_value < WELCH_THRESHOLD else "NO"
    row["welch_mean_reference_volume"] = f"{float(np.mean(reference)):.10g}"
    row["welch_mean_event_volume"] = f"{float(np.mean(event)):.10g}"
    return row


def fit_forest(frame: pd.DataFrame, features: list[str]) -> tuple[np.ndarray, np.ndarray]:
    model = IsolationForest(
        n_estimators=N_ESTIMATORS,
        contamination=CONTAMINATION,
        random_state=RANDOM_STATE,
        n_jobs=1,
    )
    training = frame.loc[frame["period"] == "TRAINING", features].to_numpy(dtype=float)
    evaluation = frame.loc[frame["period"] == "EVENT", features].to_numpy(dtype=float)
    if training.shape != (120, len(features)) or evaluation.shape != (10, len(features)):
        raise ValueError(f"unexpected shape training={training.shape} evaluation={evaluation.shape}")
    if not np.isfinite(training).all() or not np.isfinite(evaluation).all():
        raise ValueError("non-finite model input")
    model.fit(training)
    scores = -model.decision_function(evaluation)
    flags = (model.predict(evaluation) == -1).astype(int)
    return scores, flags


def older_price_files(candidate_ids: set[str]) -> dict[str, list[Record]]:
    found: dict[str, list[Record]] = {item: [] for item in candidate_ids}
    roots = [ROOT / "03_Raw_Data" / "Market_Data", ROOT / "04_Clean_Data" / "Market_Data"]
    for root in roots:
        if not root.exists():
            continue
        for path in root.rglob("*.csv"):
            matches = [item for item in candidate_ids if item in path.name]
            if len(matches) != 1:
                continue
            candidate_id = matches[0]
            try:
                frame = pd.read_csv(path, usecols=lambda name: name in {"Date", "Close"})
            except (OSError, ValueError, pd.errors.ParserError):
                continue
            if "Date" not in frame.columns or "Close" not in frame.columns:
                continue
            parsed = [parse_iso(str(value)[:10]) for value in frame["Date"]]
            parsed = [item for item in parsed if item is not None]
            if not parsed:
                continue
            found[candidate_id].append({
                "path": str(path.relative_to(ROOT)),
                "earliest": min(parsed).isoformat(),
                "latest": max(parsed).isoformat(),
                "rows": int(len(frame)),
            })
    return found


def pair_counts(event_flag: pd.Series, control_flag: pd.Series) -> dict[str, int]:
    both = int(((event_flag == "YES") & (control_flag == "YES")).sum())
    event_only = int(((event_flag == "YES") & (control_flag == "NO")).sum())
    control_only = int(((event_flag == "NO") & (control_flag == "YES")).sum())
    neither = int(((event_flag == "NO") & (control_flag == "NO")).sum())
    return {
        "both": both,
        "takeover_only": event_only,
        "earlier_only": control_only,
        "neither": neither,
        "takeover_flagged": both + event_only,
        "earlier_flagged": both + control_only,
        "pairs": both + event_only + control_only + neither,
    }


def write_figure(comparison: pd.DataFrame) -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    order = [
        ("price_volume", "Price-and-volume\nIsolation Forest"),
        ("price_only", "Price-only\nIsolation Forest"),
        ("welch", "Welch volume test"),
    ]
    takeover_rates: list[float] = []
    earlier_rates: list[float] = []
    annotations: list[tuple[int, int, int]] = []
    for key, _label in order:
        counts = pair_counts(comparison[f"event_{key}_flag"], comparison[f"control_{key}_flag"])
        total = counts["pairs"]
        takeover_rates.append(100 * counts["takeover_flagged"] / total)
        earlier_rates.append(100 * counts["earlier_flagged"] / total)
        annotations.append((counts["takeover_flagged"], counts["earlier_flagged"], total))
    positions = np.arange(len(order))
    figure, axis = plt.subplots(figsize=(9.5, 5.8))  # pyright: ignore[reportUnknownMemberType]
    width = 0.36
    takeover_bars = axis.bar(positions - width / 2, takeover_rates, width, color="#08306b", label="Takeover window")  # pyright: ignore[reportUnknownMemberType]
    earlier_bars = axis.bar(positions + width / 2, earlier_rates, width, color="#a50f15", label="Earlier comparison window")  # pyright: ignore[reportUnknownMemberType]
    axis.set_xticks(positions)
    axis.set_xticklabels([label for _key, label in order])
    axis.set_ylabel("Share of matched companies flagged (%)")  # pyright: ignore[reportUnknownMemberType]
    axis.set_ylim(0, 100)
    axis.set_title("Provisional flag rates for the same companies")  # pyright: ignore[reportUnknownMemberType]
    axis.legend(frameon=False)  # pyright: ignore[reportUnknownMemberType]
    for bars, series in ((takeover_bars, 0), (earlier_bars, 1)):
        for bar, item in zip(bars, annotations):  # pyright: ignore[reportUnknownVariableType]
            count = item[series]
            axis.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.5, str(count), ha="center", va="bottom", fontsize=8)  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
    figure.text(  # pyright: ignore[reportUnknownMemberType]
        0.01,
        0.01,
        "Caption: rates use only companies with both a saved takeover result and a provisional earlier window.\n"
        "The windows share history. Flags are not accuracy and are not evidence of insider dealing.\n"
        "Welch uses the unverified provider-volume field.",
        fontsize=8,
    )
    figure.tight_layout(rect=(0, 0.12, 1, 1))
    figure.savefig(FIGURES / "figure_01_matched_flag_rates.png", dpi=150)  # pyright: ignore[reportUnknownMemberType, reportArgumentType]
    plt.close(figure)  # pyright: ignore[reportUnknownMemberType]


def write_report(selected: pd.DataFrame, overlap: pd.DataFrame, comparison: pd.DataFrame, older_notes: list[str]) -> None:
    fitted = selected[selected["selection_status"] == "FITTED"]
    skipped = selected[selected["selection_status"] != "FITTED"]
    pv = pair_counts(comparison["event_price_volume_flag"], comparison["control_price_volume_flag"])
    po = pair_counts(comparison["event_price_only_flag"], comparison["control_price_only_flag"])
    welch = pair_counts(comparison["event_welch_flag"], comparison["control_welch_flag"])
    separations = fitted["separation_sessions"].astype(int)
    shared = overlap["shared_sessions_between_experiments"].astype(int)
    eval_overlap = overlap["control_evaluation_sessions_inside_event_training"].astype(int)

    def direction(counts: dict[str, int]) -> str:
        if counts["takeover_flagged"] > counts["earlier_flagged"]:
            return "more often than the earlier window"
        if counts["takeover_flagged"] < counts["earlier_flagged"]:
            return "less often than the earlier window"
        return "as often as the earlier window"

    lines = [
        "# Provisional matched-control experiment",
        "",
        "This is an exploratory historical self-control. The comparison dates were chosen by a provisional rule: the earliest structurally valid window at least 30 London sessions before the verified takeover Day 0. That rule has not been approved as the dissertation's matching method. The periods are labelled `PROVISIONAL_HISTORICAL_SELF_CONTROL`. They have not been checked for other company news.",
        "",
        "No anomaly score was used to choose a date. A case that failed the window or the existing feature rules was skipped and is listed below. No case was removed after its score was seen.",
        "",
        "## Sample",
        "",
        f"The starting set is the {int((selected['in_separation_30_scenario'] == 'YES').sum())} events marked as feasible at a 30-session separation in `matched_control_feasibility.csv`.",
        "",
        f"Usable earlier controls, with both Isolation Forest variants and a calculated Welch test: {len(fitted)}.",
        "",
        "Skipped cases:",
        "",
    ]
    if skipped.empty:
        lines.append("None.")
    else:
        counts = skipped["skip_reason"].value_counts()
        lines.extend(f"- {reason}: {count}" for reason, count in counts.items())
    lines.extend([
        "",
        f"Selected comparison anchors sit {int(separations.min())} to {int(separations.max())} London sessions before verified Day 0. The median separation is {int(separations.median())}.",
        "",
        "## Additional local history",
        "",
    ])
    lines.extend(older_notes)
    lines.extend([
        "",
        "No second file was joined to the series used for the original 177-event models.",
        "",
        "## Overlap",
        "",
        "Full separation of the two 171-session blocks is not possible. A control block that ended before the takeover block would need the comparison anchor at least 171 sessions before Day 0. The furthest anchor in this run is "
        f"{int(separations.max())} sessions before Day 0.",
        "",
        f"Every fitted control reuses {int(shared.min())} to {int(shared.max())} of the same historical sessions as that company's takeover experiment. The median is {int(shared.median())}. The total of these reused company-sessions is {int(shared.sum())}.",
        "",
        f"The ten earlier evaluation sessions fall inside the takeover model's 120-session training history for {int((eval_overlap > 0).sum())} of {len(overlap)} fitted controls. The number of those evaluation sessions inside the takeover training block runs from {int(eval_overlap.min())} to {int(eval_overlap.max())}.",
        "",
        "This shared history makes the two experiments dependent. It is not future-data leakage inside a control model. Each control model is trained on its own Day -150 to Day -31 and scored on its own Day -10 to Day -1. Every fitted control has its last training date before its first evaluation date, and every control feature date is before its own comparison anchor.",
        "",
        "The experiments are not statistically independent.",
        "",
        "## Results",
        "",
        f"The paired counts use the {len(comparison)} companies with both a saved takeover result and a fitted earlier window. They do not use the other modelled takeover events.",
        "",
        "### Price-and-volume Isolation Forest",
        "",
        f"Takeover window flagged: {pv['takeover_flagged']}. Earlier window flagged: {pv['earlier_flagged']}.",
        "",
        "| Pattern | Companies |",
        "| --- | ---: |",
        f"| Both windows flagged | {pv['both']} |",
        f"| Takeover window only | {pv['takeover_only']} |",
        f"| Earlier window only | {pv['earlier_only']} |",
        f"| Neither window flagged | {pv['neither']} |",
        "",
        f"The price-and-volume model flagged the takeover window {direction(pv)}.",
        "",
        "### Welch test",
        "",
        "The test uses the unverified provider-volume field. A flag means the one-sided p-value is below 0.05. It does not mean the number of shares traded has been confirmed.",
        "",
        f"Takeover window flagged: {welch['takeover_flagged']}. Earlier window flagged: {welch['earlier_flagged']}.",
        "",
        "| Pattern | Companies |",
        "| --- | ---: |",
        f"| Both windows flagged | {welch['both']} |",
        f"| Takeover window only | {welch['takeover_only']} |",
        f"| Earlier window only | {welch['earlier_only']} |",
        f"| Neither window flagged | {welch['neither']} |",
        "",
        f"The Welch test flagged the takeover window {direction(welch)}.",
        "",
        "### Price-only Isolation Forest",
        "",
        f"Takeover window flagged: {po['takeover_flagged']}. Earlier window flagged: {po['earlier_flagged']}.",
        "",
        "| Pattern | Companies |",
        "| --- | ---: |",
        f"| Both windows flagged | {po['both']} |",
        f"| Takeover window only | {po['takeover_only']} |",
        f"| Earlier window only | {po['earlier_only']} |",
        f"| Neither window flagged | {po['neither']} |",
        "",
        f"The price-only model flagged the takeover window {direction(po)}.",
        "",
        "Maximum anomaly scores are stored for each window. A score from the takeover model and a score from the earlier model come from two separately trained forests. A higher maximum in one window is not a comparison on a common scale.",
        "",
        "## What these counts do not show",
        "",
        "They are not detection accuracy and they are not a false-positive rate. There is no verified label for unusual trading, and the earlier window is not a confirmed news-free period. Known same-ISIN takeover dates were checked before scoring. No selected window contained another recorded Day 0. Good Energy, CAND0356, has an earlier episode on the same ISIN, dated 12 July 2021, but that date is outside the 2024 comparison window. Brown (N.) Group and Serinus Energy have a blank source ISIN, so another episode could not be linked. Other company news was not searched. The volume field remains a provider proxy. The overlap means a flag in the earlier window sits inside the history that trained the takeover model.",
        "",
        "The 30-session rule and the choice of the earliest valid anchor remain provisional. They need confirmation before this comparison is treated as the dissertation's matched-control evaluation.",
        "",
        "No original takeover result, queue, Day 0, price file, dashboard, or chapter draft was edited.",
        "",
    ])
    (OUT / "MATCHED_CONTROL_EXPLORATORY_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)
    manifest = pd.read_csv(MANIFEST, dtype=str).fillna("")
    modelled = manifest[manifest["price_model_included"] == "YES"]
    if len(modelled) != 177 or modelled["candidate_id"].nunique() != 177:
        raise SystemExit("The saved takeover manifest does not contain 177 unique modelled events.")
    feasibility = pd.read_csv(FEASIBILITY, dtype=str).fillna("")
    eligible_ids = set(feasibility.loc[feasibility["feasible_separation_30"] == "YES", "candidate_id"])
    if len(eligible_ids) != 157:
        raise SystemExit(f"Expected 157 separation-30 cases, found {len(eligible_ids)}.")
    quality = {row["candidate_id"]: row for row in read_dicts(QUALITY)}
    register = read_dicts(REGISTER)
    by_isin: dict[str, list[tuple[str, date]]] = {}
    isin_of: dict[str, str] = {}
    for row in register:
        isin = (row.get("isin") or "").strip().upper()
        isin_of[row["candidate_id"]] = isin
        other_day = parse_iso(row.get("verified_day0", ""))
        if isin and other_day is not None:
            by_isin.setdefault(isin, []).append((row["candidate_id"], other_day))

    calendar = london_calendar(date(2015, 1, 1), date(2026, 12, 31))
    index_of = {item: position for position, item in enumerate(calendar)}
    event_features = pd.read_csv(FEATURES, dtype=str)
    event_summary = pd.read_csv(SUMMARY, dtype=str)
    event_welch = pd.read_csv(WELCH, dtype=str)
    listing = load_listing_segments()
    benchmark_returns = load_benchmark_returns()
    older = older_price_files(eligible_ids)

    selection_rows: list[Record] = []
    overlap_rows: list[Record] = []
    score_rows: list[Record] = []
    result_rows: list[Record] = []
    older_case_count = 0
    older_examples: list[str] = []

    for event in modelled.to_dict("records"):
        candidate_id: str = event["candidate_id"]
        if candidate_id not in eligible_ids:
            continue
        company: str = event["company"]
        day0 = parse_iso(event["verified_day0"])
        source = quality.get(candidate_id, {}).get("processed_source_path", "")
        path = ROOT / source if source else None
        base: dict[str, str] = {
            "candidate_id": candidate_id,
            "company": company,
            "verified_day0": event["verified_day0"],
            "in_separation_30_scenario": "YES",
            "control_label": CONTROL_LABEL,
            "price_source": source,
            "selection_rule": "EARLIEST_VALID_ANCHOR_AT_LEAST_30_SESSIONS_BEFORE_DAY0",
            "rule_status": "PROVISIONAL_PENDING_METHODOLOGICAL_CONFIRMATION",
        }
        if day0 is None or path is None or not path.exists() or day0 not in index_of:
            selection_rows.append({**base, "selection_status": "SKIPPED", "skip_reason": "PRICE_FILE_OR_DAY0_UNUSABLE"})
            continue
        prices = load_prices(path)
        usable = {item: row for item, row in prices.items() if item < day0 and ohlc_ok(row)}
        usable_dates = sorted(usable)
        prefix = [0]
        for item in calendar:
            prefix.append(prefix[-1] + (1 if item in usable else 0))
        day0_index = index_of[day0]
        valid: list[int] = []
        for anchor_index in range(PRIOR_SESSIONS, day0_index):
            start = anchor_index - PRIOR_SESSIONS
            if prefix[anchor_index] - prefix[start] != PRIOR_SESSIONS:
                continue
            window_days = calendar[start:anchor_index]
            if scale_break(usable, window_days):
                continue
            valid.append(anchor_index)
        own_isin = isin_of.get(candidate_id, "")
        other_days = [item_day for other_id, item_day in by_isin.get(own_isin, []) if other_id != candidate_id] if own_isin else []

        def contaminated(anchor_index: int) -> bool:
            start = calendar[anchor_index - PRIOR_SESSIONS]
            anchor = calendar[anchor_index]
            return any(start <= other_day <= anchor for other_day in other_days)

        separated = [item for item in valid if day0_index - item >= MIN_SEPARATION]
        clean = [item for item in separated if not contaminated(item)]
        contaminated_count = len(separated) - len(clean)
        if not clean:
            reason = "KNOWN_TAKEOVER_IN_EVERY_SEPARATED_WINDOW" if separated else "NO_WINDOW_AT_LEAST_30_SESSIONS"
            selection_rows.append({
                **base,
                "selection_status": "SKIPPED",
                "skip_reason": reason,
                "separated_windows": len(separated),
                "contaminated_windows_excluded": contaminated_count,
                "earliest_usable_date": usable_dates[0].isoformat() if usable_dates else "",
            })
            continue
        chosen_index = min(clean)
        anchor = calendar[chosen_index]
        separation = day0_index - chosen_index
        window_days = calendar[chosen_index - PRIOR_SESSIONS:chosen_index]
        selected_rows = [(LAG_POSITION + offset, item_day, usable[item_day]) for offset, item_day in enumerate(window_days)]
        frame = build_frame(candidate_id, company, day0, anchor, selected_rows)
        if candidate_id not in listing:
            selection_rows.append({
                **base,
                "selection_status": "SKIPPED",
                "skip_reason": "LISTING_SEGMENT_MISSING",
                "control_anchor": anchor.isoformat(),
                "separation_sessions": separation,
            })
            continue
        frame = apply_market_adjusted_column(
            frame,
            listing[candidate_id]["benchmark_ticker"],
            benchmark_returns,
        )
        price_ready = np.isfinite(frame.loc[frame["period"].isin(["TRAINING", "EVENT"]), PRICE_FEATURES].to_numpy(dtype=float)).all()
        problem = "" if price_ready else "PRICE_FEATURES_NOT_FINITE"
        if not problem:
            problem = volume_problem(frame)
        if (pd.to_datetime(frame["trading_date"]) >= pd.Timestamp(anchor)).any():
            problem = "CONTROL_DATE_NOT_BEFORE_ANCHOR"
        training_end = pd.to_datetime(frame.loc[frame["period"] == "TRAINING", "trading_date"]).max()
        evaluation_start = pd.to_datetime(frame.loc[frame["period"] == "EVENT", "trading_date"]).min()
        if training_end >= evaluation_start:
            problem = "CONTROL_TRAINING_NOT_BEFORE_EVALUATION"
        if problem:
            selection_rows.append({
                **base,
                "selection_status": "SKIPPED",
                "skip_reason": problem,
                "control_anchor": anchor.isoformat(),
                "separation_sessions": separation,
                "separated_windows": len(separated),
                "contaminated_windows_excluded": contaminated_count,
                "earliest_usable_date": usable_dates[0].isoformat(),
            })
            continue

        event_dates = event_features[event_features["candidate_id"] == candidate_id]
        event_set = set(event_dates["trading_date"])
        control_set = set(frame["trading_date"])
        shared_dates = event_set & control_set
        event_training = set(event_dates.loc[event_dates["period"] == "TRAINING", "trading_date"])
        event_reference = set(event_dates.loc[event_dates["period"] == "REFERENCE", "trading_date"])
        event_evaluation = set(event_dates.loc[event_dates["period"] == "EVENT", "trading_date"])
        control_evaluation = set(frame.loc[frame["period"] == "EVENT", "trading_date"])
        used_resolved = path.resolve()
        extra = [item for item in older.get(candidate_id, []) if (ROOT / item["path"]).resolve() != used_resolved]
        earlier_extra = [item for item in extra if item["earliest"] < usable_dates[0].isoformat()]
        if earlier_extra:
            older_case_count += 1
            if len(older_examples) < 8:
                older_examples.append(
                    f"{candidate_id}: {earlier_extra[0]['path']} begins {earlier_extra[0]['earliest']} "
                    f"({earlier_extra[0]['rows']} rows). The modelled file begins {usable_dates[0].isoformat()}."
                )
        overlap_rows.append({
            "candidate_id": candidate_id,
            "company": company,
            "verified_day0": day0.isoformat(),
            "control_anchor": anchor.isoformat(),
            "separation_sessions": separation,
            "earliest_usable_date_in_modelled_file": usable_dates[0].isoformat(),
            "furthest_structurally_valid_anchor": calendar[min(valid)].isoformat(),
            "selected_anchor_is_earliest_clean_separated_anchor": "YES",
            "further_separated_window_excluded_as_contaminated": "YES" if chosen_index != min(separated) else "NO",
            "shared_sessions_between_experiments": len(shared_dates),
            "shared_with_event_training": len(control_set & event_training),
            "shared_with_event_reference": len(control_set & event_reference),
            "shared_with_event_evaluation": len(control_set & event_evaluation),
            "control_evaluation_sessions_inside_event_training": len(control_evaluation & event_training),
            "control_evaluation_overlaps_event_training": "YES" if control_evaluation & event_training else "NO",
            "fully_non_overlapping_blocks": "YES" if not shared_dates else "NO",
            "control_training_end": training_end.date().isoformat(),
            "control_evaluation_start": evaluation_start.date().isoformat(),
            "control_trained_only_on_earlier_observations": "YES",
            "future_data_inside_control_model": "NO",
            "experiments_statistically_independent": "NO",
            "other_company_news_checked": "NO",
            "same_isin_link_status": "NO_ISIN_SO_OTHER_EPISODES_CANNOT_BE_LINKED" if not own_isin else (
                "OTHER_SAME_ISIN_EPISODE_ON_FILE" if other_days else "NO_OTHER_EPISODE_WITH_THIS_ISIN"
            ),
            "contaminated_windows_excluded_before_scoring": contaminated_count,
            "additional_older_local_files_not_used": len(earlier_extra),
            "control_label": CONTROL_LABEL,
        })

        variant_results: dict[str, Record] = {}
        variants = [("PRICE_ONLY", PRICE_FEATURES)]
        if training_event_market_adjusted_complete(frame):
            variants.append(("PRICE_AND_VOLUME_PROXY", PRICE_VOLUME_MARKET_FEATURES))
        for variant, columns in variants:
            scores, flags = fit_forest(frame, columns)
            evaluation = frame[frame["period"] == "EVENT"]
            for item, score, flag in zip(evaluation.itertuples(index=False), scores, flags):
                score_rows.append({
                    "candidate_id": candidate_id,
                    "company": company,
                    "trading_date": item.trading_date,
                    "verified_day0": day0.isoformat(),
                    "control_anchor": anchor.isoformat(),
                    "relative_session": int(cast(int, item.relative_session)),
                    "model_variant": variant,
                    "anomaly_score": float(score),
                    "anomaly_flag": "YES" if flag == 1 else "NO",
                    "score_orientation": "HIGHER_MEANS_MORE_ANOMALOUS",
                    "score_definition": "negative IsolationForest decision_function",
                    "n_estimators": N_ESTIMATORS,
                    "random_state": RANDOM_STATE,
                    "contamination": CONTAMINATION,
                    "features": "|".join(columns),
                    "volume_status": VOLUME_LABEL if variant == "PRICE_AND_VOLUME_PROXY" else "NOT_USED",
                    "control_label": CONTROL_LABEL,
                })
            variant_results[variant] = {
                "n_flagged_sessions": int(flags.sum()),
                "max_anomaly_score": float(np.max(scores)),
                "any_flag": "YES" if flags.sum() else "NO",
            }
        reference = frame.loc[frame["period"] == "REFERENCE", "reported_volume"].to_numpy(dtype=float)
        evaluated = frame.loc[frame["period"] == "EVENT", "reported_volume"].to_numpy(dtype=float)
        welch_row = welch_values(reference, evaluated)
        if welch_row["welch_status"] != "CALCULATED":
            raise SystemExit(f"{candidate_id} passed the volume screen but the Welch test was not calculated.")
        pv = variant_results.get("PRICE_AND_VOLUME_PROXY", {})
        po = variant_results["PRICE_ONLY"]
        result_rows.append({
            "candidate_id": candidate_id,
            "company": company,
            "verified_day0": day0.isoformat(),
            "control_anchor": anchor.isoformat(),
            "separation_sessions": separation,
            "market_adjusted_model_ready": "YES" if pv else "NO",
            "price_volume_any_flag": pv.get("any_flag", ""),
            "price_volume_n_flagged_sessions": pv.get("n_flagged_sessions", ""),
            "price_volume_max_anomaly_score": pv.get("max_anomaly_score", ""),
            "price_only_any_flag": po["any_flag"],
            "price_only_n_flagged_sessions": po["n_flagged_sessions"],
            "price_only_max_anomaly_score": po["max_anomaly_score"],
            **welch_row,
            "n_estimators": N_ESTIMATORS,
            "random_state": RANDOM_STATE,
            "contamination": CONTAMINATION,
            "volume_status": VOLUME_LABEL,
            "control_label": CONTROL_LABEL,
            "scores_comparable_across_models": "NO_SEPARATELY_TRAINED",
        })
        selection_rows.append({
            **base,
            "selection_status": "FITTED",
            "skip_reason": "",
            "control_anchor": anchor.isoformat(),
            "separation_sessions": separation,
            "earliest_usable_date": usable_dates[0].isoformat(),
            "latest_usable_date_before_real_day0": usable_dates[-1].isoformat(),
            "separated_windows": len(separated),
            "contaminated_windows_excluded": contaminated_count,
            "chosen_before_scoring": "YES",
            "training_sessions": 120,
            "reference_sessions": 20,
            "evaluation_sessions": 10,
            "warm_up_and_lag_present": "YES",
        })

    selected = pd.DataFrame(selection_rows)
    if len(selected) != 157:
        raise SystemExit(f"Selection file has {len(selected)} rows, not 157.")
    overlap = pd.DataFrame(overlap_rows)
    results = pd.DataFrame(result_rows)
    scores = pd.DataFrame(score_rows)
    if len(results) != len(overlap) or set(results["candidate_id"]) != set(overlap["candidate_id"]):
        raise SystemExit("Fitted results do not match the overlap file.")
    if not scores.empty:
        if not np.isfinite(scores["anomaly_score"]).all():
            raise SystemExit("A control score is not finite.")
        if set(scores["n_estimators"]) != {N_ESTIMATORS} or set(scores["random_state"]) != {RANDOM_STATE}:
            raise SystemExit("Control model settings differ from the takeover run.")
        if set(scores["contamination"].round(2) if hasattr(scores["contamination"], "round") else scores["contamination"]) != {CONTAMINATION}:
            if {float(item) for item in scores["contamination"]} != {CONTAMINATION}:
                raise SystemExit("Contamination was not 0.05.")

    event_pv = event_summary[event_summary["model_variant"] == "PRICE_AND_VOLUME_PROXY"][
        ["candidate_id", "any_flag", "n_flagged_sessions", "max_anomaly_score"]
    ].rename(columns={"any_flag": "event_price_volume_flag", "n_flagged_sessions": "event_price_volume_n_flagged", "max_anomaly_score": "event_price_volume_max_score"})
    event_po = event_summary[event_summary["model_variant"] == "PRICE_ONLY"][
        ["candidate_id", "any_flag", "n_flagged_sessions", "max_anomaly_score"]
    ].rename(columns={"any_flag": "event_price_only_flag", "n_flagged_sessions": "event_price_only_n_flagged", "max_anomaly_score": "event_price_only_max_score"})
    event_w = event_welch[["candidate_id", "above_threshold", "one_sided_p_value"]].rename(
        columns={"above_threshold": "event_welch_flag", "one_sided_p_value": "event_welch_p_value"}
    )
    comparison = results.merge(event_pv, on="candidate_id", how="left").merge(event_po, on="candidate_id", how="left").merge(event_w, on="candidate_id", how="left")
    comparison = comparison.merge(
        overlap[["candidate_id", "shared_sessions_between_experiments", "control_evaluation_overlaps_event_training", "fully_non_overlapping_blocks"]],
        on="candidate_id",
        how="left",
    )
    if comparison[["event_price_only_flag", "event_welch_flag"]].isna().any().any():
        raise SystemExit("A fitted control has no saved takeover price-only or Welch result.")
    # Fair paired PV comparison uses only cases with both takeover and control seven-feature fits.
    comparison = comparison[
        (comparison["market_adjusted_model_ready"] == "YES")
        & comparison["event_price_volume_flag"].notna()
        & comparison["price_volume_any_flag"].isin(["YES", "NO"])
    ].copy()
    if comparison.empty:
        raise SystemExit("No paired controls remain after requiring market-adjusted features.")
    comparison["control_price_volume_flag"] = comparison["price_volume_any_flag"]
    comparison["control_price_only_flag"] = comparison["price_only_any_flag"]
    comparison["control_welch_flag"] = comparison["welch_above_threshold"]
    comparison["pair_price_volume"] = np.select(
        [
            (comparison["event_price_volume_flag"] == "YES") & (comparison["control_price_volume_flag"] == "YES"),
            (comparison["event_price_volume_flag"] == "YES") & (comparison["control_price_volume_flag"] == "NO"),
            (comparison["event_price_volume_flag"] == "NO") & (comparison["control_price_volume_flag"] == "YES"),
        ],
        ["BOTH", "TAKEOVER_ONLY", "EARLIER_ONLY"],
        default="NEITHER",
    )
    comparison["pair_welch"] = np.select(
        [
            (comparison["event_welch_flag"] == "YES") & (comparison["control_welch_flag"] == "YES"),
            (comparison["event_welch_flag"] == "YES") & (comparison["control_welch_flag"] == "NO"),
            (comparison["event_welch_flag"] == "NO") & (comparison["control_welch_flag"] == "YES"),
        ],
        ["BOTH", "TAKEOVER_ONLY", "EARLIER_ONLY"],
        default="NEITHER",
    )
    comparison["comparison_sample"] = "MATCHED_SUBSET_ONLY"
    comparison["control_label"] = CONTROL_LABEL
    comparison["result_interpretation"] = "PROVISIONAL_OVERLAPPING_HISTORY_NOT_ACCURACY"

    selected.to_csv(OUT / "selected_control_windows.csv", index=False)
    overlap.to_csv(OUT / "control_window_overlap.csv", index=False)
    scores.to_csv(OUT / "control_daily_scores.csv", index=False)
    results.to_csv(OUT / "control_event_results.csv", index=False)
    comparison.to_csv(OUT / "paired_event_control_comparison.csv", index=False)
    if older_case_count == 0:
        older_notes = [
            "No other local price file for these 157 companies contains an earlier date than the file already used for the takeover model. The search covered CSV files whose names contain the candidate ID under the raw and cleaned market-data folders. HTML pages were not treated as a second price history.",
        ]
    else:
        company_word = "One company has" if older_case_count == 1 else f"{older_case_count} companies have"
        older_notes = [
            f"{company_word} another local CSV, named with the same candidate ID, whose earliest date is older than the modelled file. Those files were not appended. Their price scale, identity and adjustment were not rechecked in this run, so combining them would have created a new series.",
            "",
            "Examples:",
            "",
        ]
        older_notes.extend(f"- {item}" for item in older_examples)
    write_report(selected, overlap, comparison, older_notes)
    write_figure(comparison)
    print("starting", 157)
    print("fitted", int((selected["selection_status"] == "FITTED").sum()))
    print("skipped", selected.loc[selected["selection_status"] != "FITTED", "skip_reason"].value_counts().to_string())
    print("separation", int(results["separation_sessions"].min()), int(results["separation_sessions"].median()), int(results["separation_sessions"].max()))
    print("shared", int(overlap["shared_sessions_between_experiments"].min()), int(overlap["shared_sessions_between_experiments"].median()), int(overlap["shared_sessions_between_experiments"].max()), int(overlap["shared_sessions_between_experiments"].sum()))
    print("eval_in_training", int((overlap["control_evaluation_overlaps_event_training"] == "YES").sum()), int(overlap["control_evaluation_sessions_inside_event_training"].min()), int(overlap["control_evaluation_sessions_inside_event_training"].max()))
    print("fully_separate", overlap["fully_non_overlapping_blocks"].value_counts().to_dict())
    print("older_files", older_case_count)
    print("pv", pair_counts(comparison["event_price_volume_flag"], comparison["control_price_volume_flag"]))
    print("welch", pair_counts(comparison["event_welch_flag"], comparison["control_welch_flag"]))
    print("po", pair_counts(comparison["event_price_only_flag"], comparison["control_price_only_flag"]))


if __name__ == "__main__":
    main()
