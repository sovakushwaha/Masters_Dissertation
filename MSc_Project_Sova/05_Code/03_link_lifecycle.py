"""Link candidate offer periods to firm offers and resolutions.

This is a linkage review. It does not select the dissertation sample and it
does not treat any Takeover Panel date as Day 0. Company names are compared
only after case-folding and whitespace cleanup. No fuzzy matching is used.
"""

from __future__ import annotations

import csv
import hashlib
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from datetime import date
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIRECTORY = PROJECT_ROOT / "04_Clean_Data" / "Takeover_Panel_Candidates"
RAW_DIRECTORY = PROJECT_ROOT / "03_Raw_Data" / "Takeover_Panel_Transaction_Statistics"

CANDIDATE_CSV = OUTPUT_DIRECTORY / "takeover_panel_candidate_population.csv"
FIRM_OFFERS_CSV = OUTPUT_DIRECTORY / "firm_offers_announced.csv"
OFFERS_RESOLVED_CSV = OUTPUT_DIRECTORY / "offers_resolved.csv"
MASTER_CSV = PROJECT_ROOT / "02_Takeover_Events" / "takeover_events_master.csv"

LINKAGE_CSV = OUTPUT_DIRECTORY / "candidate_lifecycle_linkage_review.csv"
UNMATCHED_CSV = OUTPUT_DIRECTORY / "unmatched_lifecycle_names.csv"
SUMMARY_PATH = OUTPUT_DIRECTORY / "LINKAGE_REVIEW_SUMMARY.md"

# A row exactly as csv.DictReader returns it.
CsvRow = dict[str, str]
# A prepared or output row. Values mix source text, parsed dates (or None),
# counts, and links to other rows, so they are typed as Any.
Record = dict[str, Any]

SOURCE_WORKBOOKS = [
    "01_04_2020_to_31_03_2021.xlsx",
    "01_04_2021_to_31_03_2022.xlsx",
    "01_04_2022_to_31_03_2023.xlsx",
    "Website-Statistics-23_24.xlsx",
    "Website-Statistics-24-25.A.xlsx",
    "Website-Statistics-25-26.A.xlsx",
]

PERIOD_ORDER = ["2020-21", "2021-22", "2022-23", "2023-24", "2024-25", "2025-26"]
STATUS_ORDER = [
    "CLEAR_PROGRESSION",
    "NO_FIRM_OFFER",
    "FIRM_OFFER_NO_RESOLUTION",
    "MULTIPLE_LIFECYCLE_RECORDS",
    "SOURCE_RECORD_REVIEW",
    "NAME_MATCH_REVIEW",
]

LINKAGE_COLUMNS = [
    "candidate_id",
    "source_period",
    "offeree",
    "isin",
    "offer_period_start_clean",
    "commencement_type",
    "candidate_record_quality_status",
    "next_candidate_start_same_offeree",
    "firm_offer_match_count",
    "firm_offer_ids",
    "firm_offer_dates",
    "firm_offer_offerors",
    "firm_offer_categories",
    "firm_offer_link_status",
    "resolution_match_count",
    "resolution_ids",
    "resolution_dates",
    "resolution_offerors",
    "resolution_outcomes",
    "resolution_link_status",
    "lifecycle_review_status",
    "lifecycle_review_notes",
]

UNMATCHED_COLUMNS = [
    "source_table",
    "original_offeree",
    "normalised_offeree",
    "record_count",
    "source_periods",
    "source_record_ids",
]


def sha256_checksum(file_path: Path) -> str:
    """Return the SHA-256 checksum of a file without changing it."""
    digest = hashlib.sha256()
    with file_path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def protected_input_files() -> list[Path]:
    """List the input files that this review must leave unchanged."""
    workbook_paths = [RAW_DIRECTORY / filename for filename in SOURCE_WORKBOOKS]
    return [CANDIDATE_CSV, FIRM_OFFERS_CSV, OFFERS_RESOLVED_CSV, MASTER_CSV, *workbook_paths]


