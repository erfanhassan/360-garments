from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Type

from sqlalchemy.orm import Session


@dataclass
class ConnectorResult:
    success: bool
    connector_type: str
    module_name: Optional[str] = None
    rows_received: int = 0
    rows_ingested: int = 0
    rows_skipped: int = 0
    ingestion_log_id: Optional[str] = None
    warnings: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


class ConnectorAdapter(ABC):
    """Modular base adapter for all 5 ingestion channels."""

    connector_type: str = ""

    @abstractmethod
    def test_connection(self, config: Dict[str, Any], credentials: Dict[str, Any]) -> Dict[str, Any]:
        """Validate connectivity or configuration without mutating external systems."""

    @abstractmethod
    def ingest(
        self,
        db: Session,
        factory_id: str,
        module_name: str,
        payload: Any,
        **kwargs: Any,
    ) -> ConnectorResult:
        """Execute ingestion into the normalized internal schema scoped by factory_id."""


class ConnectorRegistry:
    _adapters: Dict[str, ConnectorAdapter] = {}

    @classmethod
    def register(cls, adapter: ConnectorAdapter) -> None:
        cls._adapters[adapter.connector_type] = adapter

    @classmethod
    def get(cls, connector_type: str) -> ConnectorAdapter:
        if connector_type not in cls._adapters:
            raise KeyError(f"No connector adapter registered for '{connector_type}'")
        return cls._adapters[connector_type]

    @classmethod
    def list_types(cls) -> List[str]:
        return list(cls._adapters.keys())
