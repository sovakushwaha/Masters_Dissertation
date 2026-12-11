"""Extract Takeover Panel firm-offer and resolution tables.

Reads "Firm Offers Announced" and "Offers Resolved" from the six official
annual workbooks. The source workbooks are opened read-only and are not saved.

Firm-offer dates and result dates are source fields only. They are not the
dissertation Day 0. Records are not matched to the candidate population.
"""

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
FIRM_OFFERS_CSV = OUTPUT_DIRECTORY / "firm_offers_announced.csv"
OFFERS_RESOLVED_CSV = OUTPUT_DIRECTORY / "offers_resolved.csv"
OUTPUT_SUMMARY = OUTPUT_DIRECTORY / "LIFECYCLE_EXTRACTION_SUMMARY.md"

HEADER_ROW_NUMBER = 2

# Excel's 1900 date system, including the historical leap-year bug.
EXCEL_EPOCH = date(1899, 12, 30)

SOURCE_WORKBOOKS = [
    ("01_04_2020_to_31_03_2021.xlsx", "2020-21", date(2020, 4, 1), date(2021, 3, 31)),
    ("01_04_2021_to_31_03_2022.xlsx", "2021-22", date(2021, 4, 1), date(2022, 3, 31)),
    ("01_04_2022_to_31_03_2023.xlsx", "2022-23", date(2022, 4, 1), date(2023, 3, 31)),
    ("Website-Statistics-23_24.xlsx", "2023-24", date(2023, 4, 1), date(2024, 3, 31)),
    ("Website-Statistics-24-25.A.xlsx", "2024-25", date(2024, 4, 1), date(2025, 3, 31)),
    ("Website-Statistics-25-26.A.xlsx", "2025-26", date(2025, 4, 1), date(2026, 3, 31)),
]

FIRM_OFFER_COLUMNS = [
    "firm_offer_id",
    "source_period",
    "source_filename",
    "source_sheet",
    "source_excel_row",
    "offeree",
    "offeror",
    "firm_offer_date_raw",
    "firm_offer_date_clean",
    "category",
    "date_quality_status",
    "record_quality_status",
    "quality_notes",
]

OFFERS_RESOLVED_COLUMNS = [
    "resolution_id",
    "source_period",
    "source_filename",
    "source_sheet",
    "source_excel_row",
    "offeree",
    "offeror",
    "result_date_raw",
    "result_date_clean",
    "recommendation_at_announcement",
    "recommendation_at_publication",
    "recommendation_at_end_of_offer_period",
    "rule_9_at_announcement",
    "outcome",
    "date_quality_status",
    "record_quality_status",
    "quality_notes",
]

# One extracted row: output column name -> text value, as written to the CSV.
Record = dict[str, str]


class TableSpecification(TypedDict):
    """Settings for reading one lifecycle worksheet."""

    sheet_name: str
    id_field: str
    id_prefix: str
    output_path: Path
    columns: list[str]
    expected_headers: list[str]
    date_header: str
    date_label: str
    raw_date_field: str
    clean_date_field: str
    text_fields: dict[str, str]


TABLE_SPECIFICATIONS: list[TableSpecification] = [
    {
        "sheet_name": "Firm Offers Announced",
        "id_field": "firm_offer_id",
        "id_prefix": "FIRM",
        "output_path": FIRM_OFFERS_CSV,
        "columns": FIRM_OFFER_COLUMNS,
        "expected_headers": ["Offeree", "Offeror", "Date", "Category"],
        "date_header": "Date",
        "date_label": "Firm offer date",
        "raw_date_field": "firm_offer_date_raw",
        "clean_date_field": "firm_offer_date_clean",
        "text_fields": {
            "Offeree": "offeree",
            "Offeror": "offeror",
            "Category": "category",
        },
    },
    {
        "sheet_name": "Offers Resolved",
        "id_field": "resolution_id",
        "id_prefix": "RES",
        "output_path": OFFERS_RESOLVED_CSV,
        "columns": OFFERS_RESOLVED_COLUMNS,
        "expected_headers": [
            "Offeree",
            "Offeror",
            "Result Date",
            "Recommendation at announcement",
            "Recommendation at publication",
            "Recommendation at end of offer period",
            "Rule 9 at Announcement",
            "Outcome",
        ],
        "date_header": "Result Date",
        "date_label": "Result date",
        "raw_date_field": "result_date_raw",
        "clean_date_field": "result_date_clean",
        "text_fields": {
            "Offeree": "offeree",
            "Offeror": "offeror",
            "Recommendation at announcement": "recommendation_at_announcement",
            "Recommendation at publication": "recommendation_at_publication",
            "Recommendation at end of offer period": "recommendation_at_end_of_offer_period",
            "Rule 9 at Announcement": "rule_9_at_announcement",
            "Outcome": "outcome",
        },
    },
]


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


