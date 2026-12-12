import re
from typing import Any, Optional


_PO_PREFIX_RE = re.compile(r"^(?:PO\s*(?:NO\.?|NUM(?:BER)?|#|:)?\s*)", re.IGNORECASE)
_STYLE_PREFIX_RE = re.compile(r"^(?:STYLE\s*(?:NO\.?|ID|#|:)?\s*)", re.IGNORECASE)
_SEP_RE = re.compile(r"[\s_/.\\]+")
_MULTI_DASH_RE = re.compile(r"-{2,}")


def _clean_join_key(raw: Any, prefix_re: Optional[re.Pattern] = None) -> Optional[str]:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.lower() in {"nan", "none", "null", "-", "n/a"}:
        return None

    # Strip trailing ".0" from numeric Excel IDs (e.g. "906206.0" -> "906206")
    if re.fullmatch(r"\d+\.0+", text):
        text = text.split(".")[0]

    if prefix_re:
        text = prefix_re.sub("", text).strip()

    # Uppercase and standardize separators (_, /, ., \, whitespace) to "-"
    text = text.upper()
    text = _SEP_RE.sub("-", text)
    text = _MULTI_DASH_RE.sub("-", text)
    text = text.strip("-")
    return text or None


def normalize_po_number(raw: Any) -> Optional[str]:
    """
    Normalize po_number across all 11 modules:
    e.g., '  om-906206_01 ' -> 'OM-906206-01'
          'PO# OM 906206/01' -> 'OM-906206-01'
    """
    return _clean_join_key(raw, _PO_PREFIX_RE)


def normalize_style_id(raw: Any) -> Optional[str]:
    """
    Normalize style_id across all 11 modules:
    e.g., 'Style: ST_4420/A ' -> 'ST-4420-A'
    """
    return _clean_join_key(raw, _STYLE_PREFIX_RE)


def normalize_line_no(raw: Any) -> Optional[str]:
    """Normalize line numbers consistently (e.g., 'line 04', 'L-4' -> 'LINE-04' or trimmed upper)."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.lower() in {"nan", "none", "null", "-"}:
        return None
    if re.fullmatch(r"\d+\.0+", text):
        text = text.split(".")[0]
    text = re.sub(r"\s+", " ", text).upper()
    # Standardize "LINE 1" / "L-01" / "1" -> "LINE-01"
    m = re.fullmatch(r"(?:LINE|L)[\s\-_#]*0*(\d+)([A-Z]?)", text)
    if m:
        num = int(m.group(1))
        suffix = m.group(2)
        return f"LINE-{num:02d}{suffix}"
    if re.fullmatch(r"0*(\d+)", text):
        return f"LINE-{int(text):02d}"
    return text
