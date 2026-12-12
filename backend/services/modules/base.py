from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DataCompleteness
from app.models import FactorySettings


@dataclass
class ModuleQueryParams:
    factory_id: str
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    buyer: Optional[str] = None
    style_id: Optional[str] = None
    line_id: Optional[str] = None
    as_of_date: date = field(default_factory=date.today)


@dataclass
class ModuleResult:
    module_slug: str
    status: str  # FULL | PARTIAL | MISSING_SOURCE
    missing_fields: List[str] = field(default_factory=list)
    kpis: Dict[str, Any] = field(default_factory=dict)
    alerts: List[Dict[str, Any]] = field(default_factory=list)
    series: Dict[str, Any] = field(default_factory=dict)
    records: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "module_slug": self.module_slug,
            "status": self.status,
            "data_completeness": self.status,
            "missing_fields": self.missing_fields,
            "kpis": self.kpis,
            "alerts": self.alerts,
            "series": self.series,
            "records": self.records,
        }


def safe_div(
    numerator: Optional[float],
    denominator: Optional[float],
    default: Optional[float] = None,
    digits: int = 4,
) -> Optional[float]:
    """Deterministic division-by-zero guard."""
    if numerator is None or denominator is None:
        return default
    if denominator == 0:
        return default
    return round(float(numerator) / float(denominator), digits)


def safe_pct(
    numerator: Optional[float],
    denominator: Optional[float],
    default: Optional[float] = None,
    digits: int = 2,
) -> Optional[float]:
    """Deterministic percentage calculation with division-by-zero guard."""
    if numerator is None or denominator is None or denominator == 0:
        return default
    return round((float(numerator) / float(denominator)) * 100.0, digits)


def round_num(val: Optional[float], digits: int = 2) -> Optional[float]:
    if val is None:
        return None
    return round(float(val), digits)


def make_alert(
    code: str,
    severity: str,
    message: str,
    entity: Optional[str] = None,
    value: Any = None,
    threshold: Any = None,
) -> Dict[str, Any]:
    return {
        "code": code,
        "severity": severity,  # CRITICAL | HIGH | MEDIUM | WARNING
        "message": message,
        "entity": entity,
        "value": value,
        "threshold": threshold,
    }


def get_factory_settings_or_default(db: Session, factory_id: str) -> FactorySettings:
    settings = db.execute(
        select(FactorySettings).where(FactorySettings.factory_id == factory_id)
    ).scalar_one_or_none()
    if settings is not None:
        return settings
    return FactorySettings(
        factory_id=factory_id,
        cost_per_minute_bdt=4.5,
        standard_monthly_hours=208.0,
        ot_multiplier=2.0,
        absenteeism_alert_threshold_pct=8.0,
        cut_to_ship_alert_pct=97.0,
        efficiency_alert_pct=45.0,
        currency="USD / BDT",
    )


def missing_source_result(
    module_slug: str, missing_fields: Optional[List[str]] = None
) -> ModuleResult:
    return ModuleResult(
        module_slug=module_slug,
        status=DataCompleteness.MISSING_SOURCE.value,
        missing_fields=missing_fields or [],
        kpis={},
        alerts=[],
        series={},
        records=[],
    )
