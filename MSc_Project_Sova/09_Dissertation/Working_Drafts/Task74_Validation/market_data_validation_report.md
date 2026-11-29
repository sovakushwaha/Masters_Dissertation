# Market-data validation report — Task 74

**Date:** 2026-11-29  
**Scope:** Independent documentation of market-data checks for a stratified sample of modelled UK takeover events.  
**Status:** Evidence only. The dissertation, research CSVs, model fits and Chapter 5 figures were **not** modified.

This report does **not** claim verification of the full 177-event (or 152 benchmark-ready) dataset.

---

## 1. Why the sample was selected

Selection criteria were fixed **before** inspecting independent-provider agreement:

1. Event must be in the modelled set and **market-adjusted-ready** (`three_method_event_comparison.csv`).
2. Must include **LXi REIT plc / CAND0285** (dissertation worked example).
3. Stratify by listing segment × Isolation Forest event flag × Welch flag, covering all eight combinations where possible.
4. Within each open stratum, take the **lowest `candidate_id`** with a LiveCharts cleaned file present (reproducible; not chosen for agreement).

Selected events (`selected_events.csv`):

| ID | Company | Listing | Day 0 | TIDM | ISIN | IF | Welch |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CAND0285 | LXi REIT plc | MAIN | 2023-12-18 | LXI | GB00BYQ46T41 | Yes | Yes |
| CAND0094 | GCP Student Living plc | MAIN | 2021-07-05 | DIGS | GB00B8460Z43 | Yes | No |
| CAND0096 | Daily Mail And General Trust Plc | MAIN | 2021-07-12 | DMGT | GB00BJQZC279 | No | Yes |
| CAND0102 | Charles Stanley Group Plc | MAIN | 2021-07-29 | CAY | GB0006556046 | No | No |
| CAND0147 | Ideagen plc | AIM | 2022-04-19 | IDEA | GB00B0CM0C50 | Yes | Yes |
| CAND0146 | Impellam Group Plc | AIM | 2022-04-12 | IPEL | GB00B8HWGJ55 | Yes | No |
| CAND0349 | Learning Technologies Group plc | AIM | 2024-09-27 | LTG | GB00B4T7HX10 | No | Yes |
| CAND0154 | SDX Energy plc | AIM | 2022-05-25 | SDX | GB00BJ5JNL69 | No | No |

---

## 2. Original files checked

For each selected ID:

- Cleaned modelling series: `04_Clean_Data/Market_Data/LiveCharts_London_Queue/{ID}_{TIDM}_livecharts.csv`
- Preserved provider pages: `03_Raw_Data/Market_Data/LiveCharts_London_Queue/{ID}/p*.html`
- Identity / Day 0: `04_Clean_Data/Takeover_Event_Verification/detailed_event_verification_register.csv`
- Internal QC notes: `04_Clean_Data/Market_Data/Quality_Audit/market_data_quality_register.csv`
- Flag strata: `06_Results/Exploratory_Evaluation_02/three_method_event_comparison.csv`

LiveCharts columns used: `Date`, `Open`, `High`, `Low`, `Close`, `Volume` (plus metadata). Project QC already labels price and volume units as **unconfirmed**.

---

## 3. Independent sources attempted

| Source | Result for this sample | Link / location |
| --- | --- | --- |
| Yahoo Finance live (`yfinance`, `auto_adjust=False`) | All eight `.L` symbols empty / reported delisted on 2026-11-29 | e.g. https://finance.yahoo.com/quote/LXI.L/history |
| Stooq live CSV | Captcha / API key required (known since Pilot 03, 9 Nov 2026) | https://stooq.com/ |
| Stooq UK bulk `d_uk_txt.zip` (local, mtime 2026-11-09) | Selected TIDMs **absent** (delisted names removed from archive) | `/Users/PankajKushwaha/d_uk_txt.zip` |
| FT Markets search | No equity result for `LXI:LSE` | https://markets.ft.com/ |
| MarketScreener LXi historical URL | HTTP 404 | attempted `.../LXI-REIT-PLC-29207198/historical-data/` |
| LSE / LSEG official products | Subscription; **not used** | https://www.londonstockexchange.com/ |
| Alpha Vantage | API key required; demo key not usable for `LXI.L` | https://www.alphavantage.co/ |
| Internet Archive Wayback snapshot of Yahoo LXI history | **Usable after OHLC filter** | https://web.archive.org/web/20240215211513id_/https://finance.yahoo.com/quote/LXI.L/history |

No paid datasets were purchased. No credentials were used.

---

## 4. Instrument identity and units