def checksums_for_inputs() -> dict[Path, str]:
    """Checksum every protected input file."""
    return {path: sha256_checksum(path) for path in protected_input_files()}


def read_csv_rows(file_path: Path) -> list[CsvRow]:
    """Read a processed CSV into dictionaries."""
    with file_path.open(newline="", encoding="utf-8") as csv_file:
        return list(csv.DictReader(csv_file))


def normalise_offeree_name(offeree_name: str) -> str:
    """Build the comparison form of an Offeree name.

    Case-folding and whitespace cleanup are used only for comparison.
    Suffixes such as plc are retained, and the original name is not rewritten.
    """
    return " ".join(offeree_name.casefold().split())


def parse_clean_date(date_text: str) -> date | None:
    """Parse a YYYY-MM-DD value already stored in a processed CSV."""
    if date_text.strip() == "":
        return None
    return date.fromisoformat(date_text)


def join_fields(values: Iterable[str]) -> str:
    """Join parallel lifecycle values without changing their order."""
    return "; ".join(values)


def firm_offer_link_status(match_count: int) -> str:
    """Classify how many firm offers fall inside one candidate episode."""
    if match_count == 0:
        return "NO_FIRM_OFFER_IN_EPISODE"
    if match_count == 1:
        return "SINGLE_FIRM_OFFER"
    return "MULTIPLE_FIRM_OFFERS"


def resolution_link_status(match_count: int) -> str:
    """Classify how many resolutions fall inside one candidate episode."""
    if match_count == 0:
        return "NO_RESOLUTION_IN_EPISODE"
    if match_count == 1:
        return "SINGLE_RESOLUTION"
    return "MULTIPLE_RESOLUTIONS"


def lifecycle_review_status(candidate: Record, firm_offer_count: int, resolution_count: int) -> str:
    """Assign one review label. This label does not select the final sample."""
    if candidate["record_quality_status"] == "REVIEW_REQUIRED":
        return "SOURCE_RECORD_REVIEW"
    if firm_offer_count > 1 or resolution_count > 1:
        return "MULTIPLE_LIFECYCLE_RECORDS"
    if firm_offer_count == 1 and resolution_count == 1:
        return "CLEAR_PROGRESSION"
    if firm_offer_count == 1 and resolution_count == 0:
        return "FIRM_OFFER_NO_RESOLUTION"
    return "NO_FIRM_OFFER"


def date_is_inside_episode(
    event_date: date, episode_start: date, next_episode_start: date | None
) -> bool:
    """Return True when an event falls in [start, next start)."""
    if event_date < episode_start:
        return False
    if next_episode_start is not None and event_date >= next_episode_start:
        return False
    return True


def prepare_candidates(candidate_rows: list[CsvRow]) -> list[Record]:
    """Add the comparison name and parsed start date. Preserve source text."""
    prepared_rows: list[Record] = []
    for row in candidate_rows:
        prepared_rows.append({
            **row,
            "normalised_offeree": normalise_offeree_name(row["offeree"]),
            "start_date": parse_clean_date(row["offer_period_start_clean"]),
        })
    return prepared_rows


def prepare_lifecycle_rows(
    lifecycle_rows: list[CsvRow], id_field: str, date_field: str
) -> list[Record]:
    """Add the comparison name and parsed cleaned date to one lifecycle table."""
    prepared_rows: list[Record] = []
    for row in lifecycle_rows:
        prepared_rows.append({
            **row,
            "normalised_offeree": normalise_offeree_name(row["offeree"]),
            "event_date": parse_clean_date(row[date_field]),
            "record_id": row[id_field],
        })
    return prepared_rows


