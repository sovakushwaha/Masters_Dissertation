

from __future__ import annotations

import csv
import hashlib
import sys
from collections import Counter
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import TypedDict

try:
    from openpyxl import load_workbook
except ImportError:
    print("ERROR: openpyxl is not available. No packages were installed.")
    sys.exit(1)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIRECTORY = PROJECT_ROOT / "03_Raw_Data" / "Takeover_Panel_Transaction_Statistics"
OUTPUT_DIRECTORY = PROJECT_ROOT / "04_Clean_Data" / "Takeover_Panel_Candidates"
OUTPUT_CSV = OUTPUT_DIRECTORY / "takeover_panel_candidate_population.csv"
OUTPUT_SUMMARY = OUTPUT_DIRECTORY / "CANDIDATE_EXTRACTION_SUMMARY.md"

SHEET_NAME = "Offer Periods Commencing"
HEADER_ROW_NUMBER = 2
EXPECTED_HEADERS = ["Offeree", "ISIN", "Offer Period Start", "Commencement Type"]

# Excel's 1900 date system, including the historical leap-year bug.
# Serial 45180 converts to 11 September 2023 under this system.
EXCEL_EPOCH = date(1899, 12, 30)

SOURCE_WORKBOOKS = [
    ("01_04_2020_to_31_03_2021.xlsx", "2020-21", date(2020, 4, 1), date(2021, 3, 31)),
    ("01_04_2021_to_31_03_2022.xlsx", "2021-22", date(2021, 4, 1), date(2022, 3, 31)),
    ("01_04_2022_to_31_03_2023.xlsx", "2022-23", date(2022, 4, 1), date(2023, 3, 31)),
    ("Website-Statistics-23_24.xlsx", "2023-24", date(2023, 4, 1), date(2024, 3, 31)),
    ("Website-Statistics-24-25.A.xlsx", "2024-25", date(2024, 4, 1), date(2025, 3, 31)),
    ("Website-Statistics-25-26.A.xlsx", "2025-26", date(2025, 4, 1), date(2026, 3, 31)),
]

CSV_COLUMNS = [
    "candidate_id",
    "source_period",
    "source_filename",
    "source_sheet",
    "source_excel_row",
    "offeree",
    "isin",
    "offer_period_start_raw",
    "offer_period_start_clean",
    "commencement_type",
    "date_quality_status",
    "record_quality_status",
    "quality_notes",
]


class Candidate(TypedDict):
    """One extracted record. Keys match CSV_COLUMNS."""

    candidate_id: str
    source_period: str
    source_filename: str
    source_sheet: str
    source_excel_row: int
    offeree: str
    isin: str
    offer_period_start_raw: str
    offer_period_start_clean: str
    commencement_type: str
    date_quality_status: str
    record_quality_status: str
    quality_notes: str


def sha256_checksum(file_path: Path) -> str:
    """Return the SHA-256 checksum of a file without changing it."""
    digest = hashlib.sha256()
    with file_path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def checksums_for_workbooks() -> dict[str, str]:
    """Calculate a checksum for each expected source workbook."""
    return {
        filename: sha256_checksum(RAW_DIRECTORY / filename)
        for filename, _period, _start, _end in SOURCE_WORKBOOKS
    }


def blank_cell(value: object) -> bool:
    """Return True when a cell has no usable content."""
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def display_source_value(value: object) -> str:
    """Return a readable representation of the original cell value."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return str(value)


def text_from_cell(value: object, trim_whitespace: bool) -> str:
    """Convert a text cell to a string. ISIN values are not trimmed."""
    if value is None:
        return ""
    text = str(value)
    if trim_whitespace:
        return text.strip()
    return text


def excel_serial_to_date(value: object) -> date | None:
    """Convert a whole-number Excel serial to a date, or return None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        serial_number = value
    elif isinstance(value, float) and value.is_integer():
        serial_number = int(value)
    else:
        return None
    if serial_number < 1 or serial_number > 100000:
        return None
    try:
        return EXCEL_EPOCH + timedelta(days=serial_number)
    except OverflowError:
        return None


