# UK Takeover Anomaly Explorer

This is a local Streamlit page for a supervisor demonstration. It lets a student choose one of the modelled UK takeover events and see, in plain language, what the two approved methods found.

The page reads results that have already been calculated. It does not train a model, rerun a statistical test, or download market data.

## What the main page shows

The page opens on LXi REIT, the predetermined demonstration example. Any of the other modelled events can be selected.

1. **Select a takeover and view market behaviour.** Company, verified Day 0, ticker and market, then the saved closing-price and provider-reported volume charts.
2. **What did the two methods find?** The price-and-volume Isolation Forest beside the Welch volume test, and a plain statement of whether they agree.
3. **What made the selected day unusual?** The highest-scoring pre-announcement day, described from the saved features and compared with that company's usual training range.

A short glossary, the daily score chart, the price-only model, the full feature table, the 177-event comparison and the limitations are in expandable sections.

An anomaly flag means the saved model marked a session as unusual. It does not mean insider dealing.

Headline metrics show denominators explicitly: 177 original modelled events; 76 / 152 seven-feature Isolation Forest flags; and 20 / 177 Welch volume-test flags. Those totals must not be compared as if they shared the same sample.

## Results the dashboard reads

From `06_Results/Exploratory_Model_01/`:

- `exploratory_input_manifest.csv`
- `exploratory_daily_features.csv`
- `isolation_forest_daily_scores.csv`
- `isolation_forest_event_summary.csv`
- `welch_exploratory_results.csv`

From `06_Results/Exploratory_Evaluation_02/`:

- `three_method_event_comparison.csv`
- `method_agreement_summary.csv`
- `flagged_day_feature_context.csv`

The limitations note also reads these saved follow-up files. They are not used to redraw the company charts:

- `06_Results/Matched_Controls_Experiment_01/paired_event_control_comparison.csv`
- `06_Results/Matched_Controls_Experiment_01/control_window_overlap.csv`
- `06_Results/Sensitivity_Analysis_01/sensitivity_comparison_summary.csv`

The paths are resolved from the location of `app.py`, so the command can be started from the project folder. No absolute path is required.

## Requirements

The project environment already used for the analysis needs:

- Python 3
- Streamlit
- pandas
- matplotlib

No extra package is required when those are already installed. If one is missing, install it with:

```bash
python3 -m pip install streamlit pandas matplotlib
```

## Run it locally

From the project root, `MSc_Project_Sova`:

```bash
python3 -m streamlit run 08_Dashboard/app.py
```

Streamlit opens a local page in the browser, usually at `http://localhost:8501`. Leave the terminal window open while the dashboard is in use. Stop it with Control-C.

Do not deploy this page publicly. The historical price files are local research data, and the provider's redistribution terms have not been checked for public hosting.

## How to demonstrate an event

1. Open the local page. LXi REIT is selected already.
2. Read the warning and the three exploratory totals. They come from the saved comparison file.
3. Use the dropdown to choose another company if needed. The candidate ID keeps similar names distinct.
4. Look at the price and volume charts, then the two method cards.
5. Read the plain-English account of the highest-scoring day. If that day was not flagged, the page says so.
6. Open a technical section only if the supervisor asks for the score chart, the price-only model, or the full-sample counts.

## How to read the charts

The price chart uses the closing price stored for the experiment. The source does not confirm whether that price is in pounds or pence, so the axis does not assign a currency. The volume chart is labelled provider-reported volume because the provider's definition has not been verified.

Shaded regions distinguish the earlier history used to form the features, the 120-session training window, the 20-session Welch reference period and the final ten pre-announcement sessions. The dashed line is verified Day 0. The saved series stops before Day 0, so the page does not invent a Day 0 price.

On the score chart, a higher value means more anomalous. That is the orientation saved with the experiment. A cross marks a session the saved model flagged. The flag uses the original contamination setting. The page does not apply a new threshold.

In the explanation chart, the shaded band is the company's own training 5th to 95th percentile. A point outside that band was unusual relative to the earlier history. This is a description of the recorded features. It is not a SHAP value and it does not prove which feature produced the score.

## Current limitations

- The volume measure is unverified, so the Welch results and the volume-inclusive scores are exploratory.
- The modelled set is smaller than the original London queue. Cases without a usable series, or held for identity, window or suitability reasons, are not in the dropdown.
- Market-adjusted return is not shown because no market benchmark was added. The price unit and any historical price adjustment have not been confirmed.
- An earlier comparison of 157 provisional pairs, and two sensitivity checks, have been run and are summarised from the saved files in the limitations note. The earlier windows are not verified non-events, and their evaluation days overlap the takeover training window. A larger flag count does not mean better detection.
- There is no accuracy percentage, because the project has no verified insider-dealing labels. The page is not a regulatory detection tool.
- The highest-scoring day is the highest score among the ten saved pre-announcement sessions. The page does not score the training days again.