def index_by_offeree(lifecycle_rows: list[Record]) -> dict[str, list[Record]]:
    """Group lifecycle records by the comparison form of the Offeree name."""
    grouped_rows: defaultdict[str, list[Record]] = defaultdict(list)
    for row in lifecycle_rows:
        grouped_rows[row["normalised_offeree"]].append(row)
    for rows in grouped_rows.values():
        rows.sort(key=lambda row: (row["event_date"], row["record_id"]))
    return grouped_rows


def build_episode_windows(candidates: list[Record]) -> dict[str, list[Record]]:
    """Set the provisional next-start boundary for each same-name candidate.

    Candidates are ordered by Offer Period Start and then by candidate ID.
    The next start is a technical boundary only, not a research conclusion.
    """
    grouped_candidates: defaultdict[str, list[Record]] = defaultdict(list)
    for candidate in candidates:
        grouped_candidates[candidate["normalised_offeree"]].append(candidate)

    for same_name_candidates in grouped_candidates.values():
        same_name_candidates.sort(key=lambda row: (row["start_date"], row["candidate_id"]))
        for index, candidate in enumerate(same_name_candidates):
            next_candidate = (
                same_name_candidates[index + 1]
                if index + 1 < len(same_name_candidates)
                else None
            )
            candidate["next_candidate"] = next_candidate
            candidate["same_name_candidates"] = same_name_candidates
    return grouped_candidates


def select_episode_records(candidate: Record, lifecycle_rows: list[Record]) -> list[Record]:
    """Return same-name records inside this candidate's provisional episode."""
    episode_start = candidate["start_date"]
    next_candidate = candidate["next_candidate"]
    next_start = None if next_candidate is None else next_candidate["start_date"]
    if episode_start == next_start:
        # into only one of them.
        return []

    return [
        row for row in lifecycle_rows
        if date_is_inside_episode(row["event_date"], episode_start, next_start)
    ]


def negative_gap_notes(
    candidate: Record,
    lifecycle_rows: list[Record],
    assigned_candidate_ids: dict[str, str],
    record_label: str,
) -> list[str]:
    """Describe same-name records dated before this Offer Period Start."""
    notes: list[str] = []
    for row in lifecycle_rows:
        day_gap = (row["event_date"] - candidate["start_date"]).days
        if day_gap >= 0:
            continue
        assigned_candidate_id = assigned_candidate_ids.get(row["record_id"])
        if assigned_candidate_id:
            location = f"It remains linked to {assigned_candidate_id}."
        else:
            location = "It does not fall inside an earlier candidate episode."
        notes.append(
            f"Negative {record_label} gap retained: {row['record_id']} "
            f"dated {row['event_date'].isoformat()} is {day_gap} days before "
            f"this Offer Period Start. {location}"
        )
    return notes


def shared_start_note(candidate: Record) -> str:
    """Flag a same-day boundary instead of forcing records into one episode."""
    next_candidate = candidate["next_candidate"]
    if next_candidate is None or next_candidate["start_date"] != candidate["start_date"]:
        return ""
    return (
        f"Another candidate for this Offeree, {next_candidate['candidate_id']}, "
        "starts on the same date. Lifecycle records on that date are not forced "
        "into one episode."
    )


