from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.connectors.base import ConnectorAdapter, ConnectorResult
from app.core.constants import ConnectorType
from app.core.security import decrypt_secret, hash_api_key, verify_hmac_signature
from app.models import DataConnection
from app.services.ingestion_service import ingest_rows


class WebhookConnector(ConnectorAdapter):
    """
    Option B — REST API / ERP Webhook Push.
    Authenticates via per-factory X-API-Key + X-Signature-256 HMAC-SHA256 verification.
    """

    connector_type = ConnectorType.WEBHOOK_PUSH.value

    def test_connection(
        self, config: Dict[str, Any], credentials: Dict[str, Any]
    ) -> Dict[str, Any]:
        return {
            "ready": True,
            "auth_mode": "X-API-Key + HMAC-SHA256 (X-Signature-256)",
        }

    def authenticate_request(
        self,
        db: Session,
        factory_id: str,
        api_key: str,
        signature: str,
        raw_body: bytes,
    ) -> DataConnection:
        if not api_key:
            raise PermissionError("Missing X-API-Key header")
        if not signature:
            raise PermissionError("Missing X-Signature-256 HMAC header")

        key_hash = hash_api_key(api_key)
        conn = db.execute(
            select(DataConnection).where(
                DataConnection.factory_id == factory_id,
                DataConnection.connector_type == self.connector_type,
                DataConnection.api_key_hash == key_hash,
                DataConnection.is_active.is_(True),
            )
        ).scalar_one_or_none()

        if conn is None:
            raise PermissionError("Invalid or inactive X-API-Key for this factory")

        if not conn.encrypted_hmac_secret:
            raise PermissionError("Webhook HMAC secret is not configured")

        hmac_secret = decrypt_secret(conn.encrypted_hmac_secret)
        if not verify_hmac_signature(hmac_secret, raw_body, signature):
            raise PermissionError("Invalid HMAC-SHA256 signature")

        return conn

    def ingest(
        self,
        db: Session,
        factory_id: str,
        module_name: str,
        payload: Any,
        **kwargs: Any,
    ) -> ConnectorResult:
        rows: List[Dict[str, Any]] = payload if isinstance(payload, list) else [payload]
        connection: Optional[DataConnection] = kwargs.get("connection")
        explicit_mapping: Optional[Dict[str, str]] = kwargs.get("mapping_json")
        source_name = kwargs.get("source_name") or (
            f"webhook:{connection.name}" if connection else "webhook:push"
        )

        log = ingest_rows(
            db=db,
            factory_id=factory_id,
            module_name=module_name,
            connector_type=self.connector_type,
            rows=rows,
            source_name=source_name,
            connection_id=connection.id if connection else None,
            explicit_mapping=explicit_mapping,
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
        )