def classify_offer_period_start(
    source_value: object, source_period: str, period_start: date, period_end: date
) -> tuple[str, str, str, str]:
    """Classify one Offer Period Start cell without changing the workbook."""
    raw_value = display_source_value(source_value)
    notes: list[str] = []

    if blank_cell(source_value):
        return "", "MISSING", "REVIEW_REQUIRED", "Offer Period Start is missing."

    if isinstance(source_value, datetime):
        parsed_date = source_value.date()
    elif isinstance(source_value, date):
        parsed_date = source_value
    else:
        parsed_date = None

    if parsed_date is not None:
        clean_value = parsed_date.isoformat()
        if period_start <= parsed_date <= period_end:
            return clean_value, "OK", "OK", ""
        note = (
            f"Source date falls outside the stated {source_period} reporting period "
            f"and requires independent verification."
        )
        return clean_value, "REVIEW_REQUIRED", "REVIEW_REQUIRED", note

    serial_date = excel_serial_to_date(source_value)
    if serial_date is not None and period_start <= serial_date <= period_end:
        clean_value = serial_date.isoformat()
        note = (
            f"Source cell contained an Excel serial date {raw_value}, "
            f"converted to {clean_value} using the Excel 1899-12-30 date system."
        )
        return clean_value, "CONVERTED_EXCEL_SERIAL", "OK", note

    notes.append(
        f"Offer Period Start value could not be interpreted confidently: {raw_value!r}."
    )
    return "", "REVIEW_REQUIRED", "REVIEW_REQUIRED", " ".join(notes)


def validate_workbook_layout(worksheet_rows: Sequence[Sequence[object]]) -> str:
    """Check that row 2 contains the expected Offer Periods headers."""
    if len(worksheet_rows) < HEADER_ROW_NUMBER:
        return "The worksheet has fewer than 2 rows."

    header_row = worksheet_rows[HEADER_ROW_NUMBER - 1]
    header_values = [
        "" if cell is None else str(cell).strip()
        for cell in header_row
    ]
    leading_headers = header_values[: len(EXPECTED_HEADERS)]
    if leading_headers != EXPECTED_HEADERS:
        return (
            "Header row does not match the expected fields "
            f"{EXPECTED_HEADERS}. Found {leading_headers}."
        )

    extra_headers = [
        header for header in header_values[len(EXPECTED_HEADERS):]
        if header != ""
    ]
    if extra_headers:
        return f"Unexpected extra header fields: {extra_headers}."
    return ""


def extract_candidates() -> list[Candidate]:
    """Read every non-blank Offer Periods Commencing record."""
    missing_files = [
        filename
        for filename, _period, _start, _end in SOURCE_WORKBOOKS
        if not (RAW_DIRECTORY / filename).is_file()
    ]
    if missing_files:
        raise RuntimeError(f"Missing source workbooks: {missing_files}")

    candidates: list[Candidate] = []
    for filename, source_period, period_start, period_end in SOURCE_WORKBOOKS:
        workbook_path = RAW_DIRECTORY / filename
        workbook = load_workbook(workbook_path, read_only=True, data_only=True)
        try:
            if SHEET_NAME not in workbook.sheetnames:
                raise RuntimeError(
                    f"{filename} does not contain the worksheet {SHEET_NAME!r}. "
                    f"Worksheets found: {workbook.sheetnames}."
                )
            worksheet = workbook[SHEET_NAME]
            worksheet_rows = list(worksheet.iter_rows(values_only=True))
        finally:
            workbook.close()

        layout_error = validate_workbook_layout(worksheet_rows)
        if layout_error:
            raise RuntimeError(f"{filename}: {layout_error}")

        for row_index, row_values in enumerate(worksheet_rows, start=1):
            if row_index <= HEADER_ROW_NUMBER:
                continue
            cells = list(row_values[:4])
            while len(cells) < 4:
                cells.append(None)
            offeree_cell, isin_cell, date_cell, commencement_cell = cells
            if all(blank_cell(cell) for cell in cells):
                continue

            offeree = text_from_cell(offeree_cell, trim_whitespace=True)
            isin = text_from_cell(isin_cell, trim_whitespace=False)
            commencement_type = text_from_cell(commencement_cell, trim_whitespace=True)
            clean_date, date_status, record_status, quality_note = classify_offer_period_start(
                date_cell, source_period, period_start, period_end
            )

            notes: list[str] = []
            if offeree == "":
                record_status = "REVIEW_REQUIRED"
                notes.append("Offeree name is missing.")
            if quality_note:
                notes.append(quality_note)

            candidates.append({
                "candidate_id": f"CAND{len(candidates) + 1:04d}",
                "source_period": source_period,
                "source_filename": filename,
                "source_sheet": SHEET_NAME,
                "source_excel_row": row_index,
                "offeree": offeree,
                "isin": isin,
                "offer_period_start_raw": display_source_value(date_cell),
                "offer_period_start_clean": clean_date,
                "commencement_type": commencement_type,
                "date_quality_status": date_status,
                "record_quality_status": record_status,
                "quality_notes": " ".join(notes),
            })

    return candidates