def build_linkage_row(
    candidate: Record,
    firm_offers_for_name: list[Record],
    resolutions_for_name: list[Record],
    firm_assignment: dict[str, str],
    resolution_assignment: dict[str, str],
) -> Record:
    """Build one review row. Matching records are retained, not chosen between."""
    matched_firm_offers = select_episode_records(candidate, firm_offers_for_name)
    matched_resolutions = select_episode_records(candidate, resolutions_for_name)
    firm_offer_count = len(matched_firm_offers)
    resolution_count = len(matched_resolutions)
    next_candidate = candidate["next_candidate"]

    notes: list[str] = []
    if candidate["record_quality_status"] == "REVIEW_REQUIRED":
        source_note = candidate["quality_notes"].strip()
        notes.append(
            "Candidate record_quality_status is REVIEW_REQUIRED. "
            + (source_note + " " if source_note else "")
            + "Offer Period Start, firm-offer dates, and result dates are not dissertation Day 0."
        )
    boundary_note = shared_start_note(candidate)
    if boundary_note:
        notes.append(boundary_note)
    notes.extend(negative_gap_notes(
        candidate, firm_offers_for_name, firm_assignment, "firm-offer"
    ))
    notes.extend(negative_gap_notes(
        candidate, resolutions_for_name, resolution_assignment, "resolution"
    ))
    if firm_offer_count == 0 and resolution_count > 0:
        notes.append("At least one resolution falls in this episode, but no firm offer does.")

    return {
        "candidate_id": candidate["candidate_id"],
        "source_period": candidate["source_period"],
        "offeree": candidate["offeree"],
        "isin": candidate["isin"],
        "offer_period_start_clean": candidate["offer_period_start_clean"],
        "commencement_type": candidate["commencement_type"],
        "candidate_record_quality_status": candidate["record_quality_status"],
        "next_candidate_start_same_offeree": (
            "" if next_candidate is None else next_candidate["start_date"].isoformat()
        ),
        "firm_offer_match_count": firm_offer_count,
        "firm_offer_ids": join_fields([row["record_id"] for row in matched_firm_offers]),
        "firm_offer_dates": join_fields([row["event_date"].isoformat() for row in matched_firm_offers]),
        "firm_offer_offerors": join_fields([row["offeror"] for row in matched_firm_offers]),
        "firm_offer_categories": join_fields([row["category"] for row in matched_firm_offers]),
        "firm_offer_link_status": firm_offer_link_status(firm_offer_count),
        "resolution_match_count": resolution_count,
        "resolution_ids": join_fields([row["record_id"] for row in matched_resolutions]),
        "resolution_dates": join_fields([row["event_date"].isoformat() for row in matched_resolutions]),
        "resolution_offerors": join_fields([row["offeror"] for row in matched_resolutions]),
        "resolution_outcomes": join_fields([row["outcome"] for row in matched_resolutions]),
        "resolution_link_status": resolution_link_status(resolution_count),
        "lifecycle_review_status": lifecycle_review_status(
            candidate, firm_offer_count, resolution_count
        ),
        "lifecycle_review_notes": " ".join(notes),
    }


def link_candidates(
    candidates: list[Record],
    firm_offers_by_name: dict[str, list[Record]],
    resolutions_by_name: dict[str, list[Record]],
) -> tuple[list[Record], dict[str, str], dict[str, str]]:
    """Create one linkage row for every candidate, in candidate-ID order."""
    firm_assignment: dict[str, str] = {}
    resolution_assignment: dict[str, str] = {}
    for candidate in candidates:
        for firm_offer in select_episode_records(
            candidate, firm_offers_by_name.get(candidate["normalised_offeree"], [])
        ):
            firm_assignment.setdefault(firm_offer["record_id"], candidate["candidate_id"])
        for resolution in select_episode_records(
            candidate, resolutions_by_name.get(candidate["normalised_offeree"], [])
        ):
            resolution_assignment.setdefault(resolution["record_id"], candidate["candidate_id"])

    linkage_rows: list[Record] = []
    for candidate in sorted(candidates, key=lambda row: row["candidate_id"]):
        linkage_rows.append(build_linkage_row(
            candidate,
            firm_offers_by_name.get(candidate["normalised_offeree"], []),
            resolutions_by_name.get(candidate["normalised_offeree"], []),
            firm_assignment,
            resolution_assignment,
        ))
    return linkage_rows, firm_assignment, resolution_assignment


