# Takeover Events Guide

This file is the data dictionary for `takeover_events_master.csv`, the event-study master record for the MSc dissertation. It records UK takeover target cases and the verified Day 0 used for later analysis. No takeover cases are stored yet. Rows will be added only when real cases have been identified and documented.

## Column Dictionary

### event_id
A simple unique project identifier such as EVT001, EVT002, and so on. It will be assigned only when real cases are added.

### target_company
The takeover target company's official name at the time of the event.

### target_ticker
The relevant UK-listed ticker/symbol used for retrieving historical market data.

### exchange
The UK market on which the target company's shares were traded, for example London Stock Exchange or AIM.

### acquirer
The company or entity making the takeover approach/bid.

### first_public_announcement_date
The project's Day 0. This must be the first clear public takeover-related announcement, not automatically the later formal offer, completion or transaction date.

### announcement_type
A short description of what the Day 0 announcement represents, for example possible offer announcement, firm offer announcement, disclosure of approach, or another clearly documented takeover-related announcement.

### announcement_source
The authoritative source used to verify Day 0, preferably an official RNS/company announcement, Takeover Panel record, FCA-related official source, or another reliable primary source.

### announcement_source_url
Direct URL to the source used to verify the announcement date.

### announcement_date_verified
Use YES only after the first public takeover-related announcement date has been checked carefully. Otherwise use NO or REVIEW.

### verification_notes
A brief explanation of why the selected date is treated as Day 0, particularly where several takeover-related announcements exist.

### market_data_available
Whether suitable historical daily price and volume data can be retrieved for the target.

### sufficient_pre_event_history
Whether enough trading history exists before Day 0 for the planned analysis, including the approximate 120-day Isolation Forest history and the conventional pre-announcement comparison windows.

### inclusion_status
Use one of:

- CANDIDATE
- INCLUDED
- EXCLUDED
- REVIEW

### exclusion_reason
Reason for excluding a case, if applicable, such as insufficient market history, unclear announcement date, unsuitable listing, missing volume data, or another documented reason.

### notes
Any other relevant research notes.

## Project Rules

1. Never guess an announcement date.
2. Every Day 0 must have a traceable source.
3. Do not automatically use takeover completion dates.
4. Do not treat unusual trading as evidence of insider trading.
5. Keep excluded cases in the master file with the reason for exclusion instead of deleting them.
6. Raw market data must not be stored in this folder; it will later go into `03_Raw_Data`.
7. This file is the event-study master record and should remain reproducible and auditable.