def text_from_cell(value: object) -> str:
    """Convert a text cell to a string and remove accidental outer whitespace."""
    if value is None:
        return ""
    return str(value).strip()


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


def classify_source_date(
    source_value: object,
    date_label: str,
    source_period: str,
    period_start: date,
    period_end: date,
) -> tuple[str, str, str, str]:
    """Classify one date cell without changing the workbook."""
    raw_value = display_source_value(source_value)

    if blank_cell(source_value):
        return "", "MISSING", "REVIEW_REQUIRED", f"{date_label} is missing."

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

    note = f"{date_label} value could not be interpreted confidently: {raw_value!r}."
    return "", "REVIEW_REQUIRED", "REVIEW_REQUIRED", note


def validate_worksheet_layout(
    worksheet_rows: Sequence[Sequence[object]], expected_headers: list[str]
) -> str:
    """Check that row 2 contains the expected headers in order."""
    if len(worksheet_rows) < HEADER_ROW_NUMBER:
        return "The worksheet has fewer than 2 rows."

    header_row = worksheet_rows[HEADER_ROW_NUMBER - 1]
    header_values = [
        "" if cell is None else str(cell).strip()
        for cell in header_row
    ]
    leading_headers = header_values[: len(expected_headers)]
    if leading_headers != expected_headers:
        return (
            "Header row does not match the expected fields "
            f"{expected_headers}. Found {leading_headers}."
        )

    extra_headers = [
        header for header in header_values[len(expected_headers):]
        if header != ""
    ]
    if extra_headers:
        return f"Unexpected extra header fields: {extra_headers}."
    return ""


def read_worksheet_rows(workbook_path: Path, sheet_name: str) -> list[tuple[object, ...]]:
    """Open one workbook read-only and return the rows for one worksheet."""
    workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    try:
        if sheet_name not in workbook.sheetnames:
            raise RuntimeError(
                f"{workbook_path.name} does not contain the worksheet {sheet_name!r}. "
                f"Worksheets found: {workbook.sheetnames}."
            )
        worksheet = workbook[sheet_name]
        return list(worksheet.iter_rows(values_only=True))
    finally:
        workbook.close()