def unmatched_name_rows(
    lifecycle_rows: list[Record], candidate_names: set[str], source_table: str, id_field: str
) -> list[Record]:
    """List lifecycle Offeree spellings with no exact candidate-name match."""
    grouped_rows: defaultdict[tuple[str, str, str], list[Record]] = defaultdict(list)
    for row in lifecycle_rows:
        if row["normalised_offeree"] in candidate_names:
            continue
        grouped_rows[(source_table, row["offeree"], row["normalised_offeree"])].append(row)

    unmatched_rows: list[Record] = []
    for (table_name, original_name, normalised_name), rows in grouped_rows.items():
        periods = [
            period for period in PERIOD_ORDER
            if any(row["source_period"] == period for row in rows)
        ]
        record_ids = sorted(row[id_field] for row in rows)
        unmatched_rows.append({
            "source_table": table_name,
            "original_offeree": original_name,
            "normalised_offeree": normalised_name,
            "record_count": len(rows),
            "source_periods": "; ".join(periods),
            "source_record_ids": "; ".join(record_ids),
        })
    unmatched_rows.sort(key=lambda row: (row["source_table"], row["normalised_offeree"], row["original_offeree"]))
    return unmatched_rows


def validate_linkage(
    candidates: list[Record],
    linkage_rows: list[Record],
    firm_offers: list[Record],
    resolutions: list[Record],
    firm_assignment: dict[str, str],
    resolution_assignment: dict[str, str],
) -> list[str]:
    """Check row coverage, identifier integrity, and episode assignment."""
    errors: list[str] = []
    if len(linkage_rows) != 477:
        errors.append(f"Expected 477 linkage rows, found {len(linkage_rows)}.")

    candidate_ids = [row["candidate_id"] for row in candidates]
    linkage_ids = [row["candidate_id"] for row in linkage_rows]
    if len(linkage_ids) != len(set(linkage_ids)):
        errors.append("candidate_id values are not unique in the linkage review.")
    if set(linkage_ids) != set(candidate_ids):
        errors.append("The linkage review does not contain every candidate exactly once.")

    firm_ids = {row["firm_offer_id"] for row in firm_offers}
    resolution_ids = {row["resolution_id"] for row in resolutions}
    for row in linkage_rows:
        listed_firm_ids = [value for value in row["firm_offer_ids"].split("; ") if value]
        listed_resolution_ids = [value for value in row["resolution_ids"].split("; ") if value]
        if len(listed_firm_ids) != int(row["firm_offer_match_count"]):
            errors.append(f"{row['candidate_id']} firm-offer count does not match the ID list.")
        if len(listed_resolution_ids) != int(row["resolution_match_count"]):
            errors.append(f"{row['candidate_id']} resolution count does not match the ID list.")
        unknown_firm_ids = [record_id for record_id in listed_firm_ids if record_id not in firm_ids]
        unknown_resolution_ids = [
            record_id for record_id in listed_resolution_ids if record_id not in resolution_ids
        ]
        if unknown_firm_ids:
            errors.append(f"{row['candidate_id']} cites unknown firm-offer IDs: {unknown_firm_ids}.")
        if unknown_resolution_ids:
            errors.append(f"{row['candidate_id']} cites unknown resolution IDs: {unknown_resolution_ids}.")

    firm_id_counts: Counter[str] = Counter()
    for row in linkage_rows:
        for record_id in [value for value in row["firm_offer_ids"].split("; ") if value]:
            firm_id_counts[record_id] += 1
    resolution_id_counts: Counter[str] = Counter()
    for row in linkage_rows:
        for record_id in [value for value in row["resolution_ids"].split("; ") if value]:
            resolution_id_counts[record_id] += 1
    repeated_firm_ids = [record_id for record_id, count in firm_id_counts.items() if count > 1]
    repeated_resolution_ids = [record_id for record_id, count in resolution_id_counts.items() if count > 1]
    if repeated_firm_ids:
        errors.append(f"Firm offers were assigned to more than one candidate: {repeated_firm_ids}.")
    if repeated_resolution_ids:
        errors.append(f"Resolutions were assigned to more than one candidate: {repeated_resolution_ids}.")
    return errors