def validate_candidates(candidates: list[Candidate]) -> list[str]:
    """Check identifiers, traceability, blank rows, and date format."""
    errors: list[str] = []
    candidate_ids = [candidate["candidate_id"] for candidate in candidates]
    if len(candidate_ids) != len(set(candidate_ids)):
        errors.append("Candidate IDs are not unique.")

    source_keys = [
        (candidate["source_filename"], candidate["source_excel_row"])
        for candidate in candidates
    ]
    if len(source_keys) != len(set(source_keys)):
        errors.append("source_filename and source_excel_row combinations are not unique.")

    for candidate in candidates:
        identity_fields = [
            candidate["offeree"],
            candidate["isin"],
            candidate["offer_period_start_raw"],
            candidate["commencement_type"],
        ]
        if all(field.strip() == "" for field in identity_fields):
            errors.append(
                f"{candidate['candidate_id']} is a completely blank source row."
            )
        clean_date = candidate["offer_period_start_clean"]
        if clean_date:
            try:
                date.fromisoformat(clean_date)
            except ValueError:
                errors.append(
                    f"{candidate['candidate_id']} has a clean date that is not YYYY-MM-DD: {clean_date}."
                )
            if clean_date != date.fromisoformat(clean_date).isoformat():
                errors.append(
                    f"{candidate['candidate_id']} clean date is not consistently formatted."
                )
    return errors


def exact_source_duplicates(
    candidates: list[Candidate],
) -> dict[tuple[str, str, str, str], list[str]]:
    """Find repeated source-content rows without deleting them."""
    grouped_rows: dict[tuple[str, str, str, str], list[str]] = {}
    for candidate in candidates:
        content_key = (
            candidate["offeree"],
            candidate["isin"],
            candidate["offer_period_start_raw"],
            candidate["commencement_type"],
        )
        grouped_rows.setdefault(content_key, []).append(candidate["candidate_id"])
    return {
        content_key: candidate_ids
        for content_key, candidate_ids in grouped_rows.items()
        if len(candidate_ids) > 1
    }


def repeated_offeree_names(candidates: list[Candidate]) -> list[tuple[str, int]]:
    """Count Offeree names that appear more than once. Names are retained."""
    counts = Counter(candidate["offeree"] for candidate in candidates)
    return sorted(
        [(name, count) for name, count in counts.items() if count > 1],
        key=lambda item: (-item[1], item[0]),
    )


def write_csv(candidates: list[Candidate]) -> None:
    """Write the processed candidate population."""
    OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for candidate in candidates:
            writer.writerow(candidate)


def markdown_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    """Build a simple Markdown table."""
    header_line = "| " + " | ".join(headers) + " |"
    separator_line = "| " + " | ".join("---" for _ in headers) + " |"
    body = ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return "\n".join([header_line, separator_line, *body])


