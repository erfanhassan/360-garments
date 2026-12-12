from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Optional, Tuple
import re


EXCEL_EPOCH = date(1899, 12, 30)

DMY_FORMATS = [
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d.%m.%y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%m/%d/%y",
    "%m-%d-%y",
]

MDY_FORMATS = [
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%m/%d/%y",
    "%m-%d-%y",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
]


@dataclass
class NormalizedDateResult:
    value: Optional[date]
    iso: Optional[str]
    warning: Optional[str] = None
    is_valid: bool = True


def normalize_date(
    raw: Any,
    date_format_hint: Optional[str] = "DMY",
    allow_future_days: int = 365,
    min_year: int = 1995,
) -> NormalizedDateResult:
    """
    Convert mixed DD/MM/YYYY, MM/DD/YYYY, DD-MM-YY, DD-MMM-YYYY, Excel serial,
    and ISO dates into YYYY-MM-DD, flagging invalid, corrupt, or suspicious future dates.
    """
    if raw is None:
        return NormalizedDateResult(value=None, iso=None, warning=None, is_valid=True)

    if isinstance(raw, datetime):
        parsed = raw.date()
        return _validate_date_bounds(parsed, allow_future_days, min_year)

    if isinstance(raw, date):
        return _validate_date_bounds(raw, allow_future_days, min_year)

    # Excel serial date number (e.g., 45678)
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        if 20000 <= raw <= 80000:
            parsed = EXCEL_EPOCH + timedelta(days=int(raw))
            return _validate_date_bounds(parsed, allow_future_days, min_year)
        return NormalizedDateResult(
            value=None,
            iso=None,
            warning=f"Corrupt numeric date value: {raw}",
            is_valid=False,
        )

    text = str(raw).strip()
    if not text or text.lower() in {"nan", "none", "null", "nat", "-", "n/a", "tbd"}:
        return NormalizedDateResult(value=None, iso=None, warning=None, is_valid=True)

    # Strip trailing time component if ISO-like (e.g., 2026-03-14T00:00:00 or 2026-03-14 14:30:00)
    text_clean = re.sub(r"[T\s]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$", "", text).strip()
    # Collapse multiple spaces
    text_clean = re.sub(r"\s+", " ", text_clean)

    # Check if string is actually an Excel serial number
    if re.fullmatch(r"\d{5}(\.\d+)?", text_clean):
        serial = int(float(text_clean))
        if 20000 <= serial <= 80000:
            parsed = EXCEL_EPOCH + timedelta(days=serial)
            return _validate_date_bounds(parsed, allow_future_days, min_year)

    formats = MDY_FORMATS if (date_format_hint or "DMY").upper() == "MDY" else DMY_FORMATS
    for fmt in formats:
        try:
            parsed = datetime.strptime(text_clean, fmt).date()
            return _validate_date_bounds(parsed, allow_future_days, min_year)
        except ValueError:
            continue

    return NormalizedDateResult(
        value=None,
        iso=None,
        warning=f"Unparseable/corrupt date: '{text}'",
        is_valid=False,
    )


def _validate_date_bounds(
    parsed: date, allow_future_days: int, min_year: int
) -> NormalizedDateResult:
    today = date.today()
    max_allowed = today + timedelta(days=allow_future_days)
    if parsed.year < min_year:
        return NormalizedDateResult(
            value=parsed,
            iso=parsed.isoformat(),
            warning=f"Suspicious historical/corrupt date before {min_year}: {parsed.isoformat()}",
            is_valid=False,
        )
    if parsed > max_allowed:
        return NormalizedDateResult(
            value=parsed,
            iso=parsed.isoformat(),
            warning=f"Invalid future date beyond +{allow_future_days}d: {parsed.isoformat()}",
            is_valid=False,
        )
    return NormalizedDateResult(value=parsed, iso=parsed.isoformat(), warning=None, is_valid=True)


def normalize_year_month(raw: Any) -> Tuple[Optional[str], Optional[str]]:
    """Normalize YYYY-MM or 'March 2026' or '03/2026' into 'YYYY-MM'."""
    if raw is None:
        return None, None
    text = str(raw).strip()
    if not text:
        return None, None
    if re.fullmatch(r"\d{4}-\d{2}", text):
        return text, None
    for fmt in ("%Y/%m", "%m/%Y", "%m-%Y", "%b-%Y", "%b %Y", "%B %Y", "%b-%y"):
        try:
            dt = datetime.strptime(text, fmt)
            return dt.strftime("%Y-%m"), None
        except ValueError:
            continue
    res = normalize_date(text)
    if res.value:
        return res.value.strftime("%Y-%m"), res.warning
    return None, f"Unparseable year_month: '{text}'"
