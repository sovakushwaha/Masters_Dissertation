#!/usr/bin/env python3
"""Compare and explain the saved exploratory model outputs.

Reads the 177-case Isolation Forest scores, event summaries, Welch results
and daily features. Does not refit models, change thresholds, or download data.
"""

# matplotlib leaves the **kwargs of its plotting methods untyped, so strict mode
# reports every call such as axis.text(..., fontsize=8). This turns off only that check.
# pyright: reportUnknownMemberType=false

from __future__ import annotations

from pathlib import Path
from typing import cast

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from numpy.typing import NDArray

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "06_Results" / "Exploratory_Model_01"
OUT = ROOT / "06_Results" / "Exploratory_Evaluation_02"
FIGURES = ROOT / "07_Figures" / "Exploratory_Evaluation_02"
EXAMPLE_ID = "CAND0285"

PRICE_FEATURES = [
    "daily_return",
    "absolute_daily_return",
    "high_low_range",
    "rolling_volatility",
]
VOLUME_FEATURES = ["relative_volume", "log1p_reported_volume"]
MARKET_FEATURE = ["market_adjusted_return"]
PRICE_VOLUME_MARKET_FEATURES = PRICE_FEATURES + VOLUME_FEATURES + MARKET_FEATURE
FEATURE_LABELS = {
    "daily_return": "Daily return",
    "absolute_daily_return": "Absolute daily return",
    "high_low_range": "High-low range",
    "rolling_volatility": "Rolling volatility",
    "relative_volume": "Relative provider volume",
    "log1p_reported_volume": "Log provider volume",
    "market_adjusted_return": "Market-adjusted return",
}


# pandas types every itertuples() cell as a general "Scalar" (which could even be
# bytes or complex), so the type checker rejects it for int(), float() or dates.
# These helpers state what the saved cells hold; nothing is converted differently.
def cell_text(value: object) -> str:
    return cast(str, value)


def cell_int(value: object) -> int:
    """int() of one cell. Raises exactly like int()."""
    return int(cast(int, value))


def cell_float(value: object) -> float:
    """float() of one cell. Raises exactly like float()."""
    return float(cast(float, value))


def load_inputs() -> dict[str, pd.DataFrame]:
    paths = {
        "manifest": SOURCE / "exploratory_input_manifest.csv",
        "summary": SOURCE / "isolation_forest_event_summary.csv",
        "scores": SOURCE / "isolation_forest_daily_scores.csv",
        "welch": SOURCE / "welch_exploratory_results.csv",
        "features": SOURCE / "exploratory_daily_features.csv",
    }
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        raise SystemExit("Missing source output: " + "; ".join(missing))
    return {name: pd.read_csv(path) for name, path in paths.items()}


def experimental_ids(manifest: pd.DataFrame) -> list[str]:
    included = manifest.loc[manifest["price_model_included"] == "YES", "candidate_id"]
    return included.tolist()


