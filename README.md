# Masters Dissertation — Computing Artefact

**An Explainable Machine Learning Framework for Detecting Abnormal Stock-market Price and Trading-Volume Behaviour Before UK Takeover Announcements**

University of the West of Scotland — MSc project computing artefact for **Sova Kumari Kushwaha**.

This repository holds the Python analysis scripts, saved experimental outputs, Matplotlib figures, Streamlit dashboard and permitted supporting evidence that accompany the dissertation.

The work is **exploratory**. It compares an FCA-inspired Welch abnormal-volume test with company-specific Isolation Forest models on public UK takeover events. A model flag means a session looked statistically unusual relative to the company’s own earlier trading. **It does not prove insider dealing.**

Repository: https://github.com/sovakushwaha/Masters_Dissertation

---

## Project structure

All research material lives under `MSc_Project_Sova/`:

| Path | Contents |
| --- | --- |
| `02_Takeover_Events/` | Takeover Panel–derived event tables and screening registers |
| `03_Raw_Data/` | Preserved provider pages and raw retrieval artefacts |
| `04_Clean_Data/` | Cleaned LiveCharts series, quality audits, verified Day 0 registers |
| `05_Code/` | First-party Python research scripts |
| `06_Results/` | Saved Isolation Forest, Welch, comparison, earlier-window and sensitivity outputs |
| `07_Figures/` | Matplotlib figures used in the dissertation |
| `08_Dashboard/` | Local Streamlit explorer (`app.py`) |
| `09_Dissertation/Working_Drafts/Task74_Validation/` | Independent market-data validation notes and comparison tables |

---

## Core implementation scripts

| Script | Role |
| --- | --- |
| `05_Code/01_panel_candidates.py` … `07_audit_verification.py` | Panel extraction, linkage, screening and Day 0 verification |
| `05_Code/08_market_data_pilot.py` … `14_market_data_gaps.py` | LiveCharts retrieval and gap-fill |
| `05_Code/15_market_quality.py` | Market-data quality audit |
| `05_Code/16_event_windows.py` | Pre-Day-0 window readiness |
| `05_Code/17_anomaly_models.py` | Feature construction, Isolation Forest, Welch test |
| `05_Code/18_compare_results.py` | Method agreement summaries |
| `05_Code/21_control_feasibility.py`, `23_matched_controls.py` | Provisional earlier-window comparisons |
| `05_Code/26_sensitivity.py` | Training-length and contamination sensitivity |
| `05_Code/27_market_benchmarks.py`, `benchmark_utils.py` | FTSE All-Share / AIM All-Share benchmarks |
| `08_Dashboard/app.py` | Display of **saved** results only |

Dissertation Chapter 4 code figures were taken from the short script names above. A short traceability note is in `MSc_Project_Sova/05_Code/CODE_FIGURE_TRACEABILITY.md`.

---

## Saved headline results (do not re-interpret as accuracy)

From the saved comparison tables under `06_Results/`:

- **177** originally modelled events  
- **152** seven-feature benchmark-ready events (**25** AIM incomplete)  
- **76** seven-feature Isolation Forest flags on the 152-event sample  
- **77** six-feature flags on the same 152-event sample  
- **20** Welch flags on the original 177-event sample (**17** on the matched 152)  
- **126** provisional earlier-window pairs  
- Sensitivity and baseline counts are stored under `06_Results/Sensitivity_Analysis_01/`

These CSVs are the research record. Re-running scripts is not required to inspect the reported results.

---

## Streamlit dashboard

From the repository root (or any directory), with dependencies installed:

```bash
cd MSc_Project_Sova/08_Dashboard
streamlit run app.py
```

The page loads CSVs from `06_Results/` only. It does not refit models, rerun Welch tests or download market data. Headline metrics show denominators explicitly (177 modelled events; 76/152 Isolation Forest; 20/177 Welch). Further detail is in `MSc_Project_Sova/08_Dashboard/README.md`.

---

## Dependencies (known)

The implementation uses Python 3 with openpyxl, pandas, NumPy, SciPy, scikit-learn, Matplotlib and Streamlit (and yfinance where benchmark retrieval was attempted). Exact package versions at original modelling time were **not** recorded in the research scripts. A later environment inspection (29 November 2026) is documented with the Task 74 validation notes; those versions must not be treated as a historical lockfile for the modelling runs. Reproducibility of reported counts rests on the saved CSVs and fixed random state **42**.

No project `requirements.txt` lockfile was produced during the original modelling runs.

---

## Limitations (summary)

- LiveCharts **volume** is an unverified provider field (not confirmed as ordinary shares traded).  
- Price units and **corporate-action** adjustment remain unresolved.  
- **25** AIM events lack complete FTSE AIM All-Share coverage for the seven-feature model.  
- Earlier-window comparisons are **provisional** and historically overlapping.  
- There are **no verified misconduct labels**; flag totals are not detection accuracy.  
- Independent closing-price checks in Task 74 covered a limited LXi sample and do not validate the full 177-event dataset or pre-announcement modelling windows.

---

## Repository visibility

This GitHub repository may be **private**. Examiners need granted access from the account owner if the repository is not public.

---

## Academic use

Please cite the dissertation and this repository when reusing materials. Do not present the exploratory screens as an operational surveillance or insider-dealing detection system.
