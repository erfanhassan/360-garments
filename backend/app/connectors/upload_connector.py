from dataclasses import asdict
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.connectors.base import ConnectorAdapter, ConnectorResult
from app.core.constants import ConnectorType
from app.parsers import clean_uploaded_file
from app.services.ingestion_service import (
    auto_suggest_mapping,
    compute_sha256,
    ingest_rows,
    normalize_row_for_module,
)


class MessyFileUploadConnector(ConnectorAdapter):
    """
    Option D — Drag-and-Drop Messy File Uploader (Zero ERP Changes).
    Supports .csv, .xlsx, .xls, .pdf through the Garment Print-Sheet Cleaner.
    """

    connector_type = ConnectorType.FILE_UPLOAD.value

    def test_connection(
        self, config: Dict[str, Any], credentials: Dict[str, Any]
    ) -> Dict[str, Any]:
        return {"ready": True, "supported_formats": [".csv", ".xlsx", ".xls", ".pdf"]}

    def preview_file(
        self,
        filename: str,
        content: bytes,
        module_name: str,
        explicit_mapping: Optional[Dict[str, str]] = None,
        date_format_hint: Optional[str] = "DMY",
        preview_limit: int = 25,
    ) -> Dict[str, Any]:
        cleaned = clean_uploaded_file(filename, content)
        mapping = explicit_mapping or auto_suggest_mapping(cleaned.headers, module_name)
        checksum = compute_sha256(content)

        normalized_preview: List[Dict[str, Any]] = []
        sample_warnings: List[str] = list(cleaned.warnings)

        for idx, row in enumerate(cleaned.rows[:preview_limit]):
            norm, w = normalize_row_for_module(
                row, module_name, mapping, date_format_hint=date_format_hint
            )
            # Serialize dates to ISO strings for JSON preview
            serializable = {
                k: (v.isoformat() if hasattr(v, "isoformat") else v)
                for k, v in norm.items()
            }
            normalized_preview.append(serializable)
            if w:
                sample_warnings.extend([f"Row {idx + 1}: {msg}" for msg in w])

        return {
            "filename": filename,
            "file_checksum": checksum,
            "module_name": module_name,
            "detected_headers": cleaned.headers,
            "suggested_mapping": mapping,
            "cleaner_stats": asdict(cleaned.stats),
            "raw_preview_rows": cleaned.rows[:preview_limit],
            "normalized_preview_rows": normalized_preview,
            "total_cleaned_rows": len(cleaned.rows),
            "warnings": sample_warnings[:50],
        }

    def ingest(
        self,
        db: Session,
        factory_id: str,
        module_name: str,
        payload: Any,
        **kwargs: Any,
    ) -> ConnectorResult:
        """
        `payload` is a tuple (filename: str, content: bytes).
        """
        filename, content = payload
        explicit_mapping: Optional[Dict[str, str]] = kwargs.get("mapping_json")
        date_format_hint: Optional[str] = kwargs.get("date_format_hint", "DMY")
        deduplicate: bool = bool(kwargs.get("deduplicate", False))

        checksum = compute_sha256(content)
        cleaned = clean_uploaded_file(filename, content)
        mapping = explicit_mapping or auto_suggest_mapping(cleaned.headers, module_name)

        log = ingest_rows(
            db=db,
            factory_id=factory_id,
            module_name=module_name,
            connector_type=self.connector_type,
            rows=cleaned.rows,
            source_name=f"upload:{filename}",
            explicit_mapping=mapping,
            file_checksum=checksum,
            deduplicate=deduplicate,
            date_format_hint=date_format_hint,
        )
        return ConnectorResult(
            success=log.status in {"SUCCESS", "PARTIAL"},
            connector_type=self.connector_type,
            module_name=module_name,
            rows_received=log.rows_received,
            rows_ingested=log.rows_ingested,
            rows_skipped=log.rows_skipped,
            ingestion_log_id=log.id,
            warnings=log.warnings_json or [],
            metadata={
                "cleaner_stats": asdict(cleaned.stats),
                "applied_mapping": mapping,
                "file_checksum": checksum,
                "status": log.status,
            },
        )
