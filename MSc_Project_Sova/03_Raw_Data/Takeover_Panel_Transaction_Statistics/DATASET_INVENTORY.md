# Takeover Panel Dataset Inventory

## Folder

`MSc_Project_Sova/03_Raw_Data/Takeover_Panel_Transaction_Statistics`

Inspection date: 28 October 2026.

The workbooks were opened with the already installed `openpyxl` 3.1.5 library in read-only mode. No workbook was saved. Merged-cell ranges were read from the workbook XML. `SOURCE_INFO.md` and this inventory file are excluded from the dataset count.

## Dataset Count

6 downloaded dataset files.

## Dataset Summary

Each workbook has the same four worksheets:

- Cover Sheet
- Offer Periods Commencing
- Firm Offers Announced
- Offers Resolved

On the three transaction worksheets, row 1 is a merged title row. The header row is row 2. Data begin on row 3. There are no blank rows inside the tables. A few workbooks have empty rows after the last data row; those rows contain no records.

The three transaction worksheets are parallel official tables. For this project, the apparent primary worksheet is **Offer Periods Commencing**, because it records the start of an offer period. Those dates are source fields only. They are not Day 0 until a first public announcement is verified separately.

### 2020-21

- Annual period: 2020-21, year ended 31 March 2021.
- Exact filename: `01_04_2020_to_31_03_2021.xlsx`
- Extension: `.xlsx` (Excel workbook)
- File size: 25,691 bytes
- SHA-256: `14d3ba0ee25379b9af6af0f19b4b57a52dd015363d02292aa601db688ce50f34`
- Full path: `MSc_Project_Sova/03_Raw_Data/Takeover_Panel_Transaction_Statistics/01_04_2020_to_31_03_2021.xlsx`
- Opened successfully: yes
- Worksheet names: Cover Sheet; Offer Periods Commencing; Firm Offers Announced; Offers Resolved
- Apparent main worksheet: Offer Periods Commencing
- Apparent header fields: Offeree; ISIN; Offer Period Start; Commencement Type
- Verification status: REVIEW REQUIRED

Cover Sheet, first non-empty row is row 2: "The Takeover Panel", "2020-2021", "Statistics". The explanatory text states that the spreadsheets relate to transactions in the year ended 31 March 2021, included in the 2020-2021 Report. The cover sheet has 5 non-empty rows and 2 used columns. It is not a data table.

| Worksheet | Non-empty rows | Data rows | Used columns | Header row | Dates read |
| --- | ---: | ---: | ---: | --- | --- |
| Offer Periods Commencing | 75 | 73 | 4 | Row 2 | 7 April 2020 to 8 September 2021 |
| Firm Offers Announced | 50 | 48 | 4 | Row 2 | 15 April 2020 to 31 March 2021 |
| Offers Resolved | 42 | 40 | 8 | Row 2 | 3 April 2020 to 19 March 2021 |

Firm Offers Announced headers: Offeree; Offeror; Date; Category.

Offers Resolved headers: Offeree; Offeror; Result Date; Recommendation at announcement; Recommendation at publication; Recommendation at end of offer period; Rule 9 at Announcement; Outcome.

Review point: on Offer Periods Commencing, row 72, Hydrogen Group plc has Offer Period Start 8 September 2021. That date is after 31 March 2021. The rows immediately around it are dated in March 2021. The cell was not changed.

### 2021-22

- Annual period: 2021-22, year ended 31 March 2022.
- Exact filename: `01_04_2021_to_31_03_2022.xlsx`
- Extension: `.xlsx` (Excel workbook)
- File size: 27,407 bytes
- SHA-256: `27d19e41d820f0244aed5e2e8647c5d783b57efb4cb5afe4f858a66c14fc7d47`
- Full path: `MSc_Project_Sova/03_Raw_Data/Takeover_Panel_Transaction_Statistics/01_04_2021_to_31_03_2022.xlsx`
- Opened successfully: yes
- Worksheet names: Cover Sheet; Offer Periods Commencing; Firm Offers Announced; Offers Resolved
- Apparent main worksheet: Offer Periods Commencing
- Apparent header fields: Offeree; ISIN; Offer Period Start; Commencement Type
- Verification status: VERIFIED

Cover Sheet text identifies "2021-2022" and the year ended 31 March 2022, included in the 2021-2022 Report. The cover sheet has 5 non-empty rows and 2 used columns.