def event_table(inputs: dict[str, pd.DataFrame], ids: list[str]) -> pd.DataFrame:
    manifest = inputs["manifest"].set_index("candidate_id").loc[ids]
    summary = inputs["summary"]
    welch = inputs["welch"].set_index("candidate_id").loc[ids]
    if welch["welch_status"].ne("CALCULATED").any() or welch["above_threshold"].isna().any():
        raise SystemExit("A Welch result is missing or was not calculated. It was not treated as zero or as unflagged.")
    if welch["one_sided_p_value"].isna().any():
        raise SystemExit("A calculated Welch row has no p-value.")

    price = summary.loc[summary["model_variant"] == "PRICE_ONLY"].set_index("candidate_id").loc[ids]
    if len(price) != len(ids):
        raise SystemExit("PRICE_ONLY does not cover the same modelled cases.")
    both = summary.loc[summary["model_variant"] == "PRICE_AND_VOLUME_PROXY"].set_index("candidate_id")
    market_ready: list[str] = []
    pv_flags: list[object] = []
    pv_scores: list[object] = []
    for candidate_id in ids:
        if candidate_id in both.index:
            market_ready.append("YES")
            pv_flags.append(both.loc[candidate_id, "any_flag"])
            pv_scores.append(both.loc[candidate_id, "max_anomaly_score"])
        else:
            market_ready.append("NO")
            pv_flags.append("")
            pv_scores.append("")
    table = pd.DataFrame({
        "candidate_id": ids,
        "company": manifest["company"].to_numpy(),
        "verified_day0": manifest["verified_day0"].to_numpy(),
        "market_adjusted_model_ready": market_ready,
        "price_volume_if_event_flag": pv_flags,
        "price_volume_if_max_anomaly_score": pv_scores,
        "price_only_if_event_flag": price["any_flag"].to_numpy(),
        "price_only_if_max_anomaly_score": price["max_anomaly_score"].to_numpy(),
        "welch_one_sided_p_value": welch["one_sided_p_value"].to_numpy(),
        "welch_threshold_flag": welch["above_threshold"].to_numpy(),
        "reference_mean_provider_volume": welch["mean_reference_volume"].to_numpy(),
        "event_mean_provider_volume": welch["mean_event_volume"].to_numpy(),
        "event_reference_mean_ratio": welch["event_reference_mean_ratio"].to_numpy(),
        "welch_result_label": welch["result_label"].to_numpy(),
    })
    ready = table[table["market_adjusted_model_ready"] == "YES"]
    if ready.empty:
        raise SystemExit("No events have a fitted price-volume-market Isolation Forest.")
    merged = ready.merge(
        both.reset_index()[["candidate_id", "any_flag", "max_anomaly_score"]],
        on="candidate_id",
    )
    if not (
        (merged["price_volume_if_event_flag"] == merged["any_flag"]).all()
        and np.allclose(
            pd.to_numeric(merged["price_volume_if_max_anomaly_score"]),
            merged["max_anomaly_score"],
        )
    ):
        raise SystemExit("Price-and-volume flags do not match the saved event summary.")
    return table


def agreement_row(name: str, first: pd.Series, second: pd.Series, first_label: str, second_label: str) -> dict[str, str | int | float]:
    if len(first) != len(second) or first.isna().any() or second.isna().any():
        raise SystemExit(f"{name} has a missing flag. Missing was not read as unflagged.")
    both = int(((first == "YES") & (second == "YES")).sum())
    first_only = int(((first == "YES") & (second == "NO")).sum())
    second_only = int(((first == "NO") & (second == "YES")).sum())
    neither = int(((first == "NO") & (second == "NO")).sum())
    compared = both + first_only + second_only + neither
    if compared != len(first):
        raise SystemExit(f"{name} contains a flag other than YES or NO.")
    agreed = both + neither
    return {
        "comparison": name,
        "first_method": first_label,
        "second_method": second_label,
        "both_flag": both,
        "first_method_only": first_only,
        "second_method_only": second_only,
        "neither": neither,
        "cases_compared": compared,
        "cases_agreeing": agreed,
        "percentage_agreement": round(100 * agreed / compared, 1),
    }


def highest_scored_day(scores: pd.DataFrame) -> pd.DataFrame:
    """One saved evaluation day per case. Ties take the session closer to Day 0."""
    ordered = scores.sort_values(
        ["candidate_id", "anomaly_score", "relative_session"],
        ascending=[True, False, False],
    )
    return ordered.groupby("candidate_id", as_index=False).head(1)


