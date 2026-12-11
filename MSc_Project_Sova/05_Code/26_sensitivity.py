#!/usr/bin/env python3
"""Exploratory Isolation Forest sensitivity on the saved 177 and 157 cases.

Two alternatives are fitted. One uses the most recent 100 of the original
120 training sessions. The other keeps 120 sessions and sets contamination
to 0.10. Evaluation dates, features and the provisional control anchors are
unchanged. Welch is not refitted. Original result files are not edited.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any, cast

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark_utils import (  # noqa: E402
    apply_market_adjusted_column,
    load_benchmark_returns,
    load_listing_segments,
)

# One fit result: status text plus counts, scores and date lists.
Record = dict[str, Any]
# One summary row: text labels plus integer counts.
SummaryRow = dict[str, str | int]

MANIFEST = ROOT / "06_Results" / "Exploratory_Model_01" / "exploratory_input_manifest.csv"
FEATURES = ROOT / "06_Results" / "Exploratory_Model_01" / "exploratory_daily_features.csv"
SUMMARY = ROOT / "06_Results" / "Exploratory_Model_01" / "isolation_forest_event_summary.csv"
CONTROL_WINDOWS = ROOT / "06_Results" / "Matched_Controls_Experiment_01" / "selected_control_windows.csv"
CONTROL_RESULTS = ROOT / "06_Results" / "Matched_Controls_Experiment_01" / "control_event_results.csv"
CONTROL_SCORES = ROOT / "06_Results" / "Matched_Controls_Experiment_01" / "control_daily_scores.csv"
OUT = ROOT / "06_Results" / "Sensitivity_Analysis_01"
FIGURES = ROOT / "07_Figures" / "Sensitivity_Analysis_01"
CONTROL_SCRIPT = ROOT / "05_Code" / "23_run_provisional_matched_controls.py"

FEATURES_USED = [
    "daily_return",
    "absolute_daily_return",
    "high_low_range",
    "rolling_volatility",
    "relative_volume",
    "log1p_reported_volume",
    "market_adjusted_return",
]
N_ESTIMATORS = 200
RANDOM_STATE = 42
VOLUME_LABEL = "EXPLORATORY_UNVERIFIED_VOLUME_PROXY"
SCENARIOS = (
    {"scenario": "BASELINE", "training_sessions": 120, "contamination": 0.05},
    {"scenario": "TRAINING_100", "training_sessions": 100, "contamination": 0.05},
    {"scenario": "CONTAMINATION_0_10", "training_sessions": 120, "contamination": 0.10},
)


def load_control_module() -> Any:
    spec = importlib.util.spec_from_file_location("provisional_controls", CONTROL_SCRIPT)
    module = importlib.util.module_from_spec(spec)  # pyright: ignore[reportArgumentType]
    spec.loader.exec_module(module)  # pyright: ignore[reportOptionalMemberAccess]
    return module


def fit_price_volume(frame: pd.DataFrame, training_sessions: int, contamination: float) -> Record:
    training = frame.loc[frame["period"] == "TRAINING"].sort_values("relative_session")
    evaluation = frame.loc[frame["period"] == "EVENT"].sort_values("relative_session")
    if len(training) != 120 or len(evaluation) != 10:
        return {"status": "FAILED", "skip_reason": f"WINDOW_SHAPE_{len(training)}_{len(evaluation)}"}
    if training["relative_session"].iloc[0] != -150 or training["relative_session"].iloc[-1] != -31:
        return {"status": "FAILED", "skip_reason": "TRAINING_POSITIONS_NOT_ORIGINAL"}
    if evaluation["relative_session"].iloc[0] != -10 or evaluation["relative_session"].iloc[-1] != -1:
        return {"status": "FAILED", "skip_reason": "EVALUATION_POSITIONS_MOVED"}
    used = training.tail(training_sessions)
    if len(used) != training_sessions:
        return {"status": "FAILED", "skip_reason": "TRAINING_SUBSET_SHORT"}
    if int(used["relative_session"].iloc[-1]) != -31:
        return {"status": "FAILED", "skip_reason": "TRAINING_SUBSET_NOT_MOST_RECENT"}
    if training_sessions == 100 and int(used["relative_session"].iloc[0]) != -130:
        return {"status": "FAILED", "skip_reason": "TRAINING_100_NOT_SESSIONS_MINUS_130_TO_MINUS_31"}
    matrix_train = used[FEATURES_USED].to_numpy(dtype=float)
    matrix_eval = evaluation[FEATURES_USED].to_numpy(dtype=float)
    if not np.isfinite(matrix_train).all() or not np.isfinite(matrix_eval).all():
        return {"status": "FAILED", "skip_reason": "NON_FINITE_FEATURES"}
    model = IsolationForest(
        n_estimators=N_ESTIMATORS,
        contamination=contamination,
        random_state=RANDOM_STATE,
        n_jobs=1,
    )
    model.fit(matrix_train)
    scores = -model.decision_function(matrix_eval)
    flags = model.predict(matrix_eval) == -1
    if not np.isfinite(scores).all():
        return {"status": "FAILED", "skip_reason": "NON_FINITE_SCORES"}
    return {
        "status": "FITTED",
        "skip_reason": "",
        "n_flagged_sessions": int(flags.sum()),
        "any_flag": "YES" if bool(flags.any()) else "NO",
        "max_anomaly_score": float(np.max(scores)),
        "evaluation_start": str(evaluation["trading_date"].iloc[0])[:10],
        "evaluation_end": str(evaluation["trading_date"].iloc[-1])[:10],
        "training_start": str(used["trading_date"].iloc[0])[:10],
        "training_end": str(used["trading_date"].iloc[-1])[:10],
        "scores": scores,
        "flags": flags,
        "evaluation_dates": [str(item)[:10] for item in evaluation["trading_date"]],
    }


def takeover_frames(features: pd.DataFrame, modelled: pd.DataFrame) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    for candidate_id in modelled["candidate_id"]:
        frame = cast(pd.DataFrame, features.loc[features["candidate_id"] == candidate_id]).copy()
        frame["relative_session"] = frame["relative_session"].astype(int)
        frames[candidate_id] = frame
    return frames


def control_frames(module: Any, windows: pd.DataFrame) -> dict[str, tuple[pd.DataFrame, str]]:
    calendar = module.london_calendar(module.date(2015, 1, 1), module.date(2026, 12, 31))
    index_of = {item: position for position, item in enumerate(calendar)}
    listing = load_listing_segments()
    benchmark_returns = load_benchmark_returns()
    built: dict[str, tuple[pd.DataFrame, str]] = {}
    for row in windows.to_dict("records"):
        candidate_id = row["candidate_id"]
        anchor = module.parse_iso(row["control_anchor"])
        day0 = module.parse_iso(row["verified_day0"])
        path = ROOT / row["price_source"]
        if anchor is None or day0 is None or anchor not in index_of or not path.exists():
            built[candidate_id] = (pd.DataFrame(), "CONTROL_ANCHOR_OR_PRICE_FILE_UNUSABLE")
            continue
        prices = module.load_prices(path)
        usable = {item: price for item, price in prices.items() if item < day0 and module.ohlc_ok(price)}
        anchor_index = index_of[anchor]
        window_days = calendar[anchor_index - module.PRIOR_SESSIONS:anchor_index]
        if len(window_days) != 171 or any(item not in usable for item in window_days):
            built[candidate_id] = (pd.DataFrame(), "SAVED_CONTROL_WINDOW_NOT_REBUILT")
            continue
        if module.scale_break(usable, window_days):
            built[candidate_id] = (pd.DataFrame(), "SAVED_CONTROL_WINDOW_HAS_SCALE_BREAK")
            continue
        selected = [
            (module.LAG_POSITION + offset, item_day, usable[item_day])
            for offset, item_day in enumerate(window_days)
        ]
        frame: pd.DataFrame = module.build_frame(candidate_id, row["company"], day0, anchor, selected)
        if candidate_id not in listing:
            built[candidate_id] = (frame, "LISTING_SEGMENT_MISSING")
            continue
        frame = apply_market_adjusted_column(
            frame,
            listing[candidate_id]["benchmark_ticker"],
            benchmark_returns,
        )
        problem: str = module.volume_problem(frame)
        if problem:
            built[candidate_id] = (frame, problem)
            continue
        built[candidate_id] = (frame, "")
    return built


def run_population(frames: dict[str, pd.DataFrame], meta: pd.DataFrame, population: str) -> list[Record]:
    rows: list[Record] = []
    for scenario in SCENARIOS:
        for item in meta.to_dict("records"):
            candidate_id = item["candidate_id"]
            frame = frames[candidate_id]
            fitted = fit_price_volume(frame, cast(int, scenario["training_sessions"]), cast(float, scenario["contamination"]))
            rows.append({
                "population": population,
                "scenario": scenario["scenario"],
                "candidate_id": candidate_id,
                "company": item["company"],
                "verified_day0": str(item["verified_day0"])[:10],
                "control_anchor": str(item.get("control_anchor", ""))[:10],
                "training_sessions_requested": scenario["training_sessions"],
                "contamination": scenario["contamination"],
                "n_estimators": N_ESTIMATORS,
                "random_state": RANDOM_STATE,
                "features": "|".join(FEATURES_USED),
                "volume_status": VOLUME_LABEL,
                "status": fitted["status"],
                "skip_reason": fitted["skip_reason"],
                "training_start": fitted.get("training_start", ""),
                "training_end": fitted.get("training_end", ""),
                "evaluation_start": fitted.get("evaluation_start", ""),
                "evaluation_end": fitted.get("evaluation_end", ""),
                "n_evaluated_sessions": 10 if fitted["status"] == "FITTED" else "",
                "n_flagged_sessions": fitted.get("n_flagged_sessions", ""),
                "any_flag": fitted.get("any_flag", ""),
                "max_anomaly_score": fitted.get("max_anomaly_score", ""),
                "score_definition": "negative IsolationForest decision_function",
                "score_orientation": "HIGHER_MEANS_MORE_ANOMALOUS",
                "scores_not_compared_across_fits": "YES",
            })
    return rows


def attach_baseline_change(results: pd.DataFrame) -> pd.DataFrame:
    baseline = results.loc[
        results["scenario"] == "BASELINE",
        ["population", "candidate_id", "any_flag", "n_flagged_sessions"],
    ].rename(columns={"any_flag": "baseline_any_flag", "n_flagged_sessions": "baseline_n_flagged_sessions"})
    merged = results.merge(baseline, on=["population", "candidate_id"], how="left")
    merged["flag_changed_vs_baseline"] = np.where(
        merged["status"] != "FITTED",
        "",
        np.where(merged["any_flag"] == merged["baseline_any_flag"], "NO", "YES"),
    )
    merged.loc[merged["scenario"] == "BASELINE", "flag_changed_vs_baseline"] = "NO"
    return merged


def overlap_counts(baseline: pd.Series, alternative: pd.Series) -> dict[str, int]:
    both = int(((baseline == "YES") & (alternative == "YES")).sum())
    baseline_only = int(((baseline == "YES") & (alternative == "NO")).sum())
    alternative_only = int(((baseline == "NO") & (alternative == "YES")).sum())
    neither = int(((baseline == "NO") & (alternative == "NO")).sum())
    return {
        "both_flagged": both,
        "baseline_only": baseline_only,
        "alternative_only": alternative_only,
        "neither_flagged": neither,
        "flags_changed": baseline_only + alternative_only,
        "flags_unchanged": both + neither,
    }


def pair_counts(takeover: pd.Series, earlier: pd.Series) -> dict[str, int]:
    return {
        "takeover_flagged": int((takeover == "YES").sum()),
        "earlier_flagged": int((earlier == "YES").sum()),
        "both": int(((takeover == "YES") & (earlier == "YES")).sum()),
        "takeover_only": int(((takeover == "YES") & (earlier == "NO")).sum()),
        "earlier_only": int(((takeover == "NO") & (earlier == "YES")).sum()),
        "neither": int(((takeover == "NO") & (earlier == "NO")).sum()),
    }


def verify_takeover_baseline(frames: dict[str, pd.DataFrame], saved: pd.DataFrame) -> None:
    saved_pv = saved[saved["model_variant"] == "PRICE_AND_VOLUME_PROXY"].set_index("candidate_id")
    mismatches: list[str] = []
    for candidate_id, frame in frames.items():
        fitted = fit_price_volume(frame, 120, 0.05)
        if candidate_id not in saved_pv.index:
            if fitted["status"] == "FITTED":
                mismatches.append(candidate_id + ":unexpected_fit")
            continue
        original = cast("pd.Series[str]", saved_pv.loc[candidate_id])
        if fitted["status"] != "FITTED":
            mismatches.append(candidate_id + ":" + fitted["skip_reason"])
            continue
        if fitted["any_flag"] != original["any_flag"] or int(fitted["n_flagged_sessions"]) != int(original["n_flagged_sessions"]):
            mismatches.append(candidate_id)
        elif abs(float(fitted["max_anomaly_score"]) - float(original["max_anomaly_score"])) > 1e-8:
            mismatches.append(candidate_id + ":score")
    if mismatches:
        raise SystemExit("Baseline takeover refit does not match the saved results: " + ",".join(mismatches[:8]))


def verify_control_baseline(frames: dict[str, tuple[pd.DataFrame, str]], saved: pd.DataFrame, saved_days: pd.DataFrame) -> None:
    saved = saved.set_index("candidate_id")
    day_flags = saved_days[saved_days["model_variant"] == "PRICE_AND_VOLUME_PROXY"]
    mismatches: list[str] = []
    for candidate_id, (frame, problem) in frames.items():
        if problem:
            mismatches.append(candidate_id + ":" + problem)
            continue
        fitted = fit_price_volume(frame, 120, 0.05)
        original = cast("pd.Series[str]", saved.loc[candidate_id])
        original_days = day_flags.loc[day_flags["candidate_id"] == candidate_id].copy()
        original_days["relative_session_number"] = pd.to_numeric(original_days["relative_session"])
        original_days = original_days.sort_values("relative_session_number")
        same_dates: bool = list(original_days["trading_date"].astype(str).str.slice(0, 10)) == fitted.get("evaluation_dates", [])
        same_flag: bool = fitted.get("any_flag") == original["price_volume_any_flag"]
        same_count: bool = fitted.get("n_flagged_sessions") == int(original["price_volume_n_flagged_sessions"])
        if not same_dates or not same_flag or not same_count:
            mismatches.append(candidate_id)
    if mismatches:
        raise SystemExit("Rebuilt control baseline does not match the saved Task 23 results: " + ",".join(mismatches[:8]))


def summarise(results: pd.DataFrame) -> pd.DataFrame:
    rows: list[SummaryRow] = []
    for population in ("TAKEOVER_177", "TAKEOVER_157", "EARLIER_157"):
        block = results[results["population"] == population]
        baseline = block[block["scenario"] == "BASELINE"].set_index("candidate_id")
        for scenario in ("BASELINE", "TRAINING_100", "CONTAMINATION_0_10"):
            current = block[block["scenario"] == scenario].set_index("candidate_id")
            fitted = current[current["status"] == "FITTED"]
            counts = overlap_counts(baseline.loc[fitted.index, "any_flag"], fitted["any_flag"])
            flagged_days = int(pd.to_numeric(fitted["n_flagged_sessions"], errors="coerce").sum())
            rows.append({
                "row_type": "POPULATION",
                "population": population,
                "scenario": scenario,
                "n_attempted": int(len(current)),
                "n_fitted": int(len(fitted)),
                "n_failed": int((current["status"] != "FITTED").sum()),
                "n_events_flagged": int((fitted["any_flag"] == "YES").sum()),
                "n_flagged_sessions": flagged_days,
                **counts,
            })
    takeover = results[results["population"] == "TAKEOVER_157"]
    earlier = results[results["population"] == "EARLIER_157"]
    for scenario in ("BASELINE", "TRAINING_100", "CONTAMINATION_0_10"):
        left = takeover[takeover["scenario"] == scenario].set_index("candidate_id")
        right = earlier[earlier["scenario"] == scenario].set_index("candidate_id")
        common = left.index.intersection(right.index)
        usable = [
            item for item in common
            if cast(str, left.loc[item, "status"]) == "FITTED" and cast(str, right.loc[item, "status"]) == "FITTED"
        ]
        counts = pair_counts(left.loc[usable, "any_flag"], right.loc[usable, "any_flag"])
        rows.append({
            "row_type": "PAIRED_157",
            "population": "PAIRED_157",
            "scenario": scenario,
            "n_attempted": int(len(common)),
            "n_fitted": len(usable),
            "n_failed": int(len(common) - len(usable)),
            "n_events_flagged": "",
            "n_flagged_sessions": "",
            "both_flagged": counts["both"],
            "baseline_only": "",
            "alternative_only": "",
            "neither_flagged": counts["neither"],
            "flags_changed": "",
            "flags_unchanged": "",
            "takeover_flagged": counts["takeover_flagged"],
            "earlier_flagged": counts["earlier_flagged"],
            "takeover_only": counts["takeover_only"],
            "earlier_only": counts["earlier_only"],
            "takeover_flagged_more_often": "YES" if counts["takeover_flagged"] > counts["earlier_flagged"] else "NO",
        })
    return pd.DataFrame(rows)


def write_figure(summary: pd.DataFrame) -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    labels = ["Baseline\n120 sessions\ncontamination 0.05", "Training 100\ncontamination 0.05", "Training 120\ncontamination 0.10"]
    keys = ["BASELINE", "TRAINING_100", "CONTAMINATION_0_10"]
    takeover_177 = summary[(summary["row_type"] == "POPULATION") & (summary["population"] == "TAKEOVER_177")].set_index("scenario")
    paired = summary[summary["row_type"] == "PAIRED_157"].set_index("scenario")
    figure, axes = plt.subplots(1, 2, figsize=(11.2, 5.6))  # pyright: ignore[reportUnknownMemberType]
    positions = np.arange(len(keys))
    left = [int(cast(int, takeover_177.loc[key, "n_events_flagged"])) for key in keys]
    bars = axes[0].bar(positions, left, color="#08306b", width=0.62)
    axes[0].set_xticks(positions)
    axes[0].set_xticklabels(labels)
    axes[0].set_ylabel("Takeover events flagged")
    axes[0].set_title("177 takeover events")
    axes[0].set_ylim(0, 177)
    for bar, value in zip(bars, left):
        axes[0].text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 2, str(value), ha="center", va="bottom", fontsize=9)

    width = 0.36
    takeover_157 = [int(cast(int, paired.loc[key, "takeover_flagged"])) for key in keys]
    earlier_157 = [int(cast(int, paired.loc[key, "earlier_flagged"])) for key in keys]
    first = axes[1].bar(positions - width / 2, takeover_157, width, color="#08306b", label="Takeover window")
    second = axes[1].bar(positions + width / 2, earlier_157, width, color="#a50f15", label="Earlier window")
    axes[1].set_xticks(positions)
    axes[1].set_xticklabels(labels)
    axes[1].set_ylabel("Companies flagged")
    axes[1].set_title("157 provisional pairs")
    axes[1].set_ylim(0, 157)
    axes[1].legend(frameon=False)
    for series in (first, second):
        for bar in series:
            axes[1].text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 2, str(int(bar.get_height())), ha="center", va="bottom", fontsize=8)
    figure.suptitle("Exploratory Isolation Forest sensitivity", fontsize=13)  # pyright: ignore[reportUnknownMemberType]
    figure.text(  # pyright: ignore[reportUnknownMemberType]
        0.01,
        0.01,
        "Price-and-volume Isolation Forest only. A higher contamination setting changes the flag threshold.\n"
        "More flags are not better detection. The earlier windows reuse takeover training history.\n"
        "Flags are not accuracy and are not evidence of insider dealing.",
        fontsize=8,
    )
    figure.tight_layout(rect=(0, 0.10, 1, 0.94))
    figure.savefig(FIGURES / "figure_01_sensitivity_comparison.png", dpi=150)  # pyright: ignore[reportArgumentType, reportUnknownMemberType]
    plt.close(figure)  # pyright: ignore[reportUnknownMemberType]


def sentence_for_change(summary: pd.DataFrame, population: str, scenario: str) -> str:
    row = summary[(summary["population"] == population) & (summary["scenario"] == scenario)].iloc[0]
    return (
        f"{int(row['n_events_flagged'])} flagged, {int(row['n_flagged_sessions'])} flagged sessions, "
        f"{int(row['flags_changed'])} event-level flags changed "
        f"({int(row['baseline_only'])} lost a baseline flag and {int(row['alternative_only'])} gained a flag; "
        f"{int(row['both_flagged'])} stayed flagged and {int(row['neither_flagged'])} stayed unflagged)."
    )


def write_report(summary: pd.DataFrame, results: pd.DataFrame) -> None:
    failed = results[results["status"] != "FITTED"]
    base_177 = summary[(summary["population"] == "TAKEOVER_177") & (summary["scenario"] == "BASELINE")].iloc[0]
    base_pair = summary[(summary["row_type"] == "PAIRED_157") & (summary["scenario"] == "BASELINE")].iloc[0]
    train_pair = summary[(summary["row_type"] == "PAIRED_157") & (summary["scenario"] == "TRAINING_100")].iloc[0]
    cont_pair = summary[(summary["row_type"] == "PAIRED_157") & (summary["scenario"] == "CONTAMINATION_0_10")].iloc[0]
    lines = [
        "# Exploratory Isolation Forest sensitivity",
        "",
        "This run refits the price-and-volume Isolation Forest only. The saved Task 17 and Task 23 outputs were read and were not edited. A baseline refit on the same features reproduced the saved event-level flags before the alternatives were interpreted.",
        "",
        "The baseline is 120 training sessions, 200 trees, contamination 0.05 and random state 42. The evaluation window remains the ten sessions immediately before the relevant Day 0. The Welch reference dates are not moved and the Welch test is not refitted.",
        "",
        "Training 100 uses sessions −130 to −31, the most recent 100 sessions inside the original training block of sessions −150 to −31. Sessions −30 to −11 and −10 to −1 are untouched. Contamination 0.10 keeps the original 120 training sessions and changes the flag threshold. Scores from separately fitted forests are not treated as one scale.",
        "",
        "## Reproduction and coverage",
        "",
        f"Takeover events attempted: 177. Fitted under every scenario: {int(base_177['n_fitted'])}. Failed: {int(base_177['n_failed'])}.",
        f"Provisional pairs attempted: 157. Fitted pairs under the baseline: {int(base_pair['n_fitted'])}. Failed: {int(base_pair['n_failed'])}.",
        "No case was removed because of its score.",
        "",
        "Saved baseline takeover flags reproduced: 90 of 177." if int(base_177["n_events_flagged"]) == 90 else f"Baseline takeover flags in this refit: {int(base_177['n_events_flagged'])} of 177.",
        f"Saved baseline pair: takeover windows flagged {int(base_pair['takeover_flagged'])}, earlier windows flagged {int(base_pair['earlier_flagged'])}.",
        "",
        "## Training reduced to 100 sessions",
        "",
        "On the 177 takeover events, " + sentence_for_change(summary, "TAKEOVER_177", "TRAINING_100"),
        "On the 157 earlier windows, " + sentence_for_change(summary, "EARLIER_157", "TRAINING_100"),
        (
            f"On the same 157 companies, the takeover window was flagged {int(train_pair['takeover_flagged'])} times "
            f"and the earlier window {int(train_pair['earlier_flagged'])} times "
            f"(both {int(train_pair['both_flagged'])}, takeover only {int(train_pair['takeover_only'])}, "
            f"earlier only {int(train_pair['earlier_only'])}, neither {int(train_pair['neither_flagged'])})."
        ),
        (
            "The takeover window remained more frequently flagged than the earlier window."
            if train_pair["takeover_flagged_more_often"] == "YES"
            else "The takeover window was not more frequently flagged than the earlier window."
        ),
        "",
        "## Contamination increased to 0.10",
        "",
        "On the 177 takeover events, " + sentence_for_change(summary, "TAKEOVER_177", "CONTAMINATION_0_10"),
        "On the 157 earlier windows, " + sentence_for_change(summary, "EARLIER_157", "CONTAMINATION_0_10"),
        (
            f"On the same 157 companies, the takeover window was flagged {int(cont_pair['takeover_flagged'])} times "
            f"and the earlier window {int(cont_pair['earlier_flagged'])} times "
            f"(both {int(cont_pair['both_flagged'])}, takeover only {int(cont_pair['takeover_only'])}, "
            f"earlier only {int(cont_pair['earlier_only'])}, neither {int(cont_pair['neither_flagged'])})."
        ),
        (
            "The takeover window remained more frequently flagged than the earlier window."
            if cont_pair["takeover_flagged_more_often"] == "YES"
            else "The takeover window was not more frequently flagged than the earlier window."
        ),
        "",
        "The higher contamination setting changes how many training observations the model treats as outliers, and therefore the threshold used for the ten evaluation sessions. A larger flag count is not evidence of better detection.",
        "",
        "## Reading",
        "",
        "The 100-session check asks whether dropping the oldest 20 training sessions changes which events are flagged. The contamination check asks whether a looser threshold mainly increases the count. Neither check estimates accuracy. There is no verified label for a truly abnormal day.",
        "",
        "These settings are exploratory. They have not been confirmed by the supervisor as the final specification.",
        "",
        "## Limitations",
        "",
        "The earlier comparison windows still reuse observations from the takeover model's training history. Other company announcements were not screened. Provider-reported volume remains an unverified volume field. The final dissertation sample is not fixed. A flagged session is an unusual statistical result under the stated settings. It is not evidence of insider dealing or market abuse.",
        "",
    ]
    if len(failed):
        lines.extend(["## Technical failures", ""])
        for row in failed.to_dict("records"):
            lines.append(f"- {row['population']} {row['scenario']} {row['candidate_id']}: {row['skip_reason']}")
        lines.append("")
    (OUT / "SENSITIVITY_ANALYSIS_REPORT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)
    manifest = pd.read_csv(MANIFEST, dtype=str).fillna("")
    modelled = manifest[manifest["price_model_included"] == "YES"].copy()
    if len(modelled) != 177 or modelled["candidate_id"].nunique() != 177:
        raise SystemExit("The saved manifest does not contain 177 modelled events.")
    features = pd.read_csv(FEATURES)
    frames = takeover_frames(features, modelled)
    saved_summary = pd.read_csv(SUMMARY, dtype=str)
    verify_takeover_baseline(frames, saved_summary)

    windows = pd.read_csv(CONTROL_WINDOWS, dtype=str).fillna("")
    windows = windows[windows["selection_status"] == "FITTED"].copy()
    if windows["candidate_id"].nunique() != len(windows):
        raise SystemExit("Duplicate fitted control windows.")
    if not set(windows["candidate_id"]).issubset(set(modelled["candidate_id"])):
        raise SystemExit("A control case is outside the 177 modelled events.")
    module = load_control_module()
    rebuilt = control_frames(module, windows)
    control_results = pd.read_csv(CONTROL_RESULTS, dtype=str)
    control_scores = pd.read_csv(CONTROL_SCORES, dtype=str)
    # Baseline check only for controls that have a saved seven-feature fit.
    pv_ready_controls = set(
        control_results.loc[
            control_results["price_volume_any_flag"].isin(["YES", "NO"]),
            "candidate_id",
        ]
    )
    verify_control_baseline(
        {cid: rebuilt[cid] for cid in pv_ready_controls if cid in rebuilt},
        control_results[control_results["candidate_id"].isin(pv_ready_controls)].copy(),
        control_scores[
            (control_scores["candidate_id"].isin(pv_ready_controls))
            & (control_scores["model_variant"] == "PRICE_AND_VOLUME_PROXY")
        ].copy(),
    )

    control_ready: dict[str, pd.DataFrame] = {}
    for candidate_id, (frame, problem) in rebuilt.items():
        if problem:
            continue
        if candidate_id not in pv_ready_controls:
            continue
        control_ready[candidate_id] = frame

    takeover_ready_ids = set(
        saved_summary.loc[
            saved_summary["model_variant"] == "PRICE_AND_VOLUME_PROXY",
            "candidate_id",
        ]
    )
    modelled_ready = modelled[modelled["candidate_id"].isin(takeover_ready_ids)].copy()
    takeover_paired = modelled_ready[modelled_ready["candidate_id"].isin(set(control_ready))].copy()
    takeover_paired = takeover_paired.merge(
        windows[["candidate_id", "control_anchor"]],
        on="candidate_id",
        how="left",
    )
    modelled_ready = modelled_ready.copy()
    modelled_ready["control_anchor"] = ""
    windows_ready = windows[windows["candidate_id"].isin(set(control_ready))].copy()
    results = pd.DataFrame(
        run_population(frames, modelled_ready, "TAKEOVER_177")
        + run_population(frames, takeover_paired, "TAKEOVER_157")
        + run_population(control_ready, windows_ready, "EARLIER_157")
    )
    results = attach_baseline_change(results)
    failed = results.loc[results["status"] != "FITTED", ["population", "scenario", "candidate_id", "skip_reason"]]
    if not failed.empty:
        allowed = {"NON_FINITE_FEATURES"}
        unexpected = failed[~failed["skip_reason"].isin(allowed)]
        if not unexpected.empty:
            raise SystemExit("A sensitivity case failed:\n" + unexpected.to_string(index=False))
    summary = summarise(results)
    column_order = [
        "population", "scenario", "candidate_id", "company", "verified_day0", "control_anchor",
        "training_sessions_requested", "contamination", "n_estimators", "random_state",
        "status", "skip_reason", "training_start", "training_end", "evaluation_start", "evaluation_end",
        "n_evaluated_sessions", "n_flagged_sessions", "any_flag", "baseline_any_flag",
        "baseline_n_flagged_sessions", "flag_changed_vs_baseline", "max_anomaly_score",
        "features", "volume_status", "score_definition", "score_orientation", "scores_not_compared_across_fits",
    ]
    results[column_order].to_csv(OUT / "sensitivity_case_results.csv", index=False)
    summary.to_csv(OUT / "sensitivity_comparison_summary.csv", index=False)
    write_figure(summary)
    write_report(summary, results)
    print(summary[summary["row_type"] == "POPULATION"][
        ["population", "scenario", "n_fitted", "n_events_flagged", "n_flagged_sessions", "flags_changed"]
    ].to_string(index=False))
    print(summary[summary["row_type"] == "PAIRED_157"][
        ["scenario", "takeover_flagged", "earlier_flagged", "both_flagged", "takeover_only", "earlier_only", "neither_flagged"]
    ].to_string(index=False))


if __name__ == "__main__":
    main()
