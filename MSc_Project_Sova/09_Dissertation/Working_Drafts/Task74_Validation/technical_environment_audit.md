# Technical environment audit — Task 74

Retrieval / inspection date: **2026-11-29**.

This note distinguishes contemporaneous research evidence from the machine state inspected during Task 74. No research pipeline was re-run solely to recreate package versions.

## A. Original research environment — verified from contemporaneous records

Evidence sources inspected:

- Dissertation section 4.1 (*Development environment and architecture*) in `Sova_Dissertation.docx`.
- `06_Results/Exploratory_Model_01/EXPLORATORY_MODEL_01_REPORT.md` (Isolation Forest settings / scikit-learn decision-function score orientation).
- `04_Clean_Data/Market_Data/Gap_Fill/COVERAGE_NOTES.md` (free-source attempts: LiveCharts, Stooq bulk, Yahoo/yfinance; dated 2026-11-09).
- `04_Clean_Data/Market_Data/PILOT_03_STOOQ_AUDIT.md` (Stooq captcha / API-key barrier; 9 November 2026).
- Gap-fill artefacts under `04_Clean_Data/Market_Data/Gap_Fill/` (including `gap_fill_retrieval_log.txt`).
- Local Stooq bulk archive `/Users/PankajKushwaha/d_uk_txt.zip` (filesystem mtime 2026-11-09).

### What can be verified historically

| Item | Evidence |
| --- | --- |
| Language | Python 3 scripts under `05_Code/` (section 4.1) |
| Execution mode | Local desktop editor; local Streamlit browser; not publicly deployed (section 4.1) |
| Core libraries named in section 4.1 | openpyxl, pandas, NumPy, SciPy, scikit-learn, Matplotlib, Streamlit |
| Model settings preserved in outputs | Isolation Forest 200 trees, contamination 0.05, random state 42; score = -decision_function (Exploratory Model 01 report) |
| Market-data free sources attempted | LiveCharts; Stooq bulk/`d_uk_txt.zip`; Yahoo Finance / yfinance (Coverage notes, 9 Nov 2026) |
| Stooq live CSV | Captcha / API key required; Pilot 03 failed without key (9 Nov 2026) |

### What cannot be verified historically

| Item | Status |
| --- | --- |
| Exact Python patch version used for modelling runs | **Not recorded** in scripts or section 4.1 |
| Exact package versions (pandas / scikit-learn / ...) at modelling time | **Not recorded**; section 4.1 states package versions and machine hardware are not recorded inside the research scripts |
| Exact macOS build / chip / RAM at modelling time | **Not recorded** |
| One frozen requirements/lockfile for the modelling runs | **Not found** in the repository |

Reproducibility, as stated in section 4.1, rests on saved CSVs, fixed random state 42, and script logic rather than a pinned environment lockfile.

## B. Current environment — inspected during Task 74

| Item | Value |
| --- | --- |
| Inspection date | 2026-11-29 |
| Python | 3.14.0 (`/Library/Frameworks/Python.framework/Versions/3.14/bin/python3`) |
| Platform | macOS-27.2.1-arm64-arm-64bit-Mach-O |
| Architecture | arm64 |
| Processor | Apple M1 |
| RAM | 16.0 GiB |
| macOS (sw_vers) | ProductName:		macOS; ProductVersion:		27.2.1; BuildVersion:		26B131 |
| numpy | 2.4.4 |
| pandas | 3.0.3 |
| scikit-learn | 1.8.0 |
| scipy | 1.17.1 |
| matplotlib | 3.10.8 |
| yfinance | 1.8.0 |
| streamlit | 1.57.0 |
| openpyxl | 3.1.5 |

### Dependency / environment files

- No project `requirements.txt`, `environment.yml`, `Pipfile`, or `pyproject.toml` was found under `MSc_Project_Sova/`.
- Contemporaneous process notes above remain the primary historical environment evidence.

### Saved execution-related logs (examples)

- `06_Results/Exploratory_Model_01/EXPLORATORY_MODEL_01_REPORT.md`
- `04_Clean_Data/Market_Data/Gap_Fill/COVERAGE_NOTES.md`
- `04_Clean_Data/Market_Data/PILOT_03_STOOQ_AUDIT.md`
- `04_Clean_Data/Market_Data/Gap_Fill/gap_fill_retrieval_log.txt`

## C. Comparison statement

The **current** Task 74 machine is a local Apple silicon Mac running Python 3.14.0 with the package versions listed above. That state is **not** claimed to be identical to the unrecorded modelling-time pin set. Where modelling numbers matter, trust the saved CSVs under `06_Results/` rather than a reconstructed environment.

## D. Privacy

No passwords, API keys, machine serial numbers, or account credentials are recorded here.
