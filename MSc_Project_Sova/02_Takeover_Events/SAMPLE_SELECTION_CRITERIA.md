# Takeover Sample Selection Criteria

## Purpose

This document defines the rules that will be used consistently when deciding which UK takeover events can be included in the dissertation dataset.

The rules must be decided before the full sample is built so that cases are not selected simply because they produce interesting results.


## Unit of Analysis

Each observation represents one takeover event involving a UK-listed target company.

The target company must have publicly traded shares with usable historical daily price and trading-volume data before the selected announcement date.


## Day 0 Definition

Day 0 is the first clear public takeover-related announcement concerning the target company.

Do not automatically use:
- the final offer date;
- shareholder approval date;
- completion date;
- delisting date;
- transaction closing date.

Where several announcements exist, the earliest clearly documented public takeover-related announcement should normally be selected.

The Day 0 decision must be supported by an authoritative source and explained in takeover_events_master.csv.


## Initial Inclusion Criteria

A case may be INCLUDED only if all of the following are satisfied:

1. The target company was publicly listed in the UK at the relevant time.
2. The event is a genuine takeover, acquisition bid, possible offer, firm offer, or clearly documented takeover-related approach.
3. A defensible first public takeover-related announcement date can be identified.
4. The announcement date can be verified using a reliable source.
5. Daily historical share-price data are available.
6. Daily trading-volume data are available.
7. There is sufficient trading history before Day 0 for the planned analysis.
8. The available data allow construction of the main planned features.
9. The event is not a duplicate of another record representing the same takeover process.


## Sufficient Historical Data Rule

A case should normally have enough daily trading history to support:

- approximately 120 earlier trading days for the initial Isolation Forest training period;
- the conventional 20-day benchmark period;
- the final 10 trading days before Day 0;
- additional buffer days where needed for rolling features such as volatility.

Do not finalise the exact minimum number of calendar/trading days yet.

If sufficient history is uncertain, set inclusion_status to REVIEW rather than excluding the case immediately.


## Initial Exclusion Criteria

A case may be EXCLUDED if one or more of the following applies:

1. The target was not publicly listed in the UK at the relevant time.
2. The first public takeover-related announcement date cannot be established with reasonable confidence.
3. Historical daily price data are unavailable or materially incomplete.
4. Historical trading-volume data are unavailable or materially incomplete.
5. There is insufficient pre-announcement trading history.
6. The company was suspended from trading for a substantial part of the required analysis window.
7. The ticker cannot be reliably mapped to the historical company.
8. The record duplicates another entry for the same takeover process.
9. The event does not represent the type of takeover event required by the research question.
10. Another documented data-quality issue makes the case unsuitable for reproducible analysis.


## Cases Requiring Review

Use REVIEW rather than making an immediate inclusion/exclusion decision when:

- several plausible Day 0 dates exist;
- the takeover process involved rumours before an official announcement;
- the ticker changed;
- the company was later delisted;
- market data are partially missing;
- the target moved between UK markets;
- the status of the takeover event is unclear;
- an unusual corporate event occurred close to the takeover announcement.


## Source Preference for Day 0 Verification

Prefer sources in approximately this order:

1. official RNS / London Stock Exchange announcement;
2. official target-company investor-relations announcement;
3. official acquirer announcement;
4. UK Takeover Panel records;
5. FCA or other appropriate official regulatory source;
6. high-quality secondary financial/news source only when necessary for supporting context.

A secondary news article should not normally be the only evidence for Day 0 when a primary announcement can be located.


## Market Benchmark

The project may use a broad FTSE benchmark for market-adjusted analysis.

The exact FTSE benchmark will be decided later after examining the composition and listing characteristics of the final takeover sample.


## Sample Size

The final number of takeover cases is not fixed at this stage.

The process should be:

1. build a sufficiently broad candidate pool;
2. verify Day 0 for each candidate;
3. test market-data availability;
4. apply the inclusion/exclusion rules consistently;
5. determine the final usable sample;
6. discuss the resulting sample size with the supervisor.

Do not select a sample size simply to obtain favourable statistical or machine-learning results.


## Study Period

The final takeover-event date range has not yet been fixed.

It should be selected after considering:
- availability of reliable takeover records;
- availability of daily historical market data;
- sufficient sample size;
- relevance to the contemporary UK regulatory environment;
- practical MSc project time constraints.

The chosen period must later be documented and justified in the dissertation.


## Important Interpretation Rule

Inclusion in the study does not imply suspected insider trading or market abuse.

The research studies statistical anomalies in publicly observable market behaviour only.


## Audit Rule

Every candidate considered for the study should remain recorded in takeover_events_master.csv.

Do not delete excluded cases.

Instead:
- set inclusion_status to EXCLUDED;
- record the exclusion reason;
- preserve the source and verification information where available.

This creates an auditable sample-selection process.