def extract_table(table_specification: TableSpecification) -> list[Record]:
    """Read one lifecycle table from all six workbooks."""
    sheet_name = table_specification["sheet_name"]
    expected_headers = table_specification["expected_headers"]
    header_positions = {
        header: position for position, header in enumerate(expected_headers)
    }
    date_position = header_positions[table_specification["date_header"]]
    records: list[Record] = []

    for filename, source_period, period_start, period_end in SOURCE_WORKBOOKS:
        workbook_path = RAW_DIRECTORY / filename
        worksheet_rows = read_worksheet_rows(workbook_path, sheet_name)
        layout_error = validate_worksheet_layout(worksheet_rows, expected_headers)
        if layout_error:
            raise RuntimeError(f"{filename} / {sheet_name}: {layout_error}")

        for row_index, row_values in enumerate(worksheet_rows, start=1):
            if row_index <= HEADER_ROW_NUMBER:
                continue
            cells = list(row_values[: len(expected_headers)])
            while len(cells) < len(expected_headers):
                cells.append(None)
            if all(blank_cell(cell) for cell in cells):
                continue

            record: Record = {
                "source_period": source_period,
                "source_filename": filename,
                "source_sheet": sheet_name,
                "source_excel_row": str(row_index),
            }
            for header, output_field in table_specification["text_fields"].items():
                record[output_field] = text_from_cell(cells[header_positions[header]])

            clean_date, date_status, record_status, quality_note = classify_source_date(
                cells[date_position],
                table_specification["date_label"],
                source_period,
                period_start,
                period_end,
            )
            notes: list[str] = []
            if record["offeree"] == "":
                record_status = "REVIEW_REQUIRED"
                notes.append("Offeree name is missing.")
            if record["offeror"] == "":
                record_status = "REVIEW_REQUIRED"
                notes.append("Offeror name is missing.")
            if quality_note:
                notes.append(quality_note)

            record[table_specification["raw_date_field"]] = display_source_value(cells[date_position])
            record[table_specification["clean_date_field"]] = clean_date
            record["date_quality_status"] = date_status
            record["record_quality_status"] = record_status
            record["quality_notes"] = " ".join(notes)
            records.append(record)

    id_field = table_specification["id_field"]
    id_prefix = table_specification["id_prefix"]
    for sequence_number, record in enumerate(records, start=1):
        record[id_field] = f"{id_prefix}{sequence_number:04d}"
    return records


def validate_records(records: list[Record], table_specification: TableSpecification) -> list[str]:
    """Check identifiers, traceability, blank rows, and date format."""
    errors: list[str] = []
    id_field = table_specification["id_field"]
    clean_date_field = table_specification["clean_date_field"]
    record_ids = [record[id_field] for record in records]
    if len(record_ids) != len(set(record_ids)):
        errors.append(f"{table_specification['sheet_name']} IDs are not unique.")

    source_keys = [
        (record["source_filename"], record["source_sheet"], record["source_excel_row"])
        for record in records
    ]
    if len(source_keys) != len(set(source_keys)):
        errors.append(
            f"{table_specification['sheet_name']} source row keys are not unique."
        )

    for record in records:
        text_values = [
            record[output_field]
            for output_field in table_specification["text_fields"].values()
        ]
        raw_date = record[table_specification["raw_date_field"]]
        if all(value.strip() == "" for value in text_values) and raw_date.strip() == "":
            errors.append(f"{record[id_field]} is a completely blank source row.")

        clean_date = record[clean_date_field]
        if clean_date:
            try:
                parsed_date = date.fromisoformat(clean_date)
            except ValueError:
                errors.append(
                    f"{record[id_field]} has a clean date that is not YYYY-MM-DD: {clean_date}."
                )
                continue
            if clean_date != parsed_date.isoformat():
                errors.append(f"{record[id_field]} clean date is not consistently formatted.")
    return errors


def repeated_offeree_names(records: list[Record]) -> list[tuple[str, int]]:
    """Count Offeree names that appear more than once. Names are retained."""
    counts = Counter(record["offeree"] for record in records)
    return sorted(
        [(name, count) for name, count in counts.items() if count > 1],
        key=lambda item: (-item[1], item[0]),
    )


def normalised_offeree_name(offeree_name: str) -> str:
    """Prepare an Offeree name for the descriptive cross-table count."""
    return offeree_name.strip().casefold()


def write_csv(records: list[Record], table_specification: TableSpecification) -> None:
    """Write one processed lifecycle table."""
    OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    with table_specification["output_path"].open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=table_specification["columns"])
        writer.writeheader()
        for record in records:
            writer.writerow(record)


def markdown_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    """Build a simple Markdown table."""
    header_line = "| " + " | ".join(headers) + " |"
    separator_line = "| " + " | ".join("---" for _ in headers) + " |"
    body = ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return "\n".join([header_line, separator_line, *body])


def period_count_table(records: list[Record]) -> str:
    """Count records in workbook order."""
    counts = Counter(record["source_period"] for record in records)
    rows: list[list[object]] = [
        [source_period, counts[source_period]]
        for _filename, source_period, _start, _end in SOURCE_WORKBOOKS
    ]
    return markdown_table(["Annual period", "Records"], rows)