def feature_context(features: pd.DataFrame, chosen: pd.DataFrame, feature_names: list[str]) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    training = features[features["period"] == "TRAINING"]
    for item in chosen.itertuples(index=False):
        if pd.to_datetime(cell_text(item.trading_date)) >= pd.to_datetime(cell_text(item.verified_day0)) or cell_int(item.relative_session) >= 0:
            raise SystemExit(f"{item.candidate_id} explanation date is not before Day 0.")
        history = training[training["candidate_id"] == item.candidate_id]
        observed_row = features[
            (features["candidate_id"] == item.candidate_id)
            & (features["trading_date"] == item.trading_date)
        ]
        if len(observed_row) != 1:
            raise SystemExit(f"{item.candidate_id} has no unique saved feature row on {item.trading_date}.")
        observed_row = observed_row.iloc[0]
        if observed_row["period"] != "EVENT":
            raise SystemExit(f"{item.candidate_id} highest score is not in the saved pre-event window.")
        for feature in feature_names:
            observed = cast(float, observed_row[feature])
            history_values: NDArray[np.float64] = history[feature].dropna().to_numpy(dtype=float)
            record: dict[str, object] = {
                "candidate_id": item.candidate_id,
                "company": item.company,
                "verified_day0": item.verified_day0,
                "model_variant": item.model_variant,
                "trading_date": item.trading_date,
                "relative_session": cell_int(item.relative_session),
                "anomaly_score": item.anomaly_score,
                "day_flagged": item.anomaly_flag,
                "event_flag": item.event_flag,
                "feature_name": feature,
                "observed_value": observed if pd.notna(observed) else "",
                "training_observations": int(len(history_values)),
                "training_median": "",
                "training_minimum": "",
                "training_maximum": "",
                "training_5th_percentile": "",
                "training_95th_percentile": "",
                "outside_usual_training_range": "",
                "outside_full_training_range": "",
                "training_percentile_rank": "",
                "usual_range_definition": "below the training 5th percentile or above the training 95th percentile",
                "explanation_limit": "Descriptive comparison with the training distribution, not SHAP, LIME or a cause.",
            }
            # -------------------calculating the percentiles and other statistics for the training data and comparing with the observed value--------------------------
            if pd.notna(observed) and len(history_values):
                p05, median, p95 = np.percentile(history_values, [5, 50, 95])
                minimum = float(np.min(history_values))
                maximum = float(np.max(history_values))
                record.update({
                    "training_median": median,
                    "training_minimum": minimum,
                    "training_maximum": maximum,
                    "training_5th_percentile": p05,
                    "training_95th_percentile": p95,
                    "outside_usual_training_range": "YES" if observed < p05 or observed > p95 else "NO",
                    "outside_full_training_range": "YES" if observed < minimum or observed > maximum else "NO",
                    "training_percentile_rank": 100 * float(np.mean(history_values <= observed)),
                })
            rows.append(record)
    return pd.DataFrame(rows)


def direction_counts(context: pd.DataFrame, variant: str, flagged_only: bool) -> dict[str, int]:
    part = context[context["model_variant"] == variant].copy()
    if flagged_only:
        part = part[part["day_flagged"] == "YES"]
    counts: dict[str, int] = {}
    for feature, label in FEATURE_LABELS.items():
        values = part[part["feature_name"] == feature]
        above = 0
        for row in values.itertuples(index=False):
            if row.outside_usual_training_range != "YES" or row.observed_value == "":
                continue
            if cell_float(row.observed_value) > cell_float(row.training_95th_percentile):
                above += 1
        counts[label] = above
    counts["days"] = int(part["candidate_id"].nunique())
    return counts


def example_notes(context: pd.DataFrame) -> list[str]:
    part = context[
        (context["candidate_id"] == EXAMPLE_ID)
        & (context["model_variant"] == "PRICE_AND_VOLUME_PROXY")
    ]
    notes: list[str] = []
    for row in part.itertuples(index=False):
        if row.outside_usual_training_range != "YES":
            continue
        side = "above" if cell_float(row.observed_value) > cell_float(row.training_95th_percentile) else "below"
        notes.append(f"{FEATURE_LABELS[cell_text(row.feature_name)]} is {side} the company's training 5th–95th percentile range")
    return notes