def write_csv(file_path: Path, fieldnames: list[str], rows: list[Record]) -> None:
    """Write one new review CSV."""
    with file_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def markdown_table(headers: list[str], rows: Sequence[Sequence[object]]) -> str:
    """Build a simple Markdown table."""
    header_line = "| " + " | ".join(headers) + " |"
    separator_line = "| " + " | ".join("---" for _ in headers) + " |"
    body = ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return "\n".join([header_line, separator_line, *body])


def percentage_with_firm_offer(with_firm_offer: int, total_candidates: int) -> str:
    """Format the share of candidates with at least one firm offer in episode."""
    if total_candidates == 0:
        return "0.0%"
    return f"{(with_firm_offer / total_candidates) * 100:.1f}%"


def repeated_offeree_section(
    candidates: list[Record], linkage_by_id: dict[str, Record]
) -> tuple[int, str]:
    """Describe every comparison name that has more than one candidate."""
    grouped_candidates: defaultdict[str, list[Record]] = defaultdict(list)
    for candidate in candidates:
        grouped_candidates[candidate["normalised_offeree"]].append(candidate)

    repeated_groups: list[tuple[str, list[Record]]] = []
    for normalised_name, same_name_candidates in grouped_candidates.items():
        if len(same_name_candidates) > 1:
            ordered_candidates = sorted(
                same_name_candidates,
                key=lambda row: (row["start_date"], row["candidate_id"]),
            )
            repeated_groups.append((normalised_name, ordered_candidates))
    repeated_groups.sort(key=lambda item: item[0])

    sections: list[str] = []
    for normalised_name, ordered_candidates in repeated_groups:
        original_names: list[str] = []
        for candidate in ordered_candidates:
            if candidate["offeree"] not in original_names:
                original_names.append(candidate["offeree"])
        rows: list[list[object]] = []
        for candidate in ordered_candidates:
            linkage_row = linkage_by_id[candidate["candidate_id"]]
            rows.append([
                candidate["candidate_id"],
                candidate["offer_period_start_clean"],
                linkage_row["firm_offer_match_count"],
                linkage_row["resolution_match_count"],
            ])
        heading = " / ".join(original_names)
        sections.append(
            f"### {heading}\n\nComparison name: `{normalised_name}`\n\n"
            + markdown_table(
                ["Candidate ID", "Offer Period Start", "Firm offers in episode", "Resolutions in episode"],
                rows,
            )
        )
    if not sections:
        return 0, "No Offeree comparison name has more than one candidate."
    return len(repeated_groups), "\n\n".join(sections)


