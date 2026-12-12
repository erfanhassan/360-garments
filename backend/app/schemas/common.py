from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.constants import DataCompleteness, UserRole


class CompletenessEnvelope(BaseModel):
    data_completeness: DataCompleteness
    completeness_details: Optional[Dict[str, Any]] = None


# ---- Auth & Factory Onboarding ----
class FactoryOnboardRequest(BaseModel):
    factory_name: str = Field(..., min_length=2, max_length=200)
    factory_code: str = Field(..., min_length=2, max_length=64)
    country: str = "Bangladesh"
    timezone: str = "Asia/Dhaka"
    owner_name: str = Field(..., min_length=2, max_length=200)
    owner_email: EmailStr
    owner_password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    factory_code: Optional[str] = None


class CreateUserRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=200)
    password: str = Field(..., min_length=6, max_length=128)
    role: UserRole = UserRole.VIEWER


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    factory_id: str
    email: str
    full_name: str
    role: str
    is_active: bool


class FactoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    code: str
    country: str
    timezone: str
    is_active: bool


class AuthResponse(CompletenessEnvelope):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
    factory: FactoryOut


# ---- Factory Settings ----
class FactorySettingsUpdate(BaseModel):
    cost_per_minute_bdt: Optional[float] = Field(None, gt=0)
    standard_monthly_hours: Optional[float] = Field(None, gt=0)
    ot_multiplier: Optional[float] = Field(None, ge=1.0)
    absenteeism_alert_threshold_pct: Optional[float] = Field(None, ge=0, le=100)
    cut_to_ship_alert_pct: Optional[float] = Field(None, ge=0, le=100)
    efficiency_alert_pct: Optional[float] = Field(None, ge=0, le=100)
    currency: Optional[str] = Field(None, max_length=32)
    ai_provider: Optional[str] = Field(None, max_length=32)
    ai_model: Optional[str] = Field(None, max_length=100)


class FactorySettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    factory_id: str
    cost_per_minute_bdt: float
    standard_monthly_hours: float
    ot_multiplier: float
    absenteeism_alert_threshold_pct: float
    cut_to_ship_alert_pct: float
    efficiency_alert_pct: float
    currency: str
    ai_provider: str = "auto"
    ai_model: Optional[str] = None


# ---- Option A: Direct External SQL ----
class SQLConnectionCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    module_name: Optional[str] = None
    dialect: str = Field(..., description="mssql, postgresql, mysql, mariadb, oracle, odbc, sqlite")
    host: str = "localhost"
    port: Optional[int] = None
    database: str
    username: str = ""
    password: str = ""
    ssl_mode: str = "prefer"
    odbc_driver: Optional[str] = None
    ssh_tunnel_enabled: bool = False
    ssh_host: Optional[str] = None
    ssh_port: int = 22
    ssh_username: Optional[str] = None
    ssh_password: Optional[str] = None
    ssh_private_key_path: Optional[str] = None


class SQLIntrospectRequest(BaseModel):
    connection_id: str
    schema_name: Optional[str] = None
    include_samples: bool = True
    target_module: Optional[str] = None


class SQLQueryValidateRequest(BaseModel):
    query: str
    dialect: str = "postgresql"


class ColumnMappingCreate(BaseModel):
    connection_id: Optional[str] = None
    module_name: str
    source_table_or_sheet: Optional[str] = None
    custom_select_query: Optional[str] = None
    mapping_json: Dict[str, str]
    date_format_hint: Optional[str] = "DMY"


class SQLSyncRequest(BaseModel):
    module_name: str
    mapping_id: Optional[str] = None
    source_table: Optional[str] = None
    custom_select_query: Optional[str] = None


# ---- Option B: Webhook ----
class WebhookConnectionCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    module_name: Optional[str] = None


# ---- Option C: Folder / SFTP / Cloud Sync ----
class SyncConnectionCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    module_name: str
    sync_mode: str = Field("local_folder", description="local_folder, sftp, google_drive, s3, gcs")
    folder_path: Optional[str] = None
    archive_path: Optional[str] = None
    sftp_host: Optional[str] = None
    sftp_port: int = 22
    username: Optional[str] = None
    password: Optional[str] = None
    remote_path: Optional[str] = "/"
    bucket_or_folder_id: Optional[str] = None
    sync_interval_minutes: int = Field(15, ge=1, le=1440)
    cron_expression: Optional[str] = None


# ---- Option E: OCR Confirm ----
class OCRConfirmRequest(BaseModel):
    preview_id: str
    target_module: Optional[str] = None
    rows: List[Dict[str, Any]]


# ---- AI Briefings ----
class AIBriefingCreate(BaseModel):
    briefing_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    title: str
    summary_markdown: str
    alerts_json: List[Dict[str, Any]] = Field(default_factory=list)


class DataConnectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    factory_id: str
    name: str
    connector_type: str
    module_name: Optional[str]
    is_active: bool
    config_json: Dict[str, Any]
    api_key_prefix: Optional[str]
    sync_interval_minutes: Optional[int]
    cron_expression: Optional[str]
    last_synced_at: Optional[datetime]
    last_status: Optional[str]
    last_error: Optional[str]
    created_at: datetime


class IngestionLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    factory_id: str
    connection_id: Optional[str]
    connector_type: str
    module_name: str
    source_name: Optional[str]
    file_checksum: Optional[str]
    status: str
    rows_received: int
    rows_ingested: int
    rows_skipped: int
    warnings_json: List[Any]
    error_message: Optional[str]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    created_at: datetime
