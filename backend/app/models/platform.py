from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TenantMixin, TimestampMixin, generate_uuid


class Factory(TimestampMixin, Base):
    __tablename__ = "factories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    country: Mapped[str] = mapped_column(String(80), default="Bangladesh", nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Dhaka", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    settings: Mapped["FactorySettings"] = relationship(
        "FactorySettings", back_populates="factory", uselist=False, cascade="all, delete-orphan"
    )
    users: Mapped[list["User"]] = relationship(
        "User", back_populates="factory", cascade="all, delete-orphan"
    )


class User(TenantMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("factory_id", "email", name="uq_users_factory_email"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="VIEWER", nullable=False)  # OWNER, MANAGER, IE_ADMIN, VIEWER
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    factory: Mapped["Factory"] = relationship("Factory", back_populates="users")


class FactorySettings(TenantMixin, TimestampMixin, Base):
    __tablename__ = "factory_settings"
    __table_args__ = (
        UniqueConstraint("factory_id", name="uq_factory_settings_factory_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    cost_per_minute_bdt: Mapped[float] = mapped_column(Float, default=4.5, nullable=False)
    standard_monthly_hours: Mapped[float] = mapped_column(Float, default=208.0, nullable=False)
    ot_multiplier: Mapped[float] = mapped_column(Float, default=2.0, nullable=False)
    absenteeism_alert_threshold_pct: Mapped[float] = mapped_column(Float, default=8.0, nullable=False)
    cut_to_ship_alert_pct: Mapped[float] = mapped_column(Float, default=97.0, nullable=False)
    efficiency_alert_pct: Mapped[float] = mapped_column(Float, default=45.0, nullable=False)
    currency: Mapped[str] = mapped_column(String(32), default="USD / BDT", nullable=False)
    ai_provider: Mapped[str] = mapped_column(String(32), default="auto", nullable=False)
    ai_model: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    factory: Mapped["Factory"] = relationship("Factory", back_populates="settings")


class DataConnection(TenantMixin, TimestampMixin, Base):
    """
    Stores multi-option connector configurations per factory.
    A single factory can have multiple active connections simultaneously
    (SQL_DIRECT, WEBHOOK_PUSH, FOLDER_SFTP_CLOUD, FILE_UPLOAD, VISION_OCR).
    """
    __tablename__ = "data_connections"
    __table_args__ = (
        Index("ix_data_connections_factory_type", "factory_id", "connector_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    connector_type: Mapped[str] = mapped_column(String(40), nullable=False)
    module_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Non-secret configuration (dialect, host, port, database, ssl_mode, ssh_host, folder_path, sftp_host, bucket, etc.)
    config_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    # Fernet-encrypted JSON blob storing passwords, SSH keys, SFTP passwords, cloud tokens, etc.
    encrypted_credentials: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Option B Webhook auth
    api_key_hash: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    api_key_prefix: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    encrypted_hmac_secret: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Option C Scheduler config
    sync_interval_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cron_expression: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class ColumnMapping(TenantMixin, TimestampMixin, Base):
    """Maps external SQL table/view or file columns to internal module fields per factory."""
    __tablename__ = "column_mappings"
    __table_args__ = (
        Index("ix_column_mappings_factory_module", "factory_id", "module_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    connection_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("data_connections.id", ondelete="CASCADE"), nullable=True, index=True
    )
    module_name: Mapped[str] = mapped_column(String(64), nullable=False)
    source_table_or_sheet: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    custom_select_query: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Mapping dict: { "internal_field": "external_column_name", ... }
    mapping_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    date_format_hint: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # e.g., "DMY", "MDY"
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class IngestionLog(TenantMixin, TimestampMixin, Base):
    """Audit trail + SHA-256 checksum deduplication for every ingestion job across all 5 channels."""
    __tablename__ = "ingestion_logs"
    __table_args__ = (
        Index("ix_ingestion_logs_factory_checksum", "factory_id", "file_checksum"),
        Index("ix_ingestion_logs_factory_module", "factory_id", "module_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    connection_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("data_connections.id", ondelete="SET NULL"), nullable=True, index=True
    )
    connector_type: Mapped[str] = mapped_column(String(40), nullable=False)
    module_name: Mapped[str] = mapped_column(String(64), nullable=False)
    source_name: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    file_checksum: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)  # SUCCESS, PARTIAL, FAILED, DUPLICATE_SKIPPED
    rows_received: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_ingested: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_skipped: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    warnings_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class AIBriefing(TenantMixin, TimestampMixin, Base):
    """Tenant-isolated executive AI briefings with completeness metadata."""
    __tablename__ = "ai_briefings"
    __table_args__ = (
        Index("ix_ai_briefings_factory_date", "factory_id", "briefing_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    briefing_date: Mapped[str] = mapped_column(String(10), nullable=False)  # YYYY-MM-DD
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    alerts_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    data_completeness: Mapped[str] = mapped_column(String(32), default="MISSING_SOURCE", nullable=False)
    generated_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