def value_count_table(records: list[Record], field_name: str, heading: str) -> str:
    """Count one categorical field without filtering the values."""
    counts = Counter(record[field_name] if record[field_name] else "(blank)" for record in records)
    rows: list[list[object]] = [
        [value, count]
        for value, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]
    return markdown_table([heading, "Records"], rows)


def review_section(records: list[Record], id_field: str) -> tuple[str, int]:
    """List records that need review. Do not remove them."""
    review_records = [
        record for record in records
        if record["record_quality_status"] == "REVIEW_REQUIRED"
        or record["date_quality_status"] == "REVIEW_REQUIRED"
    ]
    if not review_records:
        return "No REVIEW_REQUIRED records were found.", 0

    rows: list[list[object]] = [
        [
            record[id_field],
            record["offeree"],
            record["source_period"],
            record["source_excel_row"],
            record["quality_notes"],
        ]
        for record in review_records
    ]
    table = markdown_table(
        ["Record ID", "Offeree", "Source period", "Source row", "Issue"],
        rows,
    )
    return table, len(review_records)


def repeated_names_section(records: list[Record]) -> tuple[int, str]:
    """Describe repeated Offeree names without deleting them."""
    repeated_names = repeated_offeree_names(records)
    unique_name_count = len({record["offeree"] for record in records})
    if not repeated_names:
        return unique_name_count, "No Offeree name appears more than once."

    table = markdown_table(
        ["Offeree", "Records"],
        [[name, count] for name, count in repeated_names],
    )
    text = (
        f"{len(repeated_names)} Offeree names appear more than once. "
        "Repeated names were retained.\n\n"
        + table
    )
    return unique_name_count, text


def write_summary(
    firm_offers: list[Record],
    offers_resolved: list[Record],
    checksum_before: dict[str, str],
    checksum_after: dict[str, str],
) -> None:
    """Write the lifecycle extraction summary from the records just created."""
    checksums_match = checksum_before == checksum_after
    firm_review_text, firm_review_count = review_section(firm_offers, "firm_offer_id")
    resolved_review_text, resolved_review_count = review_section(offers_resolved, "resolution_id")
    firm_unique_names, firm_repeated_text = repeated_names_section(firm_offers)
    resolved_unique_names, resolved_repeated_text = repeated_names_section(offers_resolved)

    firm_names = {
        normalised_offeree_name(record["offeree"])
        for record in firm_offers
        if record["offeree"].strip() != ""
    }
    resolved_names = {
        normalised_offeree_name(record["offeree"])
        for record in offers_resolved
        if record["offeree"].strip() != ""
    }
    names_in_both = firm_names & resolved_names
    names_only_in_firm_offers = firm_names - resolved_names
    names_only_in_resolutions = resolved_names - firm_names

    checksum_rows: list[list[object]] = [
        [filename, checksum_before[filename], checksum_after[filename], "Matched"]
        for filename, _period, _start, _end in SOURCE_WORKBOOKS
    ]
    source_file_lines: list[str] = []
    for filename, source_period, _start, _end in SOURCE_WORKBOOKS:
        line = f"- {source_period}: `{filename}`"
        if filename == "Website-Statistics-24-25.A.xlsx":
            line += " (official amended 2024-25 workbook)"
        source_file_lines.append(line)

    summary = f"""# Takeover Lifecycle Extraction Summary

## Purpose

The Firm Offers Announced and Offers Resolved tables were extracted to support later screening of the Offer Periods Commencing candidate population.

These dates are not automatically the dissertation Day 0. A firm-offer date and a result date remain source fields until an announcement date is verified independently. No records were matched to the 477-candidate population, and no candidates were filtered.

Source workbooks:

{chr(10).join(source_file_lines)}

The 2024-25 workbook is the downloaded official amended version described in `RAW_DATA_QUALITY_NOTES.md`.

## Firm Offers Announced

Total records: {len(firm_offers)}.

{period_count_table(firm_offers)}

Unique Category values:

{value_count_table(firm_offers, "category", "Category")}

Unique Offeree names: {firm_unique_names}.

Repeated Offeree names:

{firm_repeated_text}

REVIEW_REQUIRED records: {firm_review_count}.

{firm_review_text}

## Offers Resolved

Total records: {len(offers_resolved)}.

{period_count_table(offers_resolved)}

Unique Outcome values:

{value_count_table(offers_resolved, "outcome", "Outcome")}

Unique Offeree names: {resolved_unique_names}.

Repeated Offeree names:

{resolved_repeated_text}

REVIEW_REQUIRED records: {resolved_review_count}.

{resolved_review_text}

## Cross-Table Descriptive Check

This check compares Offeree names only. The comparison is case-insensitive and ignores leading or trailing whitespace. It does not create matches and it does not use fuzzy matching.

- Offeree names appearing in both Firm Offers Announced and Offers Resolved: {len(names_in_both)}
- Offeree names appearing in Firm Offers Announced but not Offers Resolved: {len(names_only_in_firm_offers)}
- Offeree names appearing in Offers Resolved but not Firm Offers Announced: {len(names_only_in_resolutions)}

## Raw Data Integrity

All six source workbooks were checksummed before extraction and again after the workbooks had been read.

{markdown_table(["Workbook", "SHA-256 before", "SHA-256 after", "Result"], checksum_rows)}

All six before/after SHA-256 checksums matched: {"yes" if checksums_match else "NO"}.

## Next Step

The next stage will compare the 477 Offer Periods Commencing candidates against the lifecycle tables and design a transparent matching/screening process.
"""
    OUTPUT_SUMMARY.write_text(summary, encoding="utf-8")