def write_summary(
    candidates: list[Record],
    linkage_rows: list[Record],
    unmatched_rows: list[Record],
    checksums_match: bool,
) -> None:
    """Write the linkage review summary from the rows just created."""
    status_counts: Counter[str] = Counter(
        row["lifecycle_review_status"] for row in linkage_rows
    )
    firm_count_groups: Counter[int] = Counter(
        int(row["firm_offer_match_count"]) for row in linkage_rows
    )
    resolution_count_groups: Counter[int] = Counter(
        int(row["resolution_match_count"]) for row in linkage_rows
    )
    linkage_by_id: dict[str, Record] = {row["candidate_id"]: row for row in linkage_rows}

    commencement_groups: defaultdict[str, list[Record]] = defaultdict(list)
    for row in linkage_rows:
        commencement_groups[row["commencement_type"]].append(row)
    commencement_rows: list[list[object]] = []
    for commencement_type, rows in sorted(
        commencement_groups.items(),
        key=lambda item: (-len(item[1]), item[0]),
    ):
        with_firm_offer = sum(1 for row in rows if int(row["firm_offer_match_count"]) >= 1)
        without_firm_offer = len(rows) - with_firm_offer
        commencement_rows.append([
            commencement_type if commencement_type else "(blank)",
            len(rows),
            with_firm_offer,
            without_firm_offer,
            percentage_with_firm_offer(with_firm_offer, len(rows)),
        ])

    status_rows: list[list[object]] = [[status, status_counts[status]] for status in STATUS_ORDER]
    firm_rows: list[list[object]] = [
        ["Zero firm offers", sum(count for matches, count in firm_count_groups.items() if matches == 0)],
        ["One firm offer", sum(count for matches, count in firm_count_groups.items() if matches == 1)],
        ["Multiple firm offers", sum(count for matches, count in firm_count_groups.items() if matches > 1)],
    ]
    resolution_rows: list[list[object]] = [
        ["Zero resolutions", sum(count for matches, count in resolution_count_groups.items() if matches == 0)],
        ["One resolution", sum(count for matches, count in resolution_count_groups.items() if matches == 1)],
        ["Multiple resolutions", sum(count for matches, count in resolution_count_groups.items() if matches > 1)],
    ]

    repeated_name_count, repeated_text = repeated_offeree_section(candidates, linkage_by_id)
    unmatched_names = {row["normalised_offeree"] for row in unmatched_rows}
    hydrogen = linkage_by_id["CAND0070"]
    multiple_rows = [
        row for row in linkage_rows
        if row["lifecycle_review_status"] == "MULTIPLE_LIFECYCLE_RECORDS"
    ]
    if multiple_rows:
        multiple_table = markdown_table(
            ["Candidate ID", "Offeree", "Offer Period Start", "Firm offers", "Resolutions", "Firm-offer IDs", "Resolution IDs"],
            [[
                row["candidate_id"],
                row["offeree"],
                row["offer_period_start_clean"],
                row["firm_offer_match_count"],
                row["resolution_match_count"],
                row["firm_offer_ids"],
                row["resolution_ids"],
            ] for row in multiple_rows],
        )
    else:
        multiple_table = "No candidates were classified as MULTIPLE_LIFECYCLE_RECORDS."

    summary = f"""# Lifecycle Linkage Review Summary

## Purpose

This step links each Offer Periods Commencing candidate to later Firm Offers Announced and Offers Resolved records for the same Offeree.

The link uses a provisional episode. The episode begins on the candidate's Offer Period Start. Where the same Offeree has a later candidate, that later start is only a technical boundary. It is not a research conclusion.

This is not the final dissertation sample. Offer Period Start, firm-offer dates, and result dates have not been accepted as Day 0. No candidate was deleted.

Names are compared after converting them to lowercase, trimming outer whitespace, and collapsing repeated internal spaces. Words such as plc, limited, group, holdings, and trust are retained. No fuzzy matching is used.

## Candidate Population

Total candidates: {len(linkage_rows)}.

## Lifecycle Status Counts

{markdown_table(["Lifecycle review status", "Candidates"], status_rows)}

NAME_MATCH_REVIEW is not assigned in this step. Visually similar names are not inferred automatically. Names with no exact comparison match are listed separately for later manual inspection.

Candidates with more than one firm offer or more than one resolution inside the episode:

{multiple_table}

## Firm-Offer Linkage

{markdown_table(["Linkage", "Candidates"], firm_rows)}

## Resolution Linkage

{markdown_table(["Linkage", "Candidates"], resolution_rows)}

## Commencement Type versus Progression

A candidate is counted as progressing when its episode contains at least one firm offer. This table does not exclude any commencement type.

{markdown_table(
    ["Commencement Type", "Candidates", "With at least one firm offer", "Without a firm offer", "Percentage with a firm offer"],
    commencement_rows,
)}

## Repeated Offerees

{repeated_name_count} Offeree comparison names have more than one Offer Periods Commencing candidate. Different capitalisation of the same comparison name is kept together. No repeated company was deleted.

{repeated_text}

## Unmatched Lifecycle Names

{len(unmatched_names)} unique Offeree comparison names appear in Firm Offers Announced or Offers Resolved and have no exact match to a candidate name.

The review file contains {len(unmatched_rows)} rows because each source table and original spelling is listed separately. These names have not been fuzzy-matched.

## Known Review Record

CAND0070, {hydrogen["offeree"]}, has candidate record status {hydrogen["candidate_record_quality_status"]}. Its lifecycle review status is {hydrogen["lifecycle_review_status"]}.

Offer Period Start remains {hydrogen["offer_period_start_clean"]}. That date falls outside the stated 2020-21 reporting period and is not treated as Day 0. The source date was not corrected.

The next same-name candidate start is {hydrogen["next_candidate_start_same_offeree"] or "(none)"}. Firm offers inside this episode: {hydrogen["firm_offer_match_count"]}. Resolutions inside this episode: {hydrogen["resolution_match_count"]}.

Review note: {hydrogen["lifecycle_review_notes"]}

## Integrity

The candidate population, firm-offer table, resolution table, event master file, and six raw workbooks were checksummed before and after this review.

All protected input checksums matched: {"yes" if checksums_match else "NO"}.

## Next Step

The next stage will manually review ambiguous, repeated, and unmatched lifecycle cases and then define which classes of takeover events are eligible for the dissertation sample.
"""
    SUMMARY_PATH.write_text(summary, encoding="utf-8")


