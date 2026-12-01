#!/usr/bin/env python3
"""Read-only verification of saved exploratory research outputs.

This utility checks that the principal saved CSV files exist, contain the
expected columns, and yield the dissertation's reported event counts. It does
not refit Isolation Forest, recalculate Welch tests, modify source data, or
reproduce the original modelling-time software environment.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
COMPARISON = ROOT / "06_Results" / "Exploratory_Evaluation_02" / "three_method_event_comparison.csv"
SUMMARY = ROOT / "06_Results" / "Exploratory_Model_01" / "isolation_forest_event_summary.csv"
WELCH = ROOT / "06_Results" / "Exploratory_Model_01" / "welch_exploratory_results.csv"

REQUIRED_COMPARISON = {
    "candidate_id",
    "market_adjusted_model_ready",
    "price_volume_if_event_flag",
    "welch_threshold_flag",
}
REQUIRED_SUMMARY = {"candidate_id", "model_variant", "any_flag"}
REQUIRED_WELCH = {"candidate_id", "one_sided_p_value"}


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    raise SystemExit(1)


def require_columns(frame: pd.DataFrame, required: set[str], label: str) -> None:
    missing = sorted(required - set(frame.columns))
    if missing:
        fail(f"{label} missing columns: {', '.join(missing)}")


def main() -> None:
    print("Saved-results verification (read-only)")
    print(f"Project root: {ROOT}")
    print("Mode: inspect existing CSVs only; no model refit; no file writes.")
    print()

    for path in (COMPARISON, SUMMARY, WELCH):
        if not path.is_file():
            fail(f"required file not found: {path.relative_to(ROOT)}")
        print(f"Found: {path.relative_to(ROOT)}")

    comparison = pd.read_csv(COMPARISON)
    summary = pd.read_csv(SUMMARY)
    welch = pd.read_csv(WELCH)

    require_columns(comparison, REQUIRED_COMPARISON, "three_method_event_comparison.csv")
    require_columns(summary, REQUIRED_SUMMARY, "isolation_forest_event_summary.csv")
    require_columns(welch, REQUIRED_WELCH, "welch_exploratory_results.csv")

    modelled = len(comparison)
    ready = int((comparison["market_adjusted_model_ready"] == "YES").sum())
    incomplete = modelled - ready
    seven_feature_flags = int((comparison["price_volume_if_event_flag"] == "YES").sum())
    welch_flags_177 = int((comparison["welch_threshold_flag"] == "YES").sum())
    ready_mask = comparison["market_adjusted_model_ready"] == "YES"
    welch_flags_152 = int(
        (
            (comparison.loc[ready_mask, "welch_threshold_flag"] == "YES")
        ).sum()
    )

    price_only_rows = int((summary["model_variant"] == "PRICE_ONLY").sum())
    seven_feature_rows = int((summary["model_variant"] == "PRICE_AND_VOLUME_PROXY").sum())
    welch_rows = len(welch)

    print()
    print("Derived counts from saved files:")
    print(f"  Original modelled events (comparison rows): {modelled}")
    print(f"  Market-benchmark-ready events: {ready}")
    print(f"  Benchmark-incomplete events: {incomplete}")
    print(f"  Seven-feature Isolation Forest flags: {seven_feature_flags} of {ready}")
    print(f"  Welch flags on original sample: {welch_flags_177} of {modelled}")
    print(f"  Welch flags on matched ready sample: {welch_flags_152} of {ready}")
    print(f"  Isolation Forest summary rows PRICE_ONLY: {price_only_rows}")
    print(f"  Isolation Forest summary rows PRICE_AND_VOLUME_PROXY: {seven_feature_rows}")
    print(f"  Welch result rows: {welch_rows}")

    expected = {
        "modelled": 177,
        "ready": 152,
        "incomplete": 25,
        "seven_feature_flags": 76,
        "welch_flags_177": 20,
        "welch_flags_152": 17,
        "price_only_rows": 177,
        "seven_feature_rows": 152,
        "welch_rows": 177,
    }
    actual = {
        "modelled": modelled,
        "ready": ready,
        "incomplete": incomplete,
        "seven_feature_flags": seven_feature_flags,
        "welch_flags_177": welch_flags_177,
        "welch_flags_152": welch_flags_152,
        "price_only_rows": price_only_rows,
        "seven_feature_rows": seven_feature_rows,
        "welch_rows": welch_rows,
    }

    mismatches = [name for name, value in expected.items() if actual[name] != value]
    if mismatches:
        for name in mismatches:
            print(f"Mismatch {name}: derived={actual[name]} expected={expected[name]}")
        fail("derived counts do not match the dissertation's reported values")

    print()
    print("All required saved-result checks passed.")
    print("Note: this verifies saved CSV consistency only.")
    print("It does not reproduce original modelling-time package versions")
    print("and does not establish model accuracy or insider-dealing detection.")
    raise SystemExit(0)


if __name__ == "__main__":
    main()
