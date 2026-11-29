# Chapter 4 code-figure traceability

Dissertation Figures 4.2–4.9 are rendered extracts from the research scripts in this folder.

## Baseline repository state

- Remote repository: `https://github.com/sovakushwaha/Masters_Dissertation`
- Pre-cleanup `origin/main` commit: `ec58d0c0d554bf1838dae337afc281af48d29cea`
- At that commit the same logic lived under longer script names (for example `17_run_exploratory_anomaly_models.py`). The short names below match the filenames shown in the dissertation figures.

## Figure → source mapping

| Figure | Script | Line range used in the figure | Anchor symbol |
| --- | --- | --- | --- |
| 4.2 | `04_candidate_screening.py` | 116–141 | `preliminary_screening_status` |
| 4.3 | `15_market_quality.py` | 843–859 | `OHLC_TOLERANCE` |
| 4.4 | `16_event_windows.py` | 213–237 | `WINDOW_COMPLETE` |
| 4.5 | `17_anomaly_models.py` | 450–483 | `relative_volume` |
| 4.6 | `17_anomaly_models.py` | 563–576 | `PRICE_AND_VOLUME_PROXY` |
| 4.7 | `17_anomaly_models.py` | 262–287 | `ttest_ind` |
| 4.8 | `17_anomaly_models.py` | 219–235 | `IsolationForest` |
| 4.9 | `18_compare_results.py` | 120–142 | `percentage_agreement` |

## Cleanup note

Repository cleanup removed a small number of redundant whole-line comments outside these extracts. After cleanup, the figure line ranges above still contain the listed anchor symbols, and the executable statements in those ranges were not altered. Dissertation figures were **not** regenerated in the cleanup task; any future re-screenshot should re-check line numbers against this table.