def main() -> None:
    """Build the linkage review without changing the input datasets."""
    checksum_before = checksums_for_inputs()
    candidates = prepare_candidates(read_csv_rows(CANDIDATE_CSV))
    firm_offers = prepare_lifecycle_rows(
        read_csv_rows(FIRM_OFFERS_CSV), "firm_offer_id", "firm_offer_date_clean"
    )
    resolutions = prepare_lifecycle_rows(
        read_csv_rows(OFFERS_RESOLVED_CSV), "resolution_id", "result_date_clean"
    )
    build_episode_windows(candidates)

    firm_offers_by_name = index_by_offeree(firm_offers)
    resolutions_by_name = index_by_offeree(resolutions)
    linkage_rows, firm_assignment, resolution_assignment = link_candidates(
        candidates, firm_offers_by_name, resolutions_by_name
    )

    candidate_names = {candidate["normalised_offeree"] for candidate in candidates}
    unmatched_rows = unmatched_name_rows(
        firm_offers, candidate_names, "Firm Offers Announced", "firm_offer_id"
    )
    unmatched_rows.extend(unmatched_name_rows(
        resolutions, candidate_names, "Offers Resolved", "resolution_id"
    ))

    validation_errors = validate_linkage(
        candidates, linkage_rows, firm_offers, resolutions, firm_assignment, resolution_assignment
    )
    if validation_errors:
        print("ERROR: linkage validation failed.")
        for error in validation_errors:
            print(f"ERROR: {error}")
        sys.exit(1)

    checksum_after_reading = checksums_for_inputs()
    if checksum_before != checksum_after_reading:
        print("ERROR: an input file checksum changed while the files were being read.")
        sys.exit(1)

    write_csv(LINKAGE_CSV, LINKAGE_COLUMNS, linkage_rows)
    write_csv(UNMATCHED_CSV, UNMATCHED_COLUMNS, unmatched_rows)
    checksum_after_writing = checksums_for_inputs()
    checksums_match = checksum_before == checksum_after_writing
    if not checksums_match:
        print("ERROR: an input file checksum changed during linkage output writing.")
        sys.exit(1)

    write_summary(candidates, linkage_rows, unmatched_rows, checksums_match)
    print(f"Linkage rows: {len(linkage_rows)}")
    print(f"Unmatched name rows: {len(unmatched_rows)}")
    print(f"Linkage CSV: {LINKAGE_CSV}")
    print(f"Unmatched CSV: {UNMATCHED_CSV}")
    print(f"Summary: {SUMMARY_PATH}")
    print("Input checksums matched.")


if __name__ == "__main__":
    main()
