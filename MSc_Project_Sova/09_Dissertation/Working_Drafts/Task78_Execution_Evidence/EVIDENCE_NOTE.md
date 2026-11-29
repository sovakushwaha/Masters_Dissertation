# Task 78 — Saved-results execution evidence

## Evidence type

Current read-only verification of saved research CSVs (not a retained historical model-training log).

No authentic original model-training terminal screenshot or dated model-run transcript was found in the project archives.

## Command

```text
cd '/Users/PankajKushwaha/Sova masters/MSc_Project_Sova/05_Code'
python3 verify_saved_results.py
```

Executable used: `/Library/Frameworks/Python.framework/Versions/3.14/bin/python3` (Python 3.14.0).

## Execution date

Sunday 29 November 2026 (local machine; terminal timestamp `Sun 29 Nov 2026 19:06:22 GMT`).

## Inputs read (read-only)

- `06_Results/Exploratory_Evaluation_02/three_method_event_comparison.csv`
- `06_Results/Exploratory_Model_01/isolation_forest_event_summary.csv`
- `06_Results/Exploratory_Model_01/welch_exploratory_results.csv`

## Derived counts verified

- Original modelled events: 177
- Market-benchmark-ready events: 152
- Benchmark-incomplete events: 25
- Seven-feature Isolation Forest flags: 76 of 152
- Welch flags on original sample: 20 of 177
- Welch flags on matched ready sample: 17 of 152

Exit status: 0 (`All required saved-result checks passed.`).

## Files in this folder

- `Figure_D1_saved_results_verification.png` — authentic Terminal.app window capture
- `terminal_verify_saved_results_raw.png` — unedited capture copy
- `verify_saved_results_transcript.txt` — plain-text transcript of the same verification
- `verify_saved_results_stdout.txt` — redirected stdout with exit marker
- `EVIDENCE_NOTE.md` — this note

Utility location: `05_Code/verify_saved_results.py` (read-only; does not write research outputs).

## What this establishes

Traceability: the saved CSVs exist, contain the expected columns, and yield the dissertation’s reported principal counts when read in the current local Python environment.

## What this does not establish

- Original modelling-time package versions (unknown; not inferred)
- Independent model accuracy or insider-dealing detection performance
- Reproduction of the original training run