def confirm_source_files_exist() -> None:
    """Stop before reading if any expected workbook is absent."""
    missing_files = [
        filename
        for filename, _period, _start, _end in SOURCE_WORKBOOKS
        if not (RAW_DIRECTORY / filename).is_file()
    ]
    if missing_files:
        raise RuntimeError(f"Missing source workbooks: {missing_files}")


def main() -> None:
    """Extract both lifecycle tables only when the raw workbooks remain unchanged."""
    confirm_source_files_exist()
    checksum_before = checksums_for_workbooks()

    extracted_tables: list[tuple[TableSpecification, list[Record]]] = []
    for table_specification in TABLE_SPECIFICATIONS:
        records = extract_table(table_specification)
        extracted_tables.append((table_specification, records))

    checksum_after = checksums_for_workbooks()
    if checksum_before != checksum_after:
        print("ERROR: a raw workbook checksum changed during extraction.")
        for filename, _period, _start, _end in SOURCE_WORKBOOKS:
            if checksum_before[filename] != checksum_after[filename]:
                print(f"ERROR: {filename}")
                print(f"  before {checksum_before[filename]}")
                print(f"  after  {checksum_after[filename]}")
        sys.exit(1)

    validation_errors: list[str] = []
    for table_specification, records in extracted_tables:
        validation_errors.extend(validate_records(records, table_specification))
    if validation_errors:
        print("ERROR: lifecycle-table validation failed.")
        for error in validation_errors:
            print(f"ERROR: {error}")
        sys.exit(1)

    for table_specification, records in extracted_tables:
        write_csv(records, table_specification)

    firm_offers = extracted_tables[0][1]
    offers_resolved = extracted_tables[1][1]
    write_summary(firm_offers, offers_resolved, checksum_before, checksum_after)
    print(f"Firm offers written: {len(firm_offers)}")
    print(f"Offers resolved written: {len(offers_resolved)}")
    print(f"Firm offers CSV: {FIRM_OFFERS_CSV}")
    print(f"Offers resolved CSV: {OFFERS_RESOLVED_CSV}")
    print(f"Summary: {OUTPUT_SUMMARY}")
    print("Raw workbook checksums matched.")


if __name__ == "__main__":
    main()
