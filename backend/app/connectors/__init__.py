from app.connectors.base import ConnectorAdapter, ConnectorRegistry, ConnectorResult
from app.connectors.ocr_connector import VisionOCRConnector
from app.connectors.sql_connector import DirectSQLConnector
from app.connectors.sync_connector import FolderSFTPCloudConnector, sync_scheduler
from app.connectors.upload_connector import MessyFileUploadConnector
from app.connectors.webhook_connector import WebhookConnector

# Register all 5 ingestion channel adapters so every factory can use all simultaneously
sql_connector = DirectSQLConnector()
webhook_connector = WebhookConnector()
sync_connector = FolderSFTPCloudConnector()
upload_connector = MessyFileUploadConnector()
ocr_connector = VisionOCRConnector()

ConnectorRegistry.register(sql_connector)
ConnectorRegistry.register(webhook_connector)
ConnectorRegistry.register(sync_connector)
ConnectorRegistry.register(upload_connector)
ConnectorRegistry.register(ocr_connector)

__all__ = [
    "ConnectorAdapter",
    "ConnectorRegistry",
    "ConnectorResult",
    "DirectSQLConnector",
    "WebhookConnector",
    "FolderSFTPCloudConnector",
    "MessyFileUploadConnector",
    "VisionOCRConnector",
    "sql_connector",
    "webhook_connector",
    "sync_connector",
    "upload_connector",
    "ocr_connector",
    "sync_scheduler",
]