def write_summary(
    candidates: list[Candidate],
    checksum_before: dict[str, str],
    checksum_after: dict[str, str],
) -> None:
    """Write the extraction summary from the records just created."""
    period_counts = Counter(candidate["source_period"] for candidate in candidates)
    commencement_counts = Counter(
        candidate["commencement_type"] if candidate["commencement_type"] else "(blank)"
        for candidate in candidates
    )
    date_status_counts = Counter(candidate["date_quality_status"] for candidate in candidates)
    review_records = [
        candidate for candidate in candidates
        if candidate["record_quality_status"] == "REVIEW_REQUIRED"
        or candidate["date_quality_status"] == "REVIEW_REQUIRED"
    ]
    content_duplicates = exact_source_duplicates(candidates)
    repeated_names = repeated_offeree_names(candidates)
    checksums_match = checksum_before == checksum_after

    period_rows: list[list[object]] = [
        [source_period, period_counts[source_period]]
        for _filename, source_period, _start, _end in SOURCE_WORKBOOKS
    ]
    commencement_rows: list[list[object]] = [
        [commencement_type, count]
        for commencement_type, count in sorted(
            commencement_counts.items(),
            key=lambda item: (-item[1], item[0]),
        )
    ]
    checksum_rows: list[list[object]] = [
        [filename, checksum_before[filename], checksum_after[filename], "Matched"]
        for filename, _period, _start, _end in SOURCE_WORKBOOKS
    ]

    if content_duplicates:
        duplicate_lines: list[str] = []
        for (offeree, isin, raw_date, commencement_type), candidate_ids in content_duplicates.items():
            duplicate_lines.append(
                f"- {offeree} | ISIN {isin} | {raw_date} | {commencement_type}: "
                + ", ".join(candidate_ids)
            )
        duplicate_text = "\n".join(duplicate_lines)
    else:
        duplicate_text = "No exact duplicate source rows were found."

    if repeated_names:
        repeated_rows: list[list[object]] = [[name, count] for name, count in repeated_names]
        repeated_text = (
            f"{len(repeated_names)} Offeree names appear more than once. "
            "Repeated names were retained.\n\n"
            + markdown_table(["Offeree", "Records"], repeated_rows)
        )
    else:
        repeated_text = "No Offeree name appears more than once."

    if review_records:
        review_rows: list[list[object]] = [
            [
                candidate["candidate_id"],
                candidate["offeree"],
                candidate["source_period"],
                candidate["source_excel_row"],
                candidate["quality_notes"],
            ]
            for candidate in review_records
        ]
        review_text = markdown_table(
            ["Candidate ID", "Offeree", "Source period", "Source row", "Issue"],
            review_rows,
        )
    else:
        review_text = "No REVIEW_REQUIRED records were found."

    source_file_lines: list[str] = []
    for filename, source_period, _start, _end in SOURCE_WORKBOOKS:
        line = f"- {source_period}: `{filename}`"
        if filename == "Website-Statistics-24-25.A.xlsx":
            line += " (official amended 2024-25 workbook)"
        source_file_lines.append(line)

    summary = f"""# Candidate Extraction Summary

## Purpose

This file describes the initial candidate population extracted from the official UK Takeover Panel "Offer Periods Commencing" records for 2020-21 to 2025-26.

This is not the final dissertation sample. Records have not been screened for listing status, market-data availability, or sufficient pre-event history. Offer Period Start has not been treated as Day 0.

## Source Files

{chr(10).join(source_file_lines)}

The 2024-25 workbook is the downloaded official amended version described in `RAW_DATA_QUALITY_NOTES.md`.

## Extraction Method

- Worksheet used: Offer Periods Commencing.
- Header row: row 2. Row 1 is the merged worksheet title and was not used as a header.
- Fields extracted: Offeree, ISIN, Offer Period Start, and Commencement Type.
- Completely blank rows were omitted.
- Company names and commencement types had only leading and trailing whitespace removed.
- ISIN values were preserved as stored, including any accidental spaces.
- Ordinary Excel dates were written as YYYY-MM-DD.
- A whole-number Excel serial was converted only when the resulting date falls inside that workbook's stated reporting year. The conversion uses the Excel 1899-12-30 date system.
- Dates outside the stated reporting year were preserved and marked REVIEW_REQUIRED.
- No companies were excluded and no repeated records were deleted.
- No raw workbook was saved or edited.

## Candidate Counts

{markdown_table(["Annual period", "Candidates"], period_rows)}

Total candidate count: {len(candidates)}.

## Commencement Types

{markdown_table(["Commencement Type", "Records"], commencement_rows)}

These categories are listed only. They have not been interpreted or filtered.

## Data Quality

- date_quality_status OK: {date_status_counts["OK"]}
- date_quality_status CONVERTED_EXCEL_SERIAL: {date_status_counts["CONVERTED_EXCEL_SERIAL"]}
- date_quality_status REVIEW_REQUIRED: {date_status_counts["REVIEW_REQUIRED"]}
- date_quality_status MISSING: {date_status_counts["MISSING"]}

{review_text}

## Duplicate Checks

Exact duplicate source rows are records with the same Offeree, ISIN, raw Offer Period Start, and Commencement Type.

{duplicate_text}

Repeated Offeree names were counted across the whole candidate population. A repeated name can be a later offer period, another annual file, or another commencement record. None was deleted.

{repeated_text}

## Raw Data Integrity

All six source workbooks were checksummed before extraction and again after the workbooks had been read.

{markdown_table(["Workbook", "SHA-256 before", "SHA-256 after", "Result"], checksum_rows)}

All six before/after SHA-256 checksums matched: {"yes" if checksums_match else "NO"}.

## Next Step

The next stage will inspect the candidate population and determine how the commencement types and repeated records should be handled before the master event list is created.
"""
    OUTPUT_SUMMARY.write_text(summary, encoding="utf-8")


def main() -> None:
    """Extract candidates only when the raw workbooks remain unchanged."""
    checksum_before = checksums_for_workbooks()
    candidates = extract_candidates()
    checksum_after = checksums_for_workbooks()

    if checksum_before != checksum_after:
        print("ERROR: a raw workbook checksum changed during extraction.")
        for filename, _period, _start, _end in SOURCE_WORKBOOKS:
            if checksum_before[filename] != checksum_after[filename]:
                print(f"ERROR: {filename}")
                print(f"  before {checksum_before[filename]}")
                print(f"  after  {checksum_after[filename]}")
        sys.exit(1)

    validation_errors = validate_candidates(candidates)
    if validation_errors:
        print("ERROR: candidate validation failed.")
        for error in validation_errors:
            print(f"ERROR: {error}")
        sys.exit(1)

    write_csv(candidates)
    write_summary(candidates, checksum_before, checksum_after)
    print(f"Candidates written: {len(candidates)}")
    print(f"CSV: {OUTPUT_CSV}")
    print(f"Summary: {OUTPUT_SUMMARY}")
    print("Raw workbook checksums matched.")


if __name__ == "__main__":
    main()
