"""Local dissertation dashboard for the saved exploratory takeover results.

The page reads the saved model and Welch outputs. It does not refit models,
rerun the Welch test, or download market data. The limitations note also
reads the saved earlier-window and sensitivity summaries.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "06_Results" / "Exploratory_Model_01"
EVAL_DIR = ROOT / "06_Results" / "Exploratory_Evaluation_02"

FOLLOW_UP_FILES = {
    "paired": ROOT / "06_Results" / "Matched_Controls_Experiment_01" / "paired_event_control_comparison.csv",
    "overlap": ROOT / "06_Results" / "Matched_Controls_Experiment_01" / "control_window_overlap.csv",
    "sensitivity": ROOT / "06_Results" / "Sensitivity_Analysis_01" / "sensitivity_comparison_summary.csv",
}

REQUIRED_FILES = {
    "manifest": MODEL_DIR / "exploratory_input_manifest.csv",
    "features": MODEL_DIR / "exploratory_daily_features.csv",
    "scores": MODEL_DIR / "isolation_forest_daily_scores.csv",
    "summary": MODEL_DIR / "isolation_forest_event_summary.csv",
    "welch": MODEL_DIR / "welch_exploratory_results.csv",
    "comparison": EVAL_DIR / "three_method_event_comparison.csv",
    "agreement": EVAL_DIR / "method_agreement_summary.csv",
    "context": EVAL_DIR / "flagged_day_feature_context.csv",
}

FEATURE_LABELS = {
    "daily_return": "Daily return",
    "absolute_daily_return": "Absolute return",
    "high_low_range": "High–low price range",
    "rolling_volatility": "Rolling volatility",
    "relative_volume": "Relative provider volume",
    "log1p_reported_volume": "Log provider volume",
    "market_adjusted_return": "Market-adjusted return",
}
PERCENT_FEATURES = {
    "daily_return",
    "absolute_daily_return",
    "high_low_range",
    "rolling_volatility",
    "market_adjusted_return",
}
PERIOD_COLOURS = {
    "LAG_CLOSE": "#f2f2f2",
    "WARMUP": "#f2f2f2",
    "TRAINING": "#d6e6f5",
    "REFERENCE": "#fde8c8",
    "EVENT": "#f6d2cb",
}
PERIOD_LABELS = {
    "LAG_CLOSE": "Earlier history",
    "WARMUP": "Earlier history",
    "TRAINING": "Training window",
    "REFERENCE": "Welch reference",
    "EVENT": "Final ten sessions",
}
VARIANT_LABELS = {
    "PRICE_AND_VOLUME_PROXY": "Price and volume",
    "PRICE_ONLY": "Price only",
}


def british_date(value) -> str:
    if pd.isna(value) or value == "":
        return "Not available"
    stamp = pd.to_datetime(value)
    return f"{stamp.day} {stamp.strftime('%B %Y')}"


def blank_to_missing(value):
    if pd.isna(value) or value == "":
        return None
    return value


def format_score(value) -> str:
    value = blank_to_missing(value)
    if value is None:
        return "Not available"
    return f"{float(value):.6f}"


def format_p_value(value) -> str:
    value = blank_to_missing(value)
    if value is None:
        return "Not available"
    number = float(value)
    if number < 0.0001:
        return f"{number:.2e}"
    return f"{number:.4f}"


def format_volume(value) -> str:
    value = blank_to_missing(value)
    if value is None:
        return "Not available"
    number = float(value)
    if abs(number - round(number)) < 1e-6:
        return f"{int(round(number)):,}"
    return f"{number:,.2f}".rstrip("0").rstrip(".")


def format_ratio(value) -> str:
    value = blank_to_missing(value)
    if value is None:
        return "Not available"
    return f"{float(value):.3f}"


def format_feature(name: str, value) -> str:
    value = blank_to_missing(value)
    if value is None:
        return "Not available"
    number = float(value)
    if name in PERCENT_FEATURES:
        return f"{number:.2%}"
    return f"{number:.3f}"


def yes_no(value) -> str:
    if value == "YES":
        return "Yes"
    if value == "NO":
        return "No"
    return "Not available"


def provider_from_source(source_file) -> str:
    if pd.isna(source_file) or source_file == "":
        return "Not recorded"
    text = str(source_file).lower()
    if "livecharts" in text:
        return "LiveCharts"
    if "stooq" in text:
        return "Stooq"
    return "Recorded in the saved source file"


@st.cache_data(show_spinner=False)
def load_tables() -> dict[str, pd.DataFrame]:
    tables = {name: pd.read_csv(path) for name, path in REQUIRED_FILES.items()}
    for name in ("features", "scores", "context"):
        tables[name]["trading_date"] = pd.to_datetime(tables[name]["trading_date"])
        tables[name]["verified_day0"] = pd.to_datetime(tables[name]["verified_day0"])
    tables["comparison"]["verified_day0"] = pd.to_datetime(tables["comparison"]["verified_day0"])
    tables["manifest"]["verified_day0"] = pd.to_datetime(tables["manifest"]["verified_day0"])
    return tables


def shade_periods(axis, frame: pd.DataFrame, labelled: bool) -> None:
    seen = set()
    for period, part in frame.groupby("period", sort=False):
        label = PERIOD_LABELS.get(period, str(period))
        show_label = labelled and label not in seen
        axis.axvspan(
            part["trading_date"].min(),
            part["trading_date"].max(),
            color=PERIOD_COLOURS.get(period, "#eeeeee"),
            label=label if show_label else None,
            zorder=0,
        )
        seen.add(label)


def price_volume_figure(frame: pd.DataFrame, company: str, candidate_id: str, day0, flagged_dates: set) -> plt.Figure:
    figure, axes = plt.subplots(2, 1, figsize=(10.5, 8.4), sharex=True)
    price_axis, volume_axis = axes
    shade_periods(price_axis, frame, labelled=True)
    shade_periods(volume_axis, frame, labelled=False)
    price_axis.plot(frame["trading_date"], frame["close"], color="#1a1a1a", linewidth=1.2, zorder=2)
    volume_axis.plot(frame["trading_date"], frame["reported_volume"], color="#1a1a1a", linewidth=1.2, zorder=2)
    flagged = frame[frame["trading_date"].isin(flagged_dates)]
    if not flagged.empty:
        price_axis.scatter(
            flagged["trading_date"], flagged["close"],
            marker="x", s=36, color="#9b1b30", zorder=3, label="Flagged session",
        )
        volume_axis.scatter(
            flagged["trading_date"], flagged["reported_volume"],
            marker="x", s=36, color="#9b1b30", zorder=3,
        )
    price_axis.axvline(day0, color="#333333", linestyle="--", linewidth=1, label="Verified Day 0")
    volume_axis.axvline(day0, color="#333333", linestyle="--", linewidth=1)
    for axis in axes:
        axis.spines["top"].set_visible(False)
        axis.spines["right"].set_visible(False)
        axis.grid(axis="y", color="#e6e6e6", linewidth=0.6)
        axis.margins(y=0.12)
    price_axis.set_title(company)
    price_axis.set_ylabel("Closing price\n(unit not confirmed)")
    volume_axis.set_ylabel("Provider-reported volume\n(unit unverified)")
    volume_axis.set_xlabel("Trading date")
    volume_axis.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    handles, labels = price_axis.get_legend_handles_labels()
    figure.legend(handles, labels, loc="lower center", bbox_to_anchor=(0.5, -0.02), ncol=3, frameon=False, fontsize=8)
    figure.tight_layout(rect=(0, 0.08, 1, 1))
    return figure


def score_figure(scores: pd.DataFrame) -> plt.Figure:
    figure, axis = plt.subplots(figsize=(10.5, 4.2))
    colours = {"PRICE_AND_VOLUME_PROXY": "#08306b", "PRICE_ONLY": "#d94801"}
    for variant, part in scores.groupby("model_variant", sort=False):
        part = part.sort_values("trading_date")
        colour = colours.get(variant, "#555555")
        label = VARIANT_LABELS.get(variant, variant)
        axis.plot(part["trading_date"], part["anomaly_score"], marker="o", color=colour, label=label, linewidth=1.4)
        flagged = part[part["anomaly_flag"] == "YES"]
        if not flagged.empty:
            axis.scatter(
                flagged["trading_date"], flagged["anomaly_score"],
                marker="x", s=70, color=colour, linewidths=1.6, zorder=3,
            )
    axis.set_title("Saved anomaly scores, Day −10 to Day −1")
    axis.set_ylabel("Anomaly score\n(higher means more anomalous)")
    axis.set_xlabel("Trading date")
    axis.xaxis.set_major_formatter(mdates.DateFormatter("%d %b %Y"))
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    axis.grid(axis="y", color="#e6e6e6", linewidth=0.6)
    axis.legend(frameon=False)
    figure.autofmt_xdate(rotation=0, ha="center")
    figure.tight_layout()
    return figure


def context_figure(context: pd.DataFrame) -> plt.Figure:
    figure, axis = plt.subplots(figsize=(8.5, 4.4))
    ordered = context.copy()
    ordered["label"] = ordered["feature_name"].map(FEATURE_LABELS).fillna(ordered["feature_name"])
    ranks = pd.to_numeric(ordered["training_percentile_rank"], errors="coerce")
    colours = ["#9b1b30" if flag == "YES" else "#24558c" for flag in ordered["outside_usual_training_range"]]
    axis.axvspan(5, 95, color="#d6e6f5", label="Training 5th–95th percentile")
    axis.scatter(ranks, range(len(ordered)), color=colours, zorder=3, label="Observed value")
    axis.set_yticks(range(len(ordered)))
    axis.set_yticklabels(ordered["label"])
    axis.set_xlim(-2, 104)
    axis.set_xlabel("Position in the 120-session training distribution")
    axis.set_title("Observed features against the earlier training range")
    axis.legend(frameon=True, framealpha=0.95, loc="upper left")
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    figure.tight_layout()
    return figure


def feature_table(context: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for row in context.itertuples(index=False):
        rows.append({
            "Feature": FEATURE_LABELS.get(row.feature_name, row.feature_name),
            "Observed value": format_feature(row.feature_name, row.observed_value),
            "Training median": format_feature(row.feature_name, row.training_median),
            "Training 5th percentile": format_feature(row.feature_name, row.training_5th_percentile),
            "Training 95th percentile": format_feature(row.feature_name, row.training_95th_percentile),
            "Outside usual training range": yes_no(row.outside_usual_training_range),
        })
    return pd.DataFrame(rows).set_index("Feature")


def variant_summary(summary: pd.DataFrame, candidate_id: str, variant: str) -> pd.Series | None:
    part = summary[(summary["candidate_id"] == candidate_id) & (summary["model_variant"] == variant)]
    if part.empty:
        return None
    return part.iloc[0]


READABLE_FEATURES = [
    "daily_return",
    "absolute_daily_return",
    "high_low_range",
    "rolling_volatility",
    "relative_volume",
    "market_adjusted_return",
]
DEFAULT_EVENT = "CAND0285"


def usual_range_text(name: str, row) -> str:
    low = format_feature(name, row.training_5th_percentile)
    high = format_feature(name, row.training_95th_percentile)
    if low == "Not available" or high == "Not available":
        return "Not available"
    return f"{low} to {high}"


def compact_feature_table(context: pd.DataFrame) -> pd.DataFrame:
    rows = []
    indexed = context.set_index("feature_name")
    for name in READABLE_FEATURES:
        if name not in indexed.index:
            continue
        row = indexed.loc[name]
        rows.append({
            "Feature": FEATURE_LABELS[name],
            "Observed value": format_feature(name, row.observed_value),
            "Usual historical range": usual_range_text(name, row),
            "Outside usual range": yes_no(row.outside_usual_training_range),
        })
    return pd.DataFrame(rows).set_index("Feature")


def plain_feature_sentences(context: pd.DataFrame) -> list[str]:
    indexed = context.set_index("feature_name")
    sentences = []
    for name in READABLE_FEATURES:
        if name not in indexed.index:
            continue
        row = indexed.loc[name]
        if row.outside_usual_training_range != "YES" or blank_to_missing(row.observed_value) is None:
            continue
        observed = float(row.observed_value)
        label = FEATURE_LABELS[name]
        observed_text = format_feature(name, observed)
        if blank_to_missing(row.training_95th_percentile) is not None and observed > float(row.training_95th_percentile):
            upper = format_feature(name, row.training_95th_percentile)
            sentences.append(f"{label} was {observed_text}, above the usual upper value of {upper}.")
        elif blank_to_missing(row.training_5th_percentile) is not None and observed < float(row.training_5th_percentile):
            lower = format_feature(name, row.training_5th_percentile)
            sentences.append(f"{label} was {observed_text}, below the usual lower value of {lower}.")
    return sentences


def render_glossary() -> None:
    with st.expander("What do these terms mean?"):
        st.markdown(
            """