def write_figures(agreement: pd.DataFrame, context: pd.DataFrame) -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 10, "axes.titlesize": 12})

    def bars(axis: Axes, row: pd.Series, title: str, labels: list[str]) -> None:
        values = [row.both_flag, row.first_method_only, row.second_method_only, row.neither]
        colours = ["#08306b", "#6baed6", "#fc9272", "#bdbdbd"]
        bar_container = axis.bar(labels, values, color=colours)
        axis.set_title(title)
        axis.set_ylabel("Events")
        axis.set_xlabel("Existing flag, not a new threshold")
        for tick in axis.get_xticklabels():
            tick.set_rotation(15)
            tick.set_horizontalalignment("right")
        for patch, value in zip(bar_container.patches, values):
            axis.text(patch.get_x() + patch.get_width() / 2, value + 1, str(int(value)), ha="center", va="bottom", fontsize=9)
        axis.set_ylim(0, max(values) * 1.15)

    primary = agreement.iloc[0]
    figure, axis = plt.subplots(figsize=(9, 5.5))
    bars(
        axis, primary, "Price-and-volume Isolation Forest and Welch flags",
        ["Both", "Isolation Forest only", "Welch only", "Neither"],
    )
    figure.text(0.01, 0.01, "Caption: 177 saved events. Welch uses unverified provider volume. These counts are not accuracy.\nSource: saved Exploratory Model 01 event summary and Welch results.", fontsize=8)
    figure.tight_layout(rect=(0, 0.10, 1, 1))
    figure.savefig(FIGURES / "figure_01_price_volume_if_versus_welch.png", dpi=150)  # pyright: ignore[reportArgumentType]
    plt.close(figure)

    example = context[
        (context["candidate_id"] == EXAMPLE_ID)
        & (context["model_variant"] == "PRICE_AND_VOLUME_PROXY")
    ].copy()
    if example.empty:
        raise SystemExit(f"{EXAMPLE_ID} is not in the saved experimental sample.")
    ranks = [float(value) if value != "" else np.nan for value in example["training_percentile_rank"]]
    figure, axis = plt.subplots(figsize=(9.5, 6.2))
    labels = [FEATURE_LABELS[name] for name in example["feature_name"]]
    axis.axvspan(5, 95, color="#c6dbef", alpha=0.7, label="Training 5th–95th percentile")
    axis.scatter(ranks, range(len(ranks)), color="#a50f15", zorder=3, label="Highest-scoring pre-event day")
    axis.set_yticks(range(len(labels)))
    axis.set_yticklabels(labels)
    axis.set_xlim(-2, 104)
    axis.set_xlabel("Position in the company's 120-session training distribution")
    day = example.iloc[0]
    axis.set_title(f"{day.company} ({EXAMPLE_ID}), {day.trading_date}: feature context")
    axis.legend(frameon=True, framealpha=0.95, loc="upper left")
    flagged = "The saved model flagged this session." if day.day_flagged == "YES" else "The saved model did not flag this session."
    figure.text(
        0.01, 0.045,
        f"Caption: session {int(day.relative_session)} before Day 0. {flagged}",
        fontsize=8,
    )
    figure.text(
        0.01, 0.022,
        "The marker is the share of training sessions at or below the observed value. It is not a cause. Volume is unverified.",
        fontsize=8,
    )
    figure.text(0.01, 0.002, "Source: saved Exploratory Model 01 scores and daily features.", fontsize=8)
    figure.tight_layout(rect=(0, 0.14, 1, 1))
    figure.savefig(FIGURES / "figure_02_lxi_reit_feature_context.png", dpi=150)  # pyright: ignore[reportArgumentType]
    plt.close(figure)

    supplementary = agreement.iloc[2]
    figure, axis = plt.subplots(figsize=(9, 5.5))
    bars(
        axis, supplementary, "Price-only and price-and-volume Isolation Forest flags",
        ["Both", "Price-only only", "Price-and-volume only", "Neither"],
    )
    figure.text(0.01, 0.01, "Caption: same 177 events and the same saved flags. Adding unverified volume features is not a test of accuracy.\nSource: saved Exploratory Model 01 event summary.", fontsize=8)
    figure.tight_layout(rect=(0, 0.10, 1, 1))
    figure.savefig(FIGURES / "figure_03_price_only_versus_price_volume.png", dpi=150)  # pyright: ignore[reportArgumentType]
    plt.close(figure)


