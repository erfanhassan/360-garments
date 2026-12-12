from dataclasses import dataclass, field
import csv
import io
import re
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
import pdfplumber
from pypdf import PdfReader


EXCEL_ERROR_TOKENS = {
    "#DIV/0!",
    "#REF!",
    "#VALUE!",
    "#N/A",
    "#NAME?",
    "#NUM!",
    "#NULL!",
    "N/A",
    "#ERROR!",
}

# Known header keywords across all 11 RMG factory modules
HEADER_KEYWORDS = {
    "date", "line", "line no", "buyer", "style", "style no", "style id", "po", "po no",
    "po number", "order", "order qty", "cut", "cutting", "sewing", "output", "target",
    "smv", "manpower", "efficiency", "eff", "dhu", "reject", "alter", "finishing",
    "ship", "shipped", "shipment", "fob", "cm", "lc", "invoice", "rmks", "remarks",
    "npt", "reason", "minutes", "min", "operator", "absent", "present", "enrolled",
    "leave", "late", "ot", "overtime", "hours", "cost", "pass", "gate", "in/out",
    "qty", "return", "unit", "company", "bearer", "description", "item", "received",
    "issued", "balance", "sample", "status", "merchandiser", "department", "section",
}

# Columns whose blank cells inherit the value from the row above in garment print sheets
FORWARD_FILL_HEADER_PATTERNS = [
    re.compile(r"\bline\b", re.IGNORECASE),
    re.compile(r"\bbuyer\b", re.IGNORECASE),
    re.compile(r"\bstyle\b", re.IGNORECASE),
    re.compile(r"\bdepartment\b|\bdept\b", re.IGNORECASE),
    re.compile(r"\bsection\b", re.IGNORECASE),
]

# Embedded summary row patterns that must be filtered out to prevent double-counting
SUMMARY_ROW_RE = re.compile(
    r"^\s*(?:"
    r"g\.?\s*total|"
    r"grand\s*total|"
    r"sub[\s\-]*total|"
    r"month\s*wise\s*(?:grand\s*)?total|"
    r"line\s*(?:wise\s*)?total|"
    r"buyer\s*(?:wise\s*)?total|"
    r"floor\s*(?:wise\s*)?total|"
    r"section\s*(?:wise\s*)?total|"
    r"unit\s*(?:wise\s*)?total|"
    r"all\s*total|"
    r"total\s*:?"
    r")\b",
    re.IGNORECASE,
)

SUBHEADER_HINTS = {
    "qty", "pcs", "pcs.", "%", "pct", "bdt", "usd", "in", "out", "return",
    "hours", "hrs", "min", "mins", "no", "no.", "id", "date", "value", "amount",
    "target", "actual", "ok", "reject", "alter", "total", "balance",
}


@dataclass
class CleanerStats:
    banner_rows_skipped: int = 0
    multi_row_headers_merged: bool = False
    error_cells_stripped: int = 0
    summary_rows_filtered: int = 0
    forward_filled_cells: int = 0
    empty_rows_dropped: int = 0
    total_raw_rows: int = 0
    cleaned_rows_count: int = 0


@dataclass
class CleanedSheetResult:
    headers: List[str]
    rows: List[Dict[str, Any]]
    stats: CleanerStats = field(default_factory=CleanerStats)
    warnings: List[str] = field(default_factory=list)


def _clean_cell_value(val: Any, stats: CleanerStats) -> Any:
    if val is None:
        return None
    if isinstance(val, str):
        stripped = val.strip()
        if not stripped:
            return None
        if stripped.upper() in EXCEL_ERROR_TOKENS:
            stats.error_cells_stripped += 1
            return None
        return stripped
    return val


def _score_header_row(row: List[Any]) -> float:
    non_empty = [str(c).strip() for c in row if c is not None and str(c).strip() != ""]
    if len(non_empty) < 2:
        return 0.0
    keyword_hits = 0
    numeric_cells = 0
    for cell in non_empty:
        lower = re.sub(r"[\._\-/]+", " ", cell.lower()).strip()
        if re.fullmatch(r"-?\d+(\.\d+)?%?", lower):
            numeric_cells += 1
            continue
        if lower in HEADER_KEYWORDS or any(kw in lower for kw in HEADER_KEYWORDS if len(kw) >= 3):
            keyword_hits += 1
    # Penalize rows that are mostly numbers (data rows) or single banner titles
    if numeric_cells > len(non_empty) / 2:
        return 0.0
    return keyword_hits * 2.5 + len(non_empty) * 0.4


