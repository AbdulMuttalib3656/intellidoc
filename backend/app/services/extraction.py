"""
Document extraction service.

Converts raw uploaded files into a list of "extracted units" — each one will
become a DocumentChunk row. For spreadsheets/CSV, one unit = one data row
(plus a structured dict of column -> value, which is what powers exact-field
search like "find phone number for employee E1023"). For PDFs, one unit =
one paragraph-ish text block per page (via PyMuPDF), so long documents don't
become a single giant unsearchable blob.
"""
from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF
import pandas as pd

from app.core.logging_config import get_logger

logger = get_logger(__name__)


@dataclass
class ExtractedUnit:
    content: str  # human/LLM-readable text representation
    row_data: dict = field(default_factory=dict)  # structured fields, empty for PDF text
    source_location: str = ""  # e.g. "Sheet1, row 5" or "Page 3"


@dataclass
class ExtractionResult:
    units: list[ExtractedUnit]
    metadata: dict


class ExtractionError(Exception):
    pass


def _row_to_text(row: dict) -> str:
    """Render a spreadsheet row as 'Column: value' lines — readable by both
    humans (citations) and the LLM (context), and greppable for exact search."""
    parts = []
    for key, value in row.items():
        if value is None or (isinstance(value, float) and pd.isna(value)):
            continue
        parts.append(f"{key}: {value}")
    return "\n".join(parts)


def extract_spreadsheet(path: str, file_type: str) -> ExtractionResult:
    """Extract every sheet (xlsx/xls) or the single table (csv) into row units."""
    units: list[ExtractedUnit] = []
    sheet_metadata: dict = {}

    try:
        if file_type == "csv":
            df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
            sheets = {"Sheet1": df}
        else:
            sheets = pd.read_excel(path, sheet_name=None, dtype=str, keep_default_na=False, na_values=[""])
    except Exception as exc:  # noqa: BLE001 - we re-raise as our own error type
        raise ExtractionError(f"Failed to parse spreadsheet: {exc}") from exc

    for sheet_name, df in sheets.items():
        df = df.dropna(axis=0, how="all")  # drop fully-empty rows
        df.columns = [str(c).strip() for c in df.columns]
        sheet_metadata[sheet_name] = {"rows": int(len(df)), "columns": list(df.columns)}

        for row_idx, row in df.iterrows():
            row_dict = {col: (None if pd.isna(val) else str(val).strip()) for col, val in row.items()}
            row_dict = {k: v for k, v in row_dict.items() if v not in (None, "")}
            if not row_dict:
                continue
            text = _row_to_text(row_dict)
            # Excel rows are 1-indexed + header row, so +2 gives the spreadsheet row number
            location = f"{sheet_name}, row {row_idx + 2}" if file_type != "csv" else f"row {row_idx + 2}"
            units.append(ExtractedUnit(content=text, row_data=row_dict, source_location=location))

    metadata = {"sheets": sheet_metadata, "total_rows": sum(s["rows"] for s in sheet_metadata.values())}
    return ExtractionResult(units=units, metadata=metadata)


def extract_pdf(path: str) -> ExtractionResult:
    """Extract text per page using PyMuPDF, splitting long pages into paragraph
    chunks so retrieval granularity stays reasonable."""
    units: list[ExtractedUnit] = []
    page_count = 0

    try:
        doc = fitz.open(path)
        page_count = doc.page_count
        for page_index in range(page_count):
            page = doc.load_page(page_index)
            text = page.get_text("text") or ""
            text = text.strip()
            if not text:
                continue

            # Split on blank lines into paragraph-like blocks; merge very short
            # fragments so we don't create noise-chunks of a single word.
            raw_blocks = [b.strip() for b in text.split("\n\n") if b.strip()]
            blocks: list[str] = []
            buffer = ""
            for block in raw_blocks:
                buffer = f"{buffer}\n\n{block}".strip() if buffer else block
                if len(buffer) >= 200:
                    blocks.append(buffer)
                    buffer = ""
            if buffer:
                blocks.append(buffer)
            if not blocks:
                blocks = [text]

            for block in blocks:
                units.append(
                    ExtractedUnit(content=block, row_data={}, source_location=f"Page {page_index + 1}")
                )
        doc.close()
    except Exception as exc:  # noqa: BLE001
        raise ExtractionError(f"Failed to parse PDF: {exc}") from exc

    metadata = {"page_count": page_count, "total_chunks": len(units)}
    return ExtractionResult(units=units, metadata=metadata)


def extract_document(path: str, file_type: str) -> ExtractionResult:
    file_type = file_type.lower()
    if file_type in ("xlsx", "xls", "csv"):
        return extract_spreadsheet(path, file_type)
    if file_type == "pdf":
        return extract_pdf(path)
    raise ExtractionError(f"Unsupported file type: {file_type}")