- ISINs and historical TIDMs taken from the verification register (e.g. LXi `GB00BYQ46T41`, TIDM `LXI`).
- Yahoo UK peers still listed quote in **GBp** (pence). LiveCharts LXi closes are in the same numerical scale (~80–120), consistent with pence quotation, but LiveCharts does **not** state units on the preserved pages.
- Raw vs adjusted: Yahoo Wayback rows expose both Close and Adj Close. Comparable checks used **raw Close** only, and only where Yahoo OHLC was internally consistent.
- Volume: LiveCharts volume semantics remain **unverified** (project QC: `VOLUME_UNIT_UNCONFIRMED`). Yahoo volume is a different vendor field. No claim that the two volume definitions are identical.

---

## 5. How many dates could be compared

### A. Same-provider ETL fidelity (all eight events)

Preserved LiveCharts HTML tables vs cleaned CSVs:

- **All eight** events: every matched date had **exact** Close and Volume equality.
- Matched dates by event: 270, 330, 330, 330, 270, 690, 330, 900 (see `livecharts_etl_fidelity_summary.csv`).
- Category: **Consistent under comparable definitions** (processing fidelity, not cross-vendor independence).

### B. Independent vendor prices

Only **CAND0285 / LXi** yielded an independent historical series (Wayback Yahoo).

| Filter | N |
| --- | --- |
| Wayback Yahoo rows parsed | 98 |
| Rows failing OHLC consistency (Close outside High–Low; incomplete archive load) | 66 → **Not comparable** |
| OHLC-consistent rows matched to LiveCharts by date | **32** |
| Exact raw Close matches among those 32 | **32 / 32 (100%)** |
| Median absolute relative Close error on comparable dates | **0** |

The archived Yahoo page itself contains “Loading more data…”, which explains why many older Close values are stuck/inconsistent while Open/Low often still align. Those 66 rows are treated as **archive artefacts**, not as evidence against LiveCharts.

For the other seven events: independent free historical coverage for the pre-Day-0 window was **unavailable** after live Yahoo delisting, Stooq absence, and lack of in-window Wayback snapshots.

---

## 6. What agreed / differed / remained unverifiable

**Agreed**

- LiveCharts cleaned files faithfully reproduce the preserved LiveCharts HTML for all eight sampled events.
- On 32 OHLC-valid Wayback Yahoo dates for LXi, raw closes match LiveCharts exactly (GBp-scale).

**Differed / not used as discrepancies**

- 66 Wayback Yahoo rows are OHLC-invalid and marked **Not comparable**.
- No usable independent volume validation: definitions not established.

**Unverifiable**

- LiveCharts volume field meaning (shares vs another measure).
- Price currency/units as a formal LiveCharts disclosure (inferred only by scale).
- Independent free history for seven delisted sample names.
- Official LSE/LSEG corporate-action and price tapes without subscription.
- Full 177/152 population.

---

## 7. Corporate actions

| Check | Finding |
| --- | --- |
| Quality register `possible_corporate_action_issue` | `NONE_OBSERVED` for all eight sampled IDs (project-internal) |
| Yahoo live `.actions` / splits | Unavailable (delisted) |
| Paid exchange CA feed | Not used |
| Conclusion | **Inconclusive** independently. Absence of a CA flag in one source is not proof that no action occurred. |

Takeover completion / delisting is why free vendors drop the line; that is expected after successful offers (e.g. LXi / LondonMetric).

---

## 8. Implications for the dissertation

1. **No silent data correction is warranted** from Task 74. Modelling files were not changed.
2. ETL fidelity supports the claim that cleaned LiveCharts CSVs match the preserved provider pages for this sample.
3. Limited independent confirmation for **LXi closes** on 32 archive-valid dates is reassuring for the worked example, but is **not** population verification.
4. Persistent limits already stated in Chapters 3.3 / 6.7 remain accurate: unverified LiveCharts volume semantics; free feeds weak for acquired/delisted names; no misconduct labels.
5. Recommended dissertation text (optional, after review): a short, cautious note in §3.3 or §5.2 / §6.7 that a Task 74 sample check found exact LiveCharts HTML↔CSV fidelity for eight events and exact LXi close agreement on 32 OHLC-valid archived Yahoo dates, while independent coverage for other sampled delisted names was unavailable and volume semantics remain unverified.

---

## 9. Outputs

| File | Role |
| --- | --- |
| `market_data_validation_script.py` | Read-only validation script |
| `market_data_comparison.csv` | Date-level comparisons |
| `validation_source_register.csv` | Sources attempted / retrieved |
| `technical_environment_audit.md` | Historical vs current environment |
| `selected_events.csv` | Sample + selection reasons |
| `event_validation_summary.csv` | Per-event summary |
| `livecharts_etl_fidelity_summary.csv` | HTML↔CSV fidelity |
| `independent_LXI_wayback_yahoo.csv` | Extracted Wayback Yahoo rows |
| `validation_numeric_summary.json` | Compact numeric summary |
| `wayback_LXI_history_0.html` | Archived Yahoo page used |

Folder: `MSc_Project_Sova/09_Dissertation/Working_Drafts/Task74_Validation/`
