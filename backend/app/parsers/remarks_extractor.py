from dataclasses import dataclass
import re
from typing import Any, Optional


@dataclass
class ExtractedRemarks:
    extracted_shipped_qty: Optional[int] = None
    extracted_reject_qty: Optional[int] = None
    extracted_rewash_qty: Optional[int] = None
    is_subcontract: bool = False


# Patterns tailored for real-world RMG factory remarks (RMKS) columns:
# e.g. "Shipment Ok-27804 Pcs., Reject-05, Rewash send-153 Pcs, Sub contract"
_SHIPPED_RE = re.compile(
    r"(?:ship(?:ment|ped)?|shp)(?:\s*(?:ok|done|qty|completed|sent|out))?\s*[:=\-]?\s*(\d[\d,]*)\s*(?:pcs?\.?|pieces?|units?)?",
    re.IGNORECASE,
)

_REJECT_RE = re.compile(
    r"(?:reject(?:ed|ion)?|rej)(?:\s*(?:qty|pcs))?\s*[:=\-]?\s*(\d[\d,]*)\s*(?:pcs?\.?|pieces?|units?)?",
    re.IGNORECASE,
)

_REWASH_RE = re.compile(
    r"(?:re[\-\s]?wash(?:ed|ing)?)(?:\s*(?:send|sent|qty|return|ret|pcs))?\s*[:=\-]?\s*(\d[\d,]*)\s*(?:pcs?\.?|pieces?|units?)?",
    re.IGNORECASE,
)

_SUBCONTRACT_RE = re.compile(
    r"\b(?:sub[\-\s]?contract(?:ed|ing|or)?|sub[\-\s]?con|outsourc(?:e|ed|ing)|outside\s+(?:sewing|wash|print|embroidery|factory))\b",
    re.IGNORECASE,
)


def _parse_int(match: Optional[re.Match]) -> Optional[int]:
    if not match:
        return None
    raw_num = match.group(1).replace(",", "").strip()
    try:
        return int(raw_num)
    except ValueError:
        return None


def extract_remarks_fields(raw_remarks: Any) -> ExtractedRemarks:
    """
    Extract structured numeric/boolean operational fields from free-text RMKS/remarks.
    """
    if raw_remarks is None:
        return ExtractedRemarks()
    text = str(raw_remarks).strip()
    if not text or text.lower() in {"nan", "none", "null", "-"}:
        return ExtractedRemarks()

    shipped = _parse_int(_SHIPPED_RE.search(text))
    reject = _parse_int(_REJECT_RE.search(text))
    rewash = _parse_int(_REWASH_RE.search(text))
    is_subcon = bool(_SUBCONTRACT_RE.search(text))

    return ExtractedRemarks(
        extracted_shipped_qty=shipped,
        extracted_reject_qty=reject,
        extracted_rewash_qty=rewash,
        is_subcontract=is_subcon,
    )
