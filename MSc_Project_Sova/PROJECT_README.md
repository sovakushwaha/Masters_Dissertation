# MSc Dissertation Project

## Project Title
An Explainable Machine-Learning Framework for Detecting Abnormal Stock-Market Price and Trading-Volume Behaviour Before UK Takeover Announcements

## Programme
MSc Information Technology with Data Analytics
University of the West of Scotland

## Project Type
Individual MSc dissertation project.

## Research Question
To what extent can an explainable unsupervised machine-learning approach detect abnormal stock-market price and trading-volume behaviour before UK takeover announcements, compared with a conventional abnormal-volume statistical test?

## Overall Aim
To develop and evaluate a transparent anomaly-detection framework that combines a conventional statistical benchmark with Isolation Forest to identify unusual price and trading-volume behaviour before UK takeover announcements.

## Core Research Design

The study will examine historical UK takeover target companies.

Day 0 must mean the first clear public takeover-related announcement for each case, rather than automatically using a later completion or transaction date.

The analysis will examine trading behaviour before Day 0.

### Conventional Statistical Baseline
Use an FCA-inspired abnormal trading-volume approach.

The planned comparison is:
- an earlier 20-trading-day benchmark period;
- the final 10 trading days before the takeover announcement;
- a one-sided Welch t-test to test whether average trading volume is higher in the final 10-day pre-announcement period.

This must always be described as FCA-inspired and not as an exact implementation of the FCA's surveillance methodology.

### Machine-Learning Method
The main machine-learning method is Isolation Forest.

Do not introduce additional machine-learning or deep-learning models unless explicitly requested.

The initial plan is to train the Isolation Forest using approximately 120 earlier trading days representing normal historical behaviour.

The exact training window and model settings may later be sensitivity-tested.

### Planned Features
The main explainable features are:

- daily return
- absolute return
- trading volume
- relative volume
- rolling volatility
- daily high-low price range
- market-adjusted return

### Evaluation
The study should compare takeover pre-announcement windows with matched non-event/control periods.

A broad FTSE market benchmark may be used to help distinguish company-specific behaviour from general market movements.

The evaluation should compare:
- statistical-test results;
- Isolation Forest anomaly scores;
- number and timing of flagged days;
- overlap between the statistical and machine-learning approaches;
- behaviour in takeover windows versus matched non-event windows.

### Interpretation Rule
Detected anomalies must never be described as proof of insider trading, market abuse, or illegal activity.

Possible explanations may include:
- market rumours;
- media coverage;
- analyst expectations;
- stakebuilding;
- sector-wide movements;
- normal market anticipation;
- other legitimate market events.

The system detects unusual statistical behaviour only.

## Planned Technical Artefact
A simple Python/Streamlit dashboard may later be developed.

It should display useful information such as:
- company/event;
- takeover announcement date;
- price and volume behaviour;
- statistical-test result;
- Isolation Forest anomaly scores;
- underlying explainable features.

Keep the dashboard simple and suitable for an MSc project.

## Project Folder Structure

01_Literature
02_Takeover_Events
03_Raw_Data
04_Clean_Data
05_Code
06_Results
07_Figures
08_Dashboard
09_Dissertation
10_Process_Documentation

## Important Development Rules

1. Keep the implementation simple, transparent and reproducible.
2. Do not over-engineer the project.
3. Do not introduce deep learning unless explicitly instructed.
4. Do not invent takeover cases, announcement dates, data sources or results.
5. Never fabricate missing data.
6. Keep raw data unchanged once collected.
7. Store processed datasets separately from raw datasets.
8. Document exclusions and data-quality problems.
9. Use clear Python code with descriptive variable names and comments.
10. Do not silently change the approved research question, title, aim or methodology.
11. Before making a major methodological change, stop and explain why it may be necessary.
12. Results must be reproducible from the saved data and code.
13. Do not present statistical anomalies as evidence of wrongdoing.
14. Academic writing should use British English.
15. Code should support the dissertation rather than add unnecessary technical complexity.

## Dissertation Format Decision
The supervisor has instructed that the MSc dissertation should first be completed in the normal academic dissertation format.

A journal paper may be developed from the completed dissertation afterwards.

Do not restructure the project into journal-paper format during the dissertation stage.

## Current Project Status

Completed:
- project title selected;
- project specification written;
- specification approved by supervisor;
- final specification submitted to Brightspace;
- project folder structure created.

Current phase:
Research and implementation.

Next major research task:
Build a clean candidate dataset of UK takeover target companies and verify the first relevant public takeover announcement date for each case.

Do not create any analysis code or datasets yet.