def _is_subheader_row(parent_row: List[Any], candidate_row: List[Any]) -> bool:
    """Detect whether the row immediately below the header is a 2nd-level merged header row."""
    non_empty = [str(c).strip() for c in candidate_row if c is not None and str(c).strip() != ""]
    if not non_empty:
        return False
    # If row contains mostly numbers or dates, it's a data row, not a subheader
    data_like = 0
    hint_hits = 0
    for cell in non_empty:
        lower = cell.lower().strip()
        if re.fullmatch(r"-?\d[\d,\.]*%?", lower) or re.match(r"^\d{1,4}[-/]\d{1,2}[-/]\d{1,4}$", lower):
            data_like += 1
        elif lower in SUBHEADER_HINTS or any(h in lower for h in ("qty", "pcs", "%", "hrs", "min", "usd", "bdt", "date")):
            hint_hits += 1
    if data_like > 0:
        return False
    # Also check if parent_row had gaps where candidate_row has values
    parent_blanks_filled = sum(
        1
        for p, c in zip(parent_row, candidate_row)
        if (p is None or str(p).strip() == "") and (c is not None and str(c).strip() != "")
    )
    return hint_hits >= 1 or parent_blanks_filled >= 2


def _merge_header_rows(row1: List[Any], row2: List[Any]) -> List[str]:
    width = max(len(row1), len(row2))
    r1 = list(row1) + [None] * (width - len(row1))
    r2 = list(row2) + [None] * (width - len(row2))

    # Forward-fill merged parent header cells horizontally across spanned columns
    filled_r1: List[str] = []
    last_parent = ""
    for idx in range(width):
        p = str(r1[idx]).strip() if r1[idx] is not None else ""
        c = str(r2[idx]).strip() if r2[idx] is not None else ""
        if p:
            last_parent = p
            filled_r1.append(p)
        elif c and last_parent:
            filled_r1.append(last_parent)
        else:
            filled_r1.append("")

    merged: List[str] = []
    for p, c in zip(filled_r1, r2):
        c_str = str(c).strip() if c is not None else ""
        if p and c_str and p.lower() != c_str.lower():
            merged.append(f"{p} {c_str}".strip())
        elif p:
            merged.append(p)
        elif c_str:
            merged.append(c_str)
        else:
            merged.append("")
    return _deduplicate_headers(merged)


def _deduplicate_headers(raw_headers: List[str]) -> List[str]:
    seen: Dict[str, int] = {}
    result: List[str] = []
    for idx, h in enumerate(raw_headers):
        clean = re.sub(r"\s+", " ", (h or "").strip())
        if not clean:
            clean = f"col_{idx + 1}"
        if clean in seen:
            seen[clean] += 1
            result.append(f"{clean}_{seen[clean]}")
        else:
            seen[clean] = 1
            result.append(clean)
    return result


def _is_summary_row(row_vals: List[Any]) -> bool:
    for val in row_vals[:5]:
        if val is None:
            continue
        text = str(val).strip()
        if text and SUMMARY_ROW_RE.match(text):
            return True
    # Also catch any cell explicitly saying "MONTH WISE GRAND TOTAL" or "GRAND TOTAL"
    for val in row_vals:
        if val is None:
            continue
        upper = str(val).strip().upper()
        if upper in {"TOTAL", "SUBTOTAL", "SUB TOTAL", "G. TOTAL", "G.TOTAL", "GRAND TOTAL", "MONTH WISE GRAND TOTAL"}:
            return True
    return False


def _should_forward_fill(header: str) -> bool:
    return any(p.search(header) for p in FORWARD_FILL_HEADER_PATTERNS)