def write_report(table: pd.DataFrame, agreement: pd.DataFrame, context: pd.DataFrame, notes: list[str]) -> None:
    primary, price_welch, feature_set = agreement.itertuples(index=False)
    ready_n = int((table["market_adjusted_model_ready"] == "YES").sum())
    missing_n = int((table["market_adjusted_model_ready"] == "NO").sum())
    volume_flags = int((table["price_volume_if_event_flag"] == "YES").sum())
    price_flags = int((table["price_only_if_event_flag"] == "YES").sum())
    volume_context = context[context["model_variant"] == "PRICE_AND_VOLUME_PROXY"]
    flagged_days = int(volume_context.loc[volume_context["day_flagged"] == "YES", "candidate_id"].nunique())
    volume_counts = direction_counts(context, "PRICE_AND_VOLUME_PROXY", True)
    price_counts = direction_counts(context, "PRICE_ONLY", True)
    market_above = volume_counts.get("Market-adjusted return", 0)
    example_rows = {
        row.feature_name: row
        for row in volume_context[volume_context["candidate_id"] == EXAMPLE_ID].itertuples(index=False)
    }
    example = example_rows["daily_return"]
    absolute_return = example_rows["absolute_daily_return"]
    relative_volume = example_rows["relative_volume"]
    log_volume = example_rows["log1p_reported_volume"]
    high_low = example_rows["high_low_range"]
    volatility = example_rows["rolling_volatility"]
    flagged_word = "flagged" if example.day_flagged == "YES" else "did not flag"
    large_move = (
        absolute_return.outside_usual_training_range == "YES"
        and cell_float(absolute_return.observed_value) > cell_float(absolute_return.training_95th_percentile)
    )
    elevated_volume = (
        relative_volume.outside_usual_training_range == "YES"
        and cell_float(relative_volume.observed_value) > cell_float(relative_volume.training_95th_percentile)
    )
    narrative_supported = (
        large_move
        and elevated_volume
        and example.day_flagged == "YES"
        and cell_float(example.observed_value) > cell_float(example.training_95th_percentile)
        and log_volume.outside_usual_training_range == "YES"
        and cell_float(log_volume.observed_value) > cell_float(log_volume.training_95th_percentile)
        and high_low.outside_usual_training_range == "NO"
        and volatility.outside_usual_training_range == "NO"
    )
    if narrative_supported:
        supported_sentence = (
            "On these numbers, the session was a day of unusually large price movement and elevated "
            "provider-reported volume relative to this company's earlier trading history."
        )
    else:
        raise SystemExit(
            "The predetermined LXi REIT example does not support the planned feature sentence. "
            "The report was not given an unsupported description."
        )
    text = f"""# Core model comparison

This report interprets the existing exploratory run. It does not refit the models, change their settings, or add a new sample.

## 1. Purpose

The approved comparison is an Isolation Forest that uses price and provider-reported volume, set against a conventional one-sided Welch test of provider-reported volume. This note compares those two methods on the 177 events already modelled. The price-only Isolation Forest is a supplementary variant. It shows what changes when the volume features are left out. None of the counts below is a measure of accuracy, and none is evidence of insider dealing.

## 2. Experimental data

The 177 events are the cases marked for the price model in `exploratory_input_manifest.csv`. Each event uses verified Day 0. The Isolation Forest was trained on that company's own 120 sessions, from Day -150 to Day -31, and scored on Day -10 to Day -1. The saved settings are 200 trees, contamination 0.05 and random state 42. A session is flagged when the saved `anomaly_flag` is YES. An event is flagged when the saved `any_flag` is YES, meaning at least one of those ten sessions was flagged. The anomaly score is the negative of scikit-learn's decision function, so a higher score means more anomalous.

The Welch test compares mean provider volume on Day -10 to Day -1 with the mean on Day -30 to Day -11. The alternative is that the later mean is greater. The saved 0.05 threshold is unchanged. Every Welch row remains labelled `EXPLORATORY_UNVERIFIED_VOLUME_PROXY`.

The price features are daily return, absolute daily return, high-low range and 20-session rolling volatility. The main model adds relative provider volume, the log of one plus provider volume, and market-adjusted return. AIM events use FTSE AIM All-Share. Main Market and Specialist Fund Segment events use FTSE All-Share. {missing_n} of the 177 events still lack a complete training or evaluation index series and are reported as not ready for the main model rather than dropped quietly.

## 3. Main Isolation Forest versus Welch comparison

Of the {ready_n} market-ready events, the price-volume-market Isolation Forest flagged {volume_flags} and, on that same subset, the Welch test flagged {int((table.loc[table['market_adjusted_model_ready']=='YES','welch_threshold_flag']=='YES').sum())}.

| Outcome | Events | Share of {ready_n} |
| --- | ---: | ---: |
| Both flag | {primary.both_flag} | {cell_int(primary.both_flag) / ready_n * 100:.1f}% |
| Price-volume-market Isolation Forest only | {primary.first_method_only} | {cell_int(primary.first_method_only) / ready_n * 100:.1f}% |
| Welch only | {primary.second_method_only} | {cell_int(primary.second_method_only) / ready_n * 100:.1f}% |
| Neither | {primary.neither} | {cell_int(primary.neither) / ready_n * 100:.1f}% |
| Same yes-or-no decision | {primary.cases_agreeing} | {primary.percentage_agreement:.1f}% |

The two methods agree on {primary.percentage_agreement:.1f}% of the market-ready events. Most of that agreement is joint non-flags: {primary.neither} events are flagged by neither method, while only {primary.both_flag} are flagged by both. The Isolation Forest flags many events that the Welch test does not, and the Welch test flags a smaller set, including {primary.second_method_only} events that the forest does not flag. That difference is expected. The forest looks at price, volume and market-adjusted features on individual days. The Welch test asks only whether the ten-day mean provider volume is higher than the preceding twenty-day mean. Agreement is not evidence that either method is better, and a larger flag count is not better performance.

## 4. Supplementary price-only comparison

The price-only Isolation Forest flagged {price_flags} events.

Against the Welch test, the counts are {price_welch.both_flag} flagged by both, {price_welch.first_method_only} by the price-only forest only, {price_welch.second_method_only} by the Welch test only, and {price_welch.neither} by neither. The same-decision share is {price_welch.percentage_agreement:.1f}%.

Against the price-and-volume forest, {feature_set.both_flag} events are flagged by both variants, {feature_set.first_method_only} by the price-only model only, {feature_set.second_method_only} by the price-and-volume model only, and {feature_set.neither} by neither. The same-decision share is {feature_set.percentage_agreement:.1f}%. Adding the unverified volume features therefore changes the event flag in {cell_int(feature_set.first_method_only) + cell_int(feature_set.second_method_only)} cases. That change describes the effect of the feature set on these saved scores. It does not show which variant is more accurate.

## 5. Explainability

For every event, the highest saved anomaly score in Day -10 to Day -1 was taken from the existing score file. Where two sessions had the same score, the session closer to Day 0 was kept. The model was not applied again, and training days were not given new scores. Each feature on that day was compared with the same company's 120 training sessions. The usual training range is the 5th to the 95th percentile. A value outside that range is unusual relative to the company's own earlier history. It is not a SHAP value, a LIME weight, or proof that the feature caused the forest's decision.

The price-volume-market comparison produced {len(volume_context)} feature rows, one for each of seven features on each of {ready_n} market-ready days. The price-only comparison produced 177 days with the four price features. {flagged_days} of the {ready_n} highest-scoring price-volume-market days were themselves flagged.

On those {volume_counts['days']} flagged highest-scoring days, the value was above the company's training 95th percentile for absolute return in {volume_counts['Absolute daily return']} cases, for daily return in {volume_counts['Daily return']} cases, for the high-low range in {volume_counts['High-low range']} cases, for rolling volatility in {volume_counts['Rolling volatility']} cases, for relative provider volume in {volume_counts['Relative provider volume']} cases, for log provider volume in {volume_counts['Log provider volume']} cases, and for market-adjusted return in {market_above} cases. Large moves and high provider volume are therefore common on these days, but they are not present on every flagged day, and a high value does not by itself explain the score.

The predetermined example is LXi REIT, {EXAMPLE_ID}. It was fixed in the earlier exploratory run as the middle case in the sorted experimental list, and it was not chosen here because of its scores. Its highest price-and-volume score in the final ten sessions falls on {example.trading_date}, session {cell_int(example.relative_session)}. The saved model {flagged_word} that session. The daily return was {cell_float(example.observed_value):.1%}, compared with a training median of {cell_float(example.training_median):.1%} and a training 95th percentile of {cell_float(example.training_95th_percentile):.1%}. The absolute return, {cell_float(absolute_return.observed_value):.1%}, is above its training 95th percentile of {cell_float(absolute_return.training_95th_percentile):.1%}. Relative provider volume was {cell_float(relative_volume.observed_value):.2f}, above a training 95th percentile of {cell_float(relative_volume.training_95th_percentile):.2f}, and log provider volume was also above its training 95th percentile of {cell_float(log_volume.training_95th_percentile):.2f}. The high-low range was {cell_float(high_low.observed_value):.3f} and rolling volatility was {cell_float(volatility.observed_value):.3f}; both remained inside the training 5th–95th percentile range. {supported_sentence} That description does not identify which feature caused the forest's decision.

For the price-only variant, the highest-scoring day was flagged in {price_counts['days']} events. Absolute return was above the training 95th percentile on {price_counts['Absolute daily return']} of those flagged days, and the high-low range was above it on {price_counts['High-low range']}.

## 6. Limitations

Provider volume has not been shown to be the number of shares traded. The Welch results and the price-and-volume scores remain exploratory. They do not establish abnormal share-count trading, and they do not establish insider dealing or market misconduct.

The 177 events are a provisional subset of the London queue. Cases with incomplete windows, unresolved identity, or an unresolved price-scale break were not in this run. They have not been permanently excluded.

Market-adjusted return is included for {ready_n} events. {missing_n} AIM events still lack a complete Yahoo AIM All-Share series on their training or evaluation dates and remain reported as not ready.

A flag during the final ten sessions should still be read with the matched earlier-window comparison and the sensitivity checks.

## 7. What remains

The approved dissertation still requires:

- matched non-event evaluation, once the selection rule is confirmed;
- sensitivity checks of reasonable model or window assumptions;
- a decision on the market benchmark and on how provider volume is to be used;
- the Streamlit dashboard;
- the dissertation's results and discussion.

No new methodological choice is made here.

The approved design requires takeover windows to be compared with matched non-event periods for the same companies. `PROJECT_README.md` states that requirement, and it allows a broad FTSE benchmark, but it does not state which earlier dates are eligible, how far they must sit from Day 0, how long the control training window should be, or what happens if a company lacks a clean earlier window. The current Chapter 3 draft records the event design and says the final sample is not yet fixed. It does not give a non-event date rule. The folder `02_Takeover_Events/` likewise fixes Day 0 and the market-data protocol, not a placebo date. Those choices still need confirmation before any control window is built. No non-event result was produced in this task.
"""
    (OUT / "CORE_MODEL_COMPARISON_REPORT.md").write_text(text, encoding="utf-8")