| Worksheet | Non-empty rows | Data rows | Used columns | Header row | Dates read |
| --- | ---: | ---: | ---: | --- | --- |
| Offer Periods Commencing | 74 | 72 | 4 | Row 2 | 1 April 2021 to 31 March 2022 |
| Firm Offers Announced | 62 | 60 | 4 | Row 2 | 1 April 2021 to 31 March 2022 |
| Offers Resolved | 59 | 57 | 8 | Row 2 | 6 April 2021 to 16 March 2022 |

The other two transaction worksheets use the same headers as in 2020-21.

Minor source note, left unchanged: the ISIN for Walls & Futures REIT plc contains a leading space.

### 2022-23

- Annual period: 2022-23, year ended 31 March 2023.
- Exact filename: `01_04_2022_to_31_03_2023.xlsx`
- Extension: `.xlsx` (Excel workbook)
- File size: 26,483 bytes
- SHA-256: `ef6ad42e08bff97f74ee26e762314140623a9f98957ae0b9aff27740d41eade0`
- Full path: `MSc_Project_Sova/03_Raw_Data/Takeover_Panel_Transaction_Statistics/01_04_2022_to_31_03_2023.xlsx`
- Opened successfully: yes
- Worksheet names: Cover Sheet; Offer Periods Commencing; Firm Offers Announced; Offers Resolved
- Apparent main worksheet: Offer Periods Commencing
- Apparent header fields: Offeree; ISIN; Offer Period Start; Commencement Type
- Verification status: VERIFIED

Cover Sheet text identifies "2022-2023" and the year ended 31 March 2023, included in the 2022-2023 Report. The cover sheet has 5 non-empty rows and 2 used columns.

| Worksheet | Non-empty rows | Data rows | Used columns | Header row | Dates read |
| --- | ---: | ---: | ---: | --- | --- |
| Offer Periods Commencing | 76 | 74 | 4 | Row 2 | 12 April 2022 to 31 March 2023 |
| Firm Offers Announced | 50 | 48 | 4 | Row 2 | 9 May 2022 to 31 March 2023 |
| Offers Resolved | 55 | 53 | 8 | Row 2 | 1 April 2022 to 30 March 2023 |

The other two transaction worksheets use the same headers as in 2020-21. Every dated cell falls inside the stated year.

### 2023-24

- Annual period: 2023-24, year ended 31 March 2024.
- Exact filename: `Website-Statistics-23_24.xlsx`
- Extension: `.xlsx` (Excel workbook)
- File size: 28,253 bytes
- SHA-256: `43b9f702b0761a76a1adf24bba352763b332812bf8d2f46a98bc51092e973e4e`
- Full path: `MSc_Project_Sova/03_Raw_Data/Takeover_Panel_Transaction_Statistics/Website-Statistics-23_24.xlsx`
- Opened successfully: yes
- Worksheet names: Cover Sheet; Offer Periods Commencing; Firm Offers Announced; Offers Resolved
- Apparent main worksheet: Offer Periods Commencing
- Apparent header fields: Offeree; ISIN; Offer Period Start; Commencement Type
- Verification status: REVIEW REQUIRED

The filename does not state the full date range. The workbook does. Cover Sheet text identifies "2023-2024" and the year ended 31 March 2024, included in the 2023-2024 Report. The cover sheet has 5 non-empty rows and 2 used columns.

| Worksheet | Non-empty rows | Data rows | Used columns | Header row | Dates read |
| --- | ---: | ---: | ---: | --- | --- |
| Offer Periods Commencing | 89 | 87 | 4 | Row 2 | 3 April 2023 to 26 March 2024 |
| Firm Offers Announced | 63 | 61 | 4 | Row 2 | 5 April 2023 to 28 March 2024 |
| Offers Resolved | 62 | 60 | 8 | Row 2 | 3 April 2023 to 27 March 2024 |

The other two transaction worksheets use the same headers as in 2020-21. Offers Resolved has 8 empty rows after the last record. Those rows contain no data.

Review point: on Offer Periods Commencing, row 38, DX (Group) plc, the Offer Period Start cell contains the number 45180 with General number format. Neighbouring rows are dated 8 September 2023 and 15 September 2023. Read as an Excel date serial, 45180 corresponds to 11 September 2023, which falls inside 2023-24. The source cell was not changed.

### 2024-25