def clean_tabular_matrix(raw_matrix: List[List[Any]]) -> CleanedSheetResult:
    """
    Garment Print-Sheet Cleaner operating on any 2D cell matrix (from CSV, Excel, or PDF):
    1. Skips banner/title rows
    2. Merges multi-row headers
    3. Strips Excel error literals (#DIV/0!, #REF!, #VALUE!, etc.)
    4. Filters out embedded TOTAL / SUBTOTAL / G. TOTAL / MONTH WISE GRAND TOTAL rows
    5. Forward-fills blank inherited LINE NO., BUYER, STYLE cells
    """
    stats = CleanerStats(total_raw_rows=len(raw_matrix))
    warnings: List[str] = []

    if not raw_matrix:
        return CleanedSheetResult(headers=[], rows=[], stats=stats, warnings=["Empty input sheet"])

    # Normalize row widths
    max_cols = max((len(r) for r in raw_matrix), default=0)
    if max_cols == 0:
        return CleanedSheetResult(headers=[], rows=[], stats=stats, warnings=["No columns detected"])

    # 1. Detect true header row among first 20 rows
    scan_limit = min(20, len(raw_matrix))
    best_idx = 0
    best_score = -1.0
    for idx in range(scan_limit):
        score = _score_header_row(raw_matrix[idx])
        if score > best_score:
            best_score = score
            best_idx = idx

    stats.banner_rows_skipped = best_idx
    header_row = raw_matrix[best_idx]
    data_start_idx = best_idx + 1

    # 2. Check for multi-row merged headers
    if data_start_idx < len(raw_matrix) and _is_subheader_row(header_row, raw_matrix[data_start_idx]):
        headers = _merge_header_rows(header_row, raw_matrix[data_start_idx])
        stats.multi_row_headers_merged = True
        data_start_idx += 1
    else:
        raw_h = [str(c).strip() if c is not None else "" for c in header_row]
        headers = _deduplicate_headers(raw_h)

    ffill_indices = {i for i, h in enumerate(headers) if _should_forward_fill(h)}
    last_seen_ffill: Dict[int, Any] = {}
    cleaned_rows: List[Dict[str, Any]] = []

    for raw_row in raw_matrix[data_start_idx:]:
        padded = list(raw_row) + [None] * max(0, len(headers) - len(raw_row))
        cleaned_vals = [_clean_cell_value(v, stats) for v in padded[: len(headers)]]

        # Skip completely empty rows
        if all(v is None for v in cleaned_vals):
            stats.empty_rows_dropped += 1
            continue

        # Filter embedded TOTAL / SUBTOTAL / GRAND TOTAL summary rows BEFORE forward-fill
        if _is_summary_row(cleaned_vals):
            stats.summary_rows_filtered += 1
            continue

        # Forward-fill blank inherited LINE NO., BUYER, STYLE cells
        for col_idx in ffill_indices:
            if cleaned_vals[col_idx] is not None:
                last_seen_ffill[col_idx] = cleaned_vals[col_idx]
            elif col_idx in last_seen_ffill:
                cleaned_vals[col_idx] = last_seen_ffill[col_idx]
                stats.forward_filled_cells += 1

        row_dict = {headers[i]: cleaned_vals[i] for i in range(len(headers))}
        cleaned_rows.append(row_dict)

    stats.cleaned_rows_count = len(cleaned_rows)
    return CleanedSheetResult(headers=headers, rows=cleaned_rows, stats=stats, warnings=warnings)


def parse_file_bytes_to_matrix(filename: str, content: bytes) -> Tuple[List[List[Any]], List[str]]:
    """Read .csv, .xlsx, .xls, or .pdf bytes into a 2D cell matrix."""
    lower = filename.lower()
    warnings: List[str] = []

    if lower.endswith(".csv"):
        text = content.decode("utf-8-sig", errors="replace")
        reader = csv.reader(io.StringIO(text))
        return [list(row) for row in reader], warnings

    if lower.endswith(".xlsx"):
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
        ws = wb.active
        # Unmerge cell ranges in-memory by copying top-left value across horizontal merged header spans
        merged_ranges = list(ws.merged_cells.ranges)
        matrix = [list(row) for row in ws.iter_rows(values_only=True)]
        for mrange in merged_ranges:
            top_val = matrix[mrange.min_row - 1][mrange.min_col - 1]
            # Propagate merged values for top header/group columns
            for r in range(mrange.min_row - 1, mrange.max_row):
                for c in range(mrange.min_col - 1, mrange.max_col):
                    if matrix[r][c] is None:
                        matrix[r][c] = top_val
        return matrix, warnings

    if lower.endswith(".xls"):
        import xlrd

        book = xlrd.open_workbook(file_contents=content)
        sheet = book.sheet_by_index(0)
        matrix = []
        for r in range(sheet.nrows):
            matrix.append([sheet.cell_value(r, c) for c in range(sheet.ncols)])
        return matrix, warnings

    if lower.endswith(".pdf"):
        matrix: List[List[Any]] = []
        try:
            with pdfplumber.open(io.BytesIO(content)) as pdf:
                for page in pdf.pages:
                    tables = page.extract_tables() or []
                    for tbl in tables:
                        for row in tbl:
                            if row:
                                matrix.append(list(row))
        except Exception as exc:
            warnings.append(f"pdfplumber table extraction warning: {exc}")

        if not matrix:
            # Fallback to pypdf text line extraction
            try:
                reader = PdfReader(io.BytesIO(content))
                for page in reader.pages:
                    text = page.extract_text() or ""
                    for line in text.splitlines():
                        parts = [p.strip() for p in re.split(r"\s{2,}|\t|\|", line) if p.strip()]
                        if parts:
                            matrix.append(parts)
            except Exception as exc:
                warnings.append(f"pypdf fallback warning: {exc}")
        return matrix, warnings

    raise ValueError(f"Unsupported file type for print-sheet cleaner: '{filename}'")


def clean_uploaded_file(filename: str, content: bytes) -> CleanedSheetResult:
    matrix, file_warnings = parse_file_bytes_to_matrix(filename, content)
    result = clean_tabular_matrix(matrix)
    result.warnings = file_warnings + result.warnings
    return result