def main() -> None:
    inputs = load_inputs()
    ids = experimental_ids(inputs["manifest"])
    if len(ids) != 177 or len(set(ids)) != 177:
        raise SystemExit(f"The saved experiment does not contain 177 unique modelled cases: {len(ids)}.")
    summary_ids = set(inputs["summary"].loc[inputs["summary"]["model_variant"] == "PRICE_ONLY", "candidate_id"])
    welch_ids = set(inputs["welch"]["candidate_id"])
    if summary_ids != set(ids) or welch_ids != set(ids):
        raise SystemExit("The summary, Welch file and manifest do not contain the same candidate IDs.")

    table = event_table(inputs, ids)
    ready = table[table["market_adjusted_model_ready"] == "YES"].copy()
    ready_ids = ready["candidate_id"].tolist()
    agreement = pd.DataFrame([
        agreement_row(
            "PRICE_AND_VOLUME_IF_VERSUS_WELCH",
            ready["price_volume_if_event_flag"],
            ready["welch_threshold_flag"],
            "Price-volume-market Isolation Forest",
            "Welch volume test",
        ),
        agreement_row(
            "PRICE_ONLY_IF_VERSUS_WELCH",
            table["price_only_if_event_flag"],
            table["welch_threshold_flag"],
            "Price-only Isolation Forest",
            "Welch volume test",
        ),
        agreement_row(
            "PRICE_ONLY_IF_VERSUS_PRICE_AND_VOLUME_IF",
            ready["price_only_if_event_flag"],
            ready["price_volume_if_event_flag"],
            "Price-only Isolation Forest",
            "Price-volume-market Isolation Forest",
        ),
    ])
    if cell_int(agreement.loc[0, "cases_compared"]) != len(ready_ids):
        raise SystemExit("Main comparison does not reconcile to the market-ready subset.")
    if cell_int(agreement.loc[1, "cases_compared"]) != 177:
        raise SystemExit("Price-only versus Welch does not reconcile to 177.")

    scores = inputs["scores"]
    if (pd.to_datetime(scores["trading_date"]) >= pd.to_datetime(scores["verified_day0"])).any():
        raise SystemExit("A saved score date is not before Day 0.")
    event_flags = table.set_index("candidate_id")
    contexts: list[pd.DataFrame] = []
    for variant, columns, flag_column, required_ids in (
        ("PRICE_AND_VOLUME_PROXY", PRICE_VOLUME_MARKET_FEATURES, "price_volume_if_event_flag", ready_ids),
        ("PRICE_ONLY", PRICE_FEATURES, "price_only_if_event_flag", ids),
    ):
        part = scores[scores["model_variant"] == variant].copy()
        if set(part["candidate_id"]) != set(required_ids) or part.groupby("candidate_id").size().ne(10).any():
            raise SystemExit(f"{variant} does not have ten saved scores for every required case.")
        chosen = highest_scored_day(part)
        chosen["event_flag"] = chosen["candidate_id"].map(event_flags[flag_column])
        contexts.append(feature_context(inputs["features"], chosen, columns))
    context = pd.concat(contexts, ignore_index=True)
    if context["observed_value"].eq("").any():
        raise SystemExit("A model feature was missing. It was not filled with zero.")
    if not (context.groupby(["candidate_id", "model_variant"]).size() == context.groupby(["candidate_id", "model_variant"])["feature_name"].nunique()).all():
        raise SystemExit("Feature context rows are duplicated.")

    OUT.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT / "three_method_event_comparison.csv", index=False)
    agreement.to_csv(OUT / "method_agreement_summary.csv", index=False)
    context.to_csv(OUT / "flagged_day_feature_context.csv", index=False)
    notes = example_notes(context)
    write_figures(agreement, context)
    write_report(table, agreement, context, notes)
    print("cases", len(table), "market_ready", len(ready_ids))
    print(agreement.to_string(index=False))
    print("context rows", len(context))
    print("example notes", notes)


if __name__ == "__main__":
    main()