- Annual period: 2024-25, year ended 31 March 2025.
- Exact filename: `Website-Statistics-24-25.A.xlsx`
- Extension: `.xlsx` (Excel workbook)
- File size: 28,454 bytes
- SHA-256: `fbc1f439878360f57186b8782d40588ae2f0fe7785f31c1b0732695cad888ac9`
- Full path: `MSc_Project_Sova/03_Raw_Data/Takeover_Panel_Transaction_Statistics/Website-Statistics-24-25.A.xlsx`
- Opened successfully: yes
- Worksheet names: Cover Sheet; Offer Periods Commencing; Firm Offers Announced; Offers Resolved
- Apparent main worksheet: Offer Periods Commencing
- Apparent header fields: Offeree; ISIN; Offer Period Start; Commencement Type
- Verification status: REVIEW REQUIRED

Cover Sheet text identifies "2024-2025". The sheet titles say "during year ended 31 March 2025". The cover also says these statistics are "as amended and reflected in the 2025-2026 Report." The dated records themselves run from April 2024 to March 2025. This file is the 2024-25 dataset. The 2025-26 dataset is a separate workbook.

| Worksheet | Non-empty rows | Data rows | Used columns | Header row | Dates read |
| --- | ---: | ---: | ---: | --- | --- |
| Offer Periods Commencing | 89 | 87 | 4 | Row 2 | 2 April 2024 to 27 March 2025 |
| Firm Offers Announced | 59 | 57 | 4 | Row 2 | 2 April 2024 to 27 March 2025 |
| Offers Resolved | 57 | 55 | 8 | Row 2 | 5 April 2024 to 31 March 2025 |

The other two transaction worksheets use the same headers as in 2020-21. Offers Resolved has 8 empty rows after the last record.

Review point: the cover states that this 2024-25 file has been amended and is reflected in the 2025-2026 Report. The `.A` filename suffix is consistent with that wording. The file should be retained as the downloaded source, and the amendment should be noted before records are extracted.

### 2025-26

- Annual period: 2025-26, year ended 31 March 2026.
- Exact filename: `Website-Statistics-25-26.A.xlsx`
- Extension: `.xlsx` (Excel workbook)
- File size: 28,756 bytes
- SHA-256: `75dd0f9394fe8aa6da2214801ef7213daf9401a4054dfe833198f75855145b6d`
- Full path: `MSc_Project_Sova/03_Raw_Data/Takeover_Panel_Transaction_Statistics/Website-Statistics-25-26.A.xlsx`
- Opened successfully: yes
- Worksheet names: Cover Sheet; Offer Periods Commencing; Firm Offers Announced; Offers Resolved
- Apparent main worksheet: Offer Periods Commencing
- Apparent header fields: Offeree; ISIN; Offer Period Start; Commencement Type
- Verification status: VERIFIED

Cover Sheet text identifies "2025-2026" and the year ended 31 March 2026, included in the 2025-2026 Report. The cover uses the ordinary annual wording. It does not repeat the amendment sentence used on the 2024-25 cover. The filename ends in `.A`.

| Worksheet | Non-empty rows | Data rows | Used columns | Header row | Dates read |
| --- | ---: | ---: | ---: | --- | --- |
| Offer Periods Commencing | 86 | 84 | 4 | Row 2 | 1 April 2025 to 31 March 2026 |
| Firm Offers Announced | 62 | 60 | 4 | Row 2 | 9 April 2025 to 6 March 2026 |
| Offers Resolved | 66 | 64 | 8 | Row 2 | 9 April 2025 to 31 March 2026 |

The other two transaction worksheets use the same headers as in 2020-21. Offer Periods Commencing has 2 empty rows after the last record. Every dated cell falls inside the stated year.

## Overall Verification

Exactly six annual dataset files are present.

Each period from 2020-21 through 2025-26 appears once. The period was identified from the cover text, the worksheet titles, and the dates inside the tables.

No annual period is duplicated. No expected period is missing.

All six files opened successfully. They share the same worksheet names and the same header fields. Row 1 is a title row on every transaction worksheet, and row 2 is the header.

Three files need manual review before extraction:

- `01_04_2020_to_31_03_2021.xlsx`: one Offer Period Start, Hydrogen Group plc, is dated 8 September 2021.
- `Website-Statistics-23_24.xlsx`: one Offer Period Start, DX (Group) plc, is stored as the number 45180 rather than as a formatted date.
- `Website-Statistics-24-25.A.xlsx`: the cover states that the 2024-25 statistics are amended and reflected in the 2025-2026 Report.

No records were combined, cleaned, or extracted. The downloaded workbooks were not edited.