**Day 0.** The first trading day on which the verified public takeover disclosure could affect trading. It is not the later completion date.

**Isolation Forest.** A machine-learning method that asks whether a trading day looks unusual compared with the same company's earlier price and provider-reported volume. It does not use examples of known insider dealing.

**Welch test.** A statistical comparison of average provider-reported volume in the final ten sessions with the average in the preceding twenty sessions. It asks whether the later average is higher.

**Anomaly score.** A saved score from the Isolation Forest. A higher score means the day looks more unusual. The flag is the model's saved yes-or-no label.

**p-value.** A measure of how readily the observed volume increase could arise when the later average is not truly higher. A saved result below 0.05 crosses the exploratory threshold. A larger p-value does not prove that volume was unchanged.

**Daily return.** The change in the closing price divided by the previous closing price.

**Relative volume.** That day's provider-reported volume divided by the average of the previous twenty sessions.

**Training period.** The company's own 120 earlier sessions, from Day −150 to Day −31, used as its picture of usual trading.

**Event window.** The final ten trading sessions before Day 0, from Day −10 to Day −1.
            """
        )


def render_overview(comparison: pd.DataFrame) -> tuple[int, int, int]:
    modelled = len(comparison)
    ready = (
        int((comparison["market_adjusted_model_ready"] == "YES").sum())
        if "market_adjusted_model_ready" in comparison.columns
        else modelled
    )
    forest_flags = int((comparison["price_volume_if_event_flag"] == "YES").sum())
    welch_flags = int((comparison["welch_threshold_flag"] == "YES").sum())
    price_only_flags = int((comparison["price_only_if_event_flag"] == "YES").sum())
    first, second, third = st.columns(3)
    first.metric(
        "Original modelled events",
        f"{modelled:,}",
        help=(
            f"All events in the saved exploratory comparison file. "
            f"{ready:,} of these have a complete market-adjusted seven-feature fit."
        ),
    )
    second.metric(
        "Seven-feature Isolation Forest",
        f"{forest_flags:,} / {ready:,} events",
        help=(
            "Events in which the seven-feature price-volume-market Isolation Forest flagged "
            "at least one of the final ten sessions. Denominator is the 152 benchmark-ready events."
        ),
    )
    third.metric(
        "Welch volume test",
        f"{welch_flags:,} / {modelled:,} events",
        help=(
            "Events whose saved one-sided Welch p-value is below 0.05. "
            "Denominator is the original 177 modelled events."
        ),
    )
    st.caption(
        "Exploratory counts from the saved results. The Isolation Forest and Welch headline "
        "totals use different sample denominators (152 benchmark-ready vs 177 original modelled) "
        "and must not be compared as if they shared the same sample. These figures are not "
        "accuracy measures and are not evidence of market abuse."
    )
    return forest_flags, welch_flags, price_only_flags


def render_methods(tables: dict[str, pd.DataFrame], candidate_id: str) -> None:
    st.header("2. What did the two methods find?")
    summary = tables["summary"]
    welch = tables["welch"]
    context = tables["context"]
    forest = variant_summary(summary, candidate_id, "PRICE_AND_VOLUME_PROXY")
    volume_context = context[
        (context["candidate_id"] == candidate_id)
        & (context["model_variant"] == "PRICE_AND_VOLUME_PROXY")
    ]
    highest_date = volume_context["trading_date"].iloc[0] if not volume_context.empty else None
    welch_row = welch[welch["candidate_id"] == candidate_id]

    left, right = st.columns(2)
    with left:
        with st.container(border=True):
            st.subheader("Isolation Forest — Machine learning")
            st.caption(
                "Isolation Forest checks whether a trading day looks unusual compared with "
                "the company's earlier price-and-volume behaviour."
            )
            if forest is None:
                st.write(
                    "Not available in the saved results. "
                    "This usually means the matched market-index series was incomplete on a training or evaluation day."
                )
                forest_yes = None
            else:
                forest_yes = forest["any_flag"] == "YES"
                st.markdown(f"**{'Anomaly flagged' if forest_yes else 'No anomaly flagged'}**")
                count = blank_to_missing(forest["n_flagged_sessions"])
                st.write(f"Flagged sessions: {'Not available' if count is None else int(count)} of 10")
                st.write(f"Highest anomaly score: {format_score(forest['max_anomaly_score'])}")
                st.write(f"Highest-scoring session: {british_date(highest_date)}")
    with right:
        with st.container(border=True):
            st.subheader("Welch test — Statistical method")
            st.caption(
                "The Welch test checks whether average reported volume increased during "
                "the final ten sessions compared with the preceding twenty sessions."
            )
            if welch_row.empty:
                st.write("Not available in the saved results.")
                welch_yes = None
            else:
                item = welch_row.iloc[0]
                welch_yes = item["above_threshold"] == "YES"
                if welch_yes:
                    st.markdown("**Volume increase statistically significant under the test**")
                elif item["above_threshold"] == "NO":
                    st.markdown("**No statistically significant increase**")
                else:
                    st.markdown("**Welch result not available**")
                    welch_yes = None
                st.write(f"One-sided p-value: {format_p_value(item['one_sided_p_value'])}")
                st.write(f"Reference-period mean volume: {format_volume(item['mean_reference_volume'])}")
                st.write(f"Final ten-day mean volume: {format_volume(item['mean_event_volume'])}")
                st.write(f"Volume ratio: {format_ratio(item['event_reference_mean_ratio'])}")
                st.caption(
                    "A p-value above 0.05 means this test did not find a statistically significant increase. "
                    "It does not prove that volume was unchanged."
                )

    if forest_yes is None or welch_yes is None:
        st.info("The agreement between the two methods cannot be stated because a saved result is missing.")
    elif forest_yes and welch_yes:
        st.info("The two methods agree for this company: both flag the event.")
    elif not forest_yes and not welch_yes:
        st.info("The two methods agree for this company: neither flags the event.")
    elif forest_yes and not welch_yes:
        st.info(
            "The two methods disagree. Isolation Forest flagged an anomaly. "
            "The Welch test did not find a statistically significant volume increase."
        )
    else:
        st.info(
            "The two methods disagree. The Welch test found a statistically significant volume increase. "
            "Isolation Forest did not flag an anomaly."
        )

    if forest is not None and highest_date is not None and not volume_context.empty:
        if abs(float(volume_context["anomaly_score"].iloc[0]) - float(forest["max_anomaly_score"])) > 1e-8:
            st.warning(
                "The saved highest score and the explanation file do not match for this event. "
                "Both saved values are shown. Neither was recalculated."
            )


def render_explanation(context: pd.DataFrame, candidate_id: str) -> None:
    st.header("3. What made the selected day unusual?")
    selected = context[
        (context["candidate_id"] == candidate_id)
        & (context["model_variant"] == "PRICE_AND_VOLUME_PROXY")
    ].copy()
    if selected.empty:
        st.info("No saved feature explanation is available for this event.")
        return
    day = selected.iloc[0]
    flagged = day["day_flagged"] == "YES"
    st.subheader(f"{british_date(day['trading_date'])}")
    if flagged:
        st.write(
            f"This was the highest-scoring day in the ten sessions before Day 0, "
            f"and the saved model classified it as an anomaly. Score: {format_score(day['anomaly_score'])}."
        )
    else:
        st.write(
            "This was the highest-scoring day in the ten-day period, "
            "but the model did not classify it as an anomaly."
        )
    sentences = plain_feature_sentences(selected)
    if sentences:
        st.write(" ".join(sentences))
        st.caption(
            "These sentences describe the recorded features relative to the company's earlier trading. "
            "They do not show which feature caused the score."
        )
    elif flagged:
        st.write("None of the main displayed features sits outside this company's usual training range.")
    st.table(compact_feature_table(selected))
    st.caption("The usual range is the company's own training 5th to 95th percentile. A value outside that range is unusual for this company. It is not, by itself, an anomaly flag.")


def _saved_count(frame: pd.DataFrame, population: str, scenario: str, column: str) -> int | None:
    row = frame[(frame["population"] == population) & (frame["scenario"] == scenario)]
    if row.empty or column not in row.columns or pd.isna(row.iloc[0][column]):
        return None
    return int(float(row.iloc[0][column]))


def follow_up_lines() -> list[str]:
    """Short status from the saved later checks. Nothing is refitted."""
    missing = [path.name for path in FOLLOW_UP_FILES.values() if not path.is_file()]
    if missing:
        return [
            "The saved earlier-window or sensitivity files are not in the expected folders, "
            "so those checks are not summarised here."
        ]
    try:
        paired = pd.read_csv(FOLLOW_UP_FILES["paired"])
        overlap = pd.read_csv(FOLLOW_UP_FILES["overlap"])
        sensitivity = pd.read_csv(FOLLOW_UP_FILES["sensitivity"])
        pairs = len(paired)
        forest_takeover = int((paired["event_price_volume_flag"] == "YES").sum())
        forest_earlier = int((paired["control_price_volume_flag"] == "YES").sum())
        welch_takeover = int((paired["event_welch_flag"] == "YES").sum())
        welch_earlier = int((paired["control_welch_flag"] == "YES").sum())
        blocks_overlap = set(overlap["fully_non_overlapping_blocks"].astype(str)) == {"NO"}
        baseline = _saved_count(sensitivity, "TAKEOVER_177", "BASELINE", "n_events_flagged")
        training_100 = _saved_count(sensitivity, "TAKEOVER_177", "TRAINING_100", "n_events_flagged")
        contamination = _saved_count(sensitivity, "TAKEOVER_177", "CONTAMINATION_0_10", "n_events_flagged")
        paired_loose = sensitivity[
            (sensitivity["row_type"] == "PAIRED_157") & (sensitivity["scenario"] == "CONTAMINATION_0_10")
        ]
    except (KeyError, ValueError, TypeError):
        return [
            "The saved earlier-window or sensitivity files could not be read in the expected form, "
            "so those checks are not summarised here."
        ]
    overlap_text = (
        "None of the saved pairs has two fully separate blocks: the earlier evaluation days sit inside the takeover training window."
        if blocks_overlap
        else "Read the saved overlap file before treating the earlier windows as separate."
    )
    lines = [
        (
            f"An earlier historical comparison has been run for {pairs:,} provisional pairs. "
            f"The price-and-volume forest flagged {forest_takeover:,} takeover windows and {forest_earlier:,} earlier windows. "
            f"The Welch test flagged {welch_takeover:,} and {welch_earlier:,}. "
            "These earlier windows are the same company's past. They are not verified non-events. "
            f"{overlap_text}"
        )
    ]
    if None not in (baseline, training_100, contamination) and not paired_loose.empty:
        loose_takeover = int(float(paired_loose.iloc[0]["takeover_flagged"]))
        loose_earlier = int(float(paired_loose.iloc[0]["earlier_flagged"]))
        lines.append(
            "Two sensitivity checks have also been saved. "
            f"Shortening training from 120 to 100 sessions changed the 177-event forest count from {baseline:,} to {training_100:,}. "
            f"Raising contamination from 0.05 to 0.10 changed it from {baseline:,} to {contamination:,}, "
            f"and on the paired cases that looser setting flagged {loose_takeover:,} takeover windows and {loose_earlier:,} earlier windows. "
            "The result depends on the setting that was tested. A larger number of flags does not mean better detection."
        )
    return lines


def render_technical(tables: dict[str, pd.DataFrame], candidate_id: str, day0, price_only_flags: int, queue_count: int, modelled: int) -> None:
    st.header("Technical details")
    scores = tables["scores"]
    context = tables["context"]
    summary = tables["summary"]
    agreement = tables["agreement"]

    with st.expander("Daily Isolation Forest scores"):
        event_scores = scores[
            (scores["candidate_id"] == candidate_id)
            & (scores["relative_session"] < 0)
            & (scores["trading_date"] < day0)
        ]
        if event_scores.empty:
            st.write("No saved daily scores are available.")
        else:
            figure = score_figure(event_scores)
            st.pyplot(figure)
            plt.close(figure)
            st.caption(
                "Crosses mark sessions the saved model flagged. "
                f"Score orientation: {event_scores['score_orientation'].iloc[0]}. "
                f"Score definition: {event_scores['score_definition'].iloc[0]}. "
                "The model was not refitted."
            )

    with st.expander("Price-only Isolation Forest"):
        st.caption(
            f"This supplementary variant omits volume. It flagged {price_only_flags:,} of the "
            f"{modelled:,} modelled events. It is not the main comparison."
        )
        price_only = variant_summary(summary, candidate_id, "PRICE_ONLY")
        price_context = context[
            (context["candidate_id"] == candidate_id) & (context["model_variant"] == "PRICE_ONLY")
        ]
        if price_only is None:
            st.write("Not available.")
        else:
            price_date = price_context["trading_date"].iloc[0] if not price_context.empty else None
            flagged = price_only["any_flag"] == "YES"
            st.write("Anomaly flagged." if flagged else "No anomaly flagged.")
            count = blank_to_missing(price_only["n_flagged_sessions"])
            st.write(f"Flagged sessions: {'Not available' if count is None else int(count)} of 10")
            st.write(f"Highest anomaly score: {format_score(price_only['max_anomaly_score'])}")
            st.write(f"Highest-scoring session: {british_date(price_date)}")
        if not price_context.empty:
            st.table(feature_table(price_context))

    with st.expander("Full feature comparison"):
        selected = context[
            (context["candidate_id"] == candidate_id)
            & (context["model_variant"] == "PRICE_AND_VOLUME_PROXY")
        ]
        if selected.empty:
            st.write("Not available.")
        else:
            st.table(feature_table(selected))
            if pd.to_numeric(selected["training_percentile_rank"], errors="coerce").notna().any():
                figure = context_figure(selected)
                st.pyplot(figure)
                plt.close(figure)
            st.caption(
                "The chart places each saved feature in the company's 120-session training distribution. "
                "It is a description, not a measure of which feature caused the score."
            )

    with st.expander("Results across all modelled events"):
        primary = agreement[agreement["comparison"] == "PRICE_AND_VOLUME_IF_VERSUS_WELCH"]
        if primary.empty:
            st.write("The saved comparison is not available.")
        else:
            row = primary.iloc[0]
            display = pd.DataFrame({
                "Outcome": ["Both methods flagged", "Isolation Forest only", "Welch only", "Neither"],
                "Reported events": [
                    int(row["both_flag"]),
                    int(row["first_method_only"]),
                    int(row["second_method_only"]),
                    int(row["neither"]),
                ],
            })
            st.dataframe(display, hide_index=True, width="content")
            st.caption(
                f"{int(row['cases_compared'])} events compared. "
                f"The methods made the same yes-or-no decision in {int(row['cases_agreeing'])} events "
                f"({float(row['percentage_agreement']):.1f}%). "
                "That percentage is not accuracy. The methods look at different aspects of trading, "
                "so disagreement does not show that either one is better."
            )
        price_welch = agreement[agreement["comparison"] == "PRICE_ONLY_IF_VERSUS_WELCH"]
        feature_set = agreement[agreement["comparison"] == "PRICE_ONLY_IF_VERSUS_PRICE_AND_VOLUME_IF"]
        if not price_welch.empty and not feature_set.empty:
            st.caption(
                "Supplementary price-only counts are stored in the same saved summary: "
                f"{int(price_welch.iloc[0]['both_flag'])} events were flagged by both the price-only model and the Welch test, "
                f"and {int(feature_set.iloc[0]['cases_agreeing'])} events received the same flag from the two Isolation Forest variants."
            )

    with st.expander("Limitations"):
        bullets = [
            "Isolation Forest marks a session as statistically unusual. The Welch test checks whether average provider-reported volume rose. A flag is not insider dealing, and a larger number of flags does not mean better detection.",
            "Provider-reported volume has not been verified as shares traded. The price unit and any historical price adjustment have not been confirmed.",
            "Market-adjusted return uses FTSE All-Share for Main Market events and FTSE AIM All-Share for AIM events. Some AIM events still lack a complete Yahoo AIM index series on their training or evaluation dates and are reported as not ready for the seven-feature forest.",
            f"{modelled:,} events were modelled. The manifest contains {queue_count:,} queue cases. The final sample is not yet locked.",
            *follow_up_lines(),
            "This page is an exploratory display of saved results. It is not a regulatory insider-dealing tool.",
        ]
        st.markdown("\n".join(f"- {item}" for item in bullets))


def render_identity_and_charts(event, manifest_row, features, source_file, flagged_dates) -> None:
    st.header("1. Select a takeover and view market behaviour")
    left, right = st.columns(2)
    left.write(f"**Company:** {event['company']}")
    left.write(f"**Verified Day 0:** {british_date(event['verified_day0'])}")
    if manifest_row is None:
        right.write("**Historical ticker:** Not available")
        right.write("**Market:** Not available")
    else:
        ticker = blank_to_missing(manifest_row["historical_tidm"])
        market = blank_to_missing(manifest_row["market"])
        right.write(f"**Historical ticker:** {ticker if ticker is not None else 'Not recorded'}")
        right.write(f"**Market:** {market if market is not None else 'Not recorded'}")
    st.caption(f"Candidate ID {event['candidate_id']}. Data provider: {provider_from_source(source_file)}.")
    day0 = pd.to_datetime(event["verified_day0"])
    pre_event = features[features["trading_date"] < day0].sort_values("trading_date")
    if pre_event.empty or pre_event["close"].isna().all():
        st.info("No saved pre-announcement price series is available for this event.")
        return
    figure = price_volume_figure(pre_event, event["company"], event["candidate_id"], day0, flagged_dates)
    st.pyplot(figure)
    plt.close(figure)
    st.caption(
        "Blue shading is the 120-session training window, amber is the 20-session volume reference, "
        "and red is the final ten sessions. The dashed line is verified Day 0. No Day 0 price is plotted. "
        "Crosses, where shown, are sessions flagged by the price-and-volume model. "
        "The price unit is not confirmed. Volume is provider-reported and its unit is unverified."
    )



def main() -> None:
    st.set_page_config(page_title="UK Takeover Anomaly Explorer", layout="wide")
    st.markdown(
        """
        <style>
        .block-container {max-width: 980px; padding-top: 1.2rem;}
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.title("UK Takeover Anomaly Explorer")
    st.markdown("Explore unusual share-price and reported trading-volume behaviour before UK takeover announcements.")
    st.caption("Exploratory results. This is not the final dissertation sample.")
    st.warning(
        "These are exploratory statistical anomalies, not evidence of insider dealing. "
        "The provider-reported volume measure has not been independently verified."
    )

    missing = [str(path.relative_to(ROOT)) for path in REQUIRED_FILES.values() if not path.is_file()]
    if missing:
        st.error("The dashboard cannot find these saved result files:")
        for item in missing:
            st.write(item)
        st.stop()

    tables = load_tables()
    comparison = tables["comparison"].sort_values(["company", "candidate_id"]).reset_index(drop=True)
    if comparison.empty:
        st.error("The saved comparison file contains no takeover events.")
        st.stop()

    render_glossary()
    _, _, price_only_flags = render_overview(comparison)

    labels = {
        row.candidate_id: f"{row.company} — {row.candidate_id}"
        for row in comparison.itertuples(index=False)
    }
    options = list(labels)
    default_index = options.index(DEFAULT_EVENT) if DEFAULT_EVENT in options else 0
    selected_id = st.selectbox(
        "Takeover event",
        options=options,
        index=default_index,
        format_func=lambda candidate_id: labels[candidate_id],
        help="The candidate ID keeps separate takeover episodes distinct when company names are similar.",
    )
    event = comparison.loc[comparison["candidate_id"] == selected_id].iloc[0]
    manifest_match = tables["manifest"][tables["manifest"]["candidate_id"] == selected_id]
    manifest_row = None if manifest_match.empty else manifest_match.iloc[0]
    features = tables["features"][tables["features"]["candidate_id"] == selected_id].copy()
    source_file = features["source_file"].dropna().iloc[0] if features["source_file"].notna().any() else None
    day0 = pd.to_datetime(event["verified_day0"])
    flagged_dates = set(tables["scores"].loc[
        (tables["scores"]["candidate_id"] == selected_id)
        & (tables["scores"]["model_variant"] == "PRICE_AND_VOLUME_PROXY")
        & (tables["scores"]["anomaly_flag"] == "YES")
        & (tables["scores"]["trading_date"] < day0),
        "trading_date",
    ])
    render_identity_and_charts(event, manifest_row, features, source_file, flagged_dates)
    render_methods(tables, selected_id)
    render_explanation(tables["context"], selected_id)
    render_technical(
        tables,
        selected_id,
        day0,
        price_only_flags,
        len(tables["manifest"]),
        len(comparison),
    )


if __name__ == "__main__":
    main()
