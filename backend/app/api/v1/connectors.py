import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.connectors import (
    ConnectorRegistry,
    ocr_connector,
    sql_connector,
    sync_connector,
    sync_scheduler,
    upload_connector,
    webhook_connector,
)
from app.connectors.sql_guard import ReadOnlySQLViolation, validate_read_only_sql
from app.core.constants import ALL_MODULES, ConnectorType, MODULE_TARGET_FIELDS, UserRole
from app.core.database import get_db
from app.core.security import (
    decrypt_secret,
    encrypt_secret,
    generate_api_key,
    generate_hmac_secret,
    hash_api_key,
)
from app.models import ColumnMapping, DataConnection, User
from app.schemas.common import (
    ColumnMappingCreate,
    DataConnectionOut,
    OCRConfirmRequest,
    SQLConnectionCreate,
    SQLIntrospectRequest,
    SQLQueryValidateRequest,
    SQLSyncRequest,
    SyncConnectionCreate,
    WebhookConnectionCreate,
)
from app.services.completeness import evaluate_factory_completeness

router = APIRouter(tags=["Universal Multi-Option Connector Hub"])


# =====================================================================
# Shared Connector Hub Endpoints
# =====================================================================
@router.get("/connectors")
def list_connections(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conns = db.execute(
        select(DataConnection)
        .where(DataConnection.factory_id == current_user.factory_id)
        .order_by(DataConnection.created_at.desc())
    ).scalars().all()
    comp = evaluate_factory_completeness(db, current_user.factory_id)
    return {
        "registered_adapters": ConnectorRegistry.list_types(),
        "connections": [DataConnectionOut.model_validate(c).model_dump() for c in conns],
        "data_completeness": comp["data_completeness"],
    }


@router.get("/connectors/modules")
def list_target_modules(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    comp = evaluate_factory_completeness(db, current_user.factory_id)
    return {
        "modules": MODULE_TARGET_FIELDS,
        "data_completeness": comp["data_completeness"],
    }


# =====================================================================
# Option A — Direct External SQL Databases
# =====================================================================
@router.post("/connectors/sql", status_code=status.HTTP_201_CREATED)
def create_sql_connection(
    payload: SQLConnectionCreate,
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    if payload.module_name and payload.module_name not in ALL_MODULES:
        raise HTTPException(status_code=400, detail=f"Invalid module_name: '{payload.module_name}'")

    config_json = {
        "dialect": payload.dialect.lower(),
        "host": payload.host,
        "port": payload.port,
        "database": payload.database,
        "username": payload.username,
        "ssl_mode": payload.ssl_mode,
        "odbc_driver": payload.odbc_driver,
        "ssh_tunnel_enabled": payload.ssh_tunnel_enabled,
        "ssh_host": payload.ssh_host,
        "ssh_port": payload.ssh_port,
        "ssh_username": payload.ssh_username,
        "read_only": True,
    }
    secret_blob = {
        "username": payload.username,
        "password": payload.password,
        "ssh_username": payload.ssh_username,
        "ssh_password": payload.ssh_password,
        "ssh_private_key_path": payload.ssh_private_key_path,
    }
    conn = DataConnection(
        factory_id=current_user.factory_id,
        name=payload.name.strip(),
        connector_type=ConnectorType.SQL_DIRECT.value,
        module_name=payload.module_name,
        config_json=config_json,
        encrypted_credentials=encrypt_secret(json.dumps(secret_blob)),
        is_active=True,
    )
    db.add(conn)
    db.commit()
    db.refresh(conn)

    comp = evaluate_factory_completeness(db, current_user.factory_id, module_name=payload.module_name)
    return {
        "connection": DataConnectionOut.model_validate(conn).model_dump(),
        "credentials_encrypted_at_rest": True,
        "data_completeness": comp["data_completeness"],
    }


@router.post("/connectors/sql/test")
def test_sql_connection(
    payload: SQLConnectionCreate,
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    config_json = {
        "dialect": payload.dialect.lower(),
        "host": payload.host,
        "port": payload.port,
        "database": payload.database,
        "username": payload.username,
        "ssl_mode": payload.ssl_mode,
        "odbc_driver": payload.odbc_driver,
        "ssh_tunnel_enabled": payload.ssh_tunnel_enabled,
        "ssh_host": payload.ssh_host,
        "ssh_port": payload.ssh_port,
        "ssh_username": payload.ssh_username,
        "read_only": True,
    }
    creds = {
        "username": payload.username,
        "password": payload.password,
        "ssh_username": payload.ssh_username,
        "ssh_password": payload.ssh_password,
        "ssh_private_key_path": payload.ssh_private_key_path,
    }
    comp = evaluate_factory_completeness(db, current_user.factory_id)
    try:
        res = sql_connector.test_connection(config_json, creds)
        return {"test": res, "data_completeness": comp["data_completeness"]}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"SQL connection test failed: {exc}")


@router.post("/connectors/sync-all")
def sync_all_factory_sources(
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    """Trigger immediate sync across all active Folder/SFTP/Cloud and mapped SQL connections for this factory."""
    conns = db.execute(
        select(DataConnection).where(
            DataConnection.factory_id == current_user.factory_id,
            DataConnection.is_active.is_(True),
        )
    ).scalars().all()

    synced = []
    errors = []
    for c in conns:
        if c.connector_type == ConnectorType.FOLDER_SFTP_CLOUD.value and c.module_name:
            try:
                res = sync_connector.ingest(db, current_user.factory_id, c.module_name, c)
                synced.append({"connection_id": c.id, "name": c.name, "rows_ingested": res.rows_ingested})
            except Exception as exc:
                errors.append({"connection_id": c.id, "name": c.name, "error": str(exc)})
        elif c.connector_type == ConnectorType.SQL_DIRECT.value and c.module_name:
            mapping = db.execute(
                select(ColumnMapping)
                .where(
                    ColumnMapping.factory_id == current_user.factory_id,
                    ColumnMapping.connection_id == c.id,
                    ColumnMapping.is_active.is_(True),
                )
                .limit(1)
            ).scalar_one_or_none()
            if mapping:
                try:
                    res = sql_connector.ingest(
                        db, current_user.factory_id, c.module_name, c, column_mapping=mapping
                    )
                    synced.append({"connection_id": c.id, "name": c.name, "rows_ingested": res.rows_ingested})
                except Exception as exc:
                    errors.append({"connection_id": c.id, "name": c.name, "error": str(exc)})

    comp = evaluate_factory_completeness(db, current_user.factory_id)
    return {
        "synced_count": len(synced),
        "synced": synced,
        "errors": errors,
        "data_completeness": comp["data_completeness"],
    }


@router.post("/connectors/sql/validate-query")
def validate_sql_query(
    payload: SQLQueryValidateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    comp = evaluate_factory_completeness(db, current_user.factory_id)
    try:
        ok, cleaned_sql = validate_read_only_sql(payload.query, dialect=payload.dialect)
        return {
            "is_read_only": ok,
            "sanitized_query": cleaned_sql,
            "data_completeness": comp["data_completeness"],
        }
    except ReadOnlySQLViolation as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": str(exc),
                "is_read_only": False,
                "data_completeness": comp["data_completeness"],
            },
        )


@router.post("/connectors/sql/introspect")
def introspect_external_sql(
    payload: SQLIntrospectRequest,
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    conn = db.execute(
        select(DataConnection).where(
            DataConnection.id == payload.connection_id,
            DataConnection.factory_id == current_user.factory_id,
            DataConnection.connector_type == ConnectorType.SQL_DIRECT.value,
        )
    ).scalar_one_or_none()
    if conn is None:
        raise HTTPException(status_code=404, detail="SQL connection not found for this factory.")

    creds = (
        json.loads(decrypt_secret(conn.encrypted_credentials))
        if conn.encrypted_credentials
        else {}
    )
    try:
        schema = sql_connector.introspect_schema(
            config=conn.config_json,
            credentials=creds,
            schema_name=payload.schema_name,
            include_samples=payload.include_samples,
            target_module=payload.target_module or conn.module_name,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"SQL introspection failed: {exc}")

    comp = evaluate_factory_completeness(db, current_user.factory_id, module_name=payload.target_module)
    return {
        "connection_id": conn.id,
        "schema": schema,
        "target_fields": MODULE_TARGET_FIELDS.get(payload.target_module, [])
        if payload.target_module
        else None,
        "data_completeness": comp["data_completeness"],
    }


@router.post("/connectors/sql/map")
def save_column_mapping(
    payload: ColumnMappingCreate,
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    if payload.module_name not in ALL_MODULES:
        raise HTTPException(status_code=400, detail=f"Invalid module_name: '{payload.module_name}'")

    if payload.custom_select_query:
        try:
            validate_read_only_sql(payload.custom_select_query)
        except ReadOnlySQLViolation as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    mapping = ColumnMapping(
        factory_id=current_user.factory_id,
        connection_id=payload.connection_id,
        module_name=payload.module_name,
        source_table_or_sheet=payload.source_table_or_sheet,
        custom_select_query=payload.custom_select_query,
        mapping_json=payload.mapping_json,
        date_format_hint=payload.date_format_hint,
        is_active=True,
    )
    db.add(mapping)
    db.commit()
    db.refresh(mapping)

    comp = evaluate_factory_completeness(db, current_user.factory_id, module_name=payload.module_name)
    return {
        "mapping": {
            "id": mapping.id,
            "factory_id": mapping.factory_id,
            "connection_id": mapping.connection_id,
            "module_name": mapping.module_name,
            "source_table_or_sheet": mapping.source_table_or_sheet,
            "custom_select_query": mapping.custom_select_query,
            "mapping_json": mapping.mapping_json,
            "date_format_hint": mapping.date_format_hint,
        },
        "data_completeness": comp["data_completeness"],
    }


@router.get("/connectors/sql/map/{module_name}")
def get_column_mappings(
    module_name: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if module_name not in ALL_MODULES:
        raise HTTPException(status_code=400, detail=f"Invalid module_name: '{module_name}'")
    mappings = db.execute(
        select(ColumnMapping)
        .where(
            ColumnMapping.factory_id == current_user.factory_id,
            ColumnMapping.module_name == module_name,
        )
        .order_by(ColumnMapping.updated_at.desc())
    ).scalars().all()
    comp = evaluate_factory_completeness(db, current_user.factory_id, module_name=module_name)
    return {
        "module_name": module_name,
        "target_fields": MODULE_TARGET_FIELDS[module_name],
        "mappings": [
            {
                "id": m.id,
                "connection_id": m.connection_id,
                "source_table_or_sheet": m.source_table_or_sheet,
                "custom_select_query": m.custom_select_query,
                "mapping_json": m.mapping_json,
                "date_format_hint": m.date_format_hint,
                "is_active": m.is_active,
            }
            for m in mappings
        ],
        "data_completeness": comp["data_completeness"],
    }


@router.post("/connectors/sql/sync/{connection_id}")
def run_sql_sync(
    connection_id: str,
    payload: SQLSyncRequest,
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    conn = db.execute(
        select(DataConnection).where(
            DataConnection.id == connection_id,
            DataConnection.factory_id == current_user.factory_id,
            DataConnection.connector_type == ConnectorType.SQL_DIRECT.value,
        )
    ).scalar_one_or_none()
    if conn is None:
        raise HTTPException(status_code=404, detail="SQL connection not found.")

    mapping_obj = None
    if payload.mapping_id:
        mapping_obj = db.execute(
            select(ColumnMapping).where(
                ColumnMapping.id == payload.mapping_id,
                ColumnMapping.factory_id == current_user.factory_id,
            )
        ).scalar_one_or_none()

    try:
        result = sql_connector.ingest(
            db=db,
            factory_id=current_user.factory_id,
            module_name=payload.module_name,
            payload=conn,
            column_mapping=mapping_obj,
            source_table=payload.source_table,
            custom_query=payload.custom_select_query,
        )
    except ReadOnlySQLViolation as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"SQL sync failed: {exc}")

    comp = evaluate_factory_completeness(db, current_user.factory_id, module_name=payload.module_name)
    return {
        "result": result.__dict__,
        "data_completeness": comp["data_completeness"],
    }


# =====================================================================
# Option B — REST API / ERP Webhook Push
# =====================================================================
@router.post("/connectors/webhook", status_code=status.HTTP_201_CREATED)
def provision_webhook_connection(
    payload: WebhookConnectionCreate,
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    if payload.module_name and payload.module_name not in ALL_MODULES:
        raise HTTPException(status_code=400, detail=f"Invalid module_name: '{payload.module_name}'")

    raw_api_key = generate_api_key()
    raw_hmac_secret = generate_hmac_secret()

    conn = DataConnection(
        factory_id=current_user.factory_id,
        name=payload.name.strip(),
        connector_type=ConnectorType.WEBHOOK_PUSH.value,
        module_name=payload.module_name,
        config_json={"auth": "X-API-Key + X-Signature-256 (HMAC-SHA256)"},
        api_key_hash=hash_api_key(raw_api_key),
        api_key_prefix=raw_api_key[:12],
        encrypted_hmac_secret=encrypt_secret(raw_hmac_secret),
        is_active=True,
    )
    db.add(conn)
    db.commit()
    db.refresh(conn)

    comp = evaluate_factory_completeness(db, current_user.factory_id, module_name=payload.module_name)
    return {
        "connection": DataConnectionOut.model_validate(conn).model_dump(),
        "credentials_once": {
            "x_api_key": raw_api_key,
            "hmac_secret": raw_hmac_secret,
            "webhook_url_template": f"/api/v1/ingest/webhook/{current_user.factory_id}/{{module_name}}",
        },
        "data_completeness": comp["data_completeness"],
    }


@router.post("/ingest/webhook/{factory_id}/{module_name}")
async def ingest_webhook_push(
    factory_id: str,
    module_name: str,
    request: Request,
    x_api_key: str = Header(..., alias="X-API-Key"),
    x_signature_256: str = Header(..., alias="X-Signature-256"),
    db: Session = Depends(get_db),
):
    """Per-factory authenticated ERP webhook endpoint using X-API-Key + HMAC-SHA256."""
    if module_name not in ALL_MODULES:
        raise HTTPException(status_code=400, detail=f"Unsupported module: '{module_name}'")

    raw_body = await request.body()
    try:
        conn = webhook_connector.authenticate_request(
            db=db,
            factory_id=factory_id,
            api_key=x_api_key,
            signature=x_signature_256,
            raw_body=raw_body,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))

    try:
        body_json = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Webhook body must be valid JSON.")

    rows = body_json.get("records", body_json) if isinstance(body_json, dict) else body_json
    if not isinstance(rows, list):
        rows = [rows]

    result = webhook_connector.ingest(
        db=db,
        factory_id=factory_id,
        module_name=module_name,
        payload=rows,
        connection=conn,
    )
    comp = evaluate_factory_completeness(db, factory_id, module_name=module_name)
    return {
        "result": result.__dict__,
        "data_completeness": comp["data_completeness"],
    }


# =====================================================================
# Option C — Automated Folder / SFTP / Google Drive / Cloud Sync
# =====================================================================
@router.post("/connectors/sync", status_code=status.HTTP_201_CREATED)
def create_sync_connection(
    payload: SyncConnectionCreate,
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    if payload.module_name not in ALL_MODULES:
        raise HTTPException(status_code=400, detail=f"Invalid module_name: '{payload.module_name}'")

    config_json = {
        "sync_mode": payload.sync_mode,
        "folder_path": payload.folder_path,
        "archive_path": payload.archive_path,
        "sftp_host": payload.sftp_host,
        "sftp_port": payload.sftp_port,
        "remote_path": payload.remote_path,
        "bucket_or_folder_id": payload.bucket_or_folder_id,
    }
    creds_blob = {"username": payload.username, "password": payload.password}
    conn = DataConnection(
        factory_id=current_user.factory_id,
        name=payload.name.strip(),
        connector_type=ConnectorType.FOLDER_SFTP_CLOUD.value,
        module_name=payload.module_name,
        config_json=config_json,
        encrypted_credentials=encrypt_secret(json.dumps(creds_blob))
        if (payload.username or payload.password)
        else None,
        sync_interval_minutes=payload.sync_interval_minutes,
        cron_expression=payload.cron_expression,
        is_active=True,
    )
    db.add(conn)
    db.commit()
    db.refresh(conn)

    comp = evaluate_factory_completeness(db, current_user.factory_id, module_name=payload.module_name)
    return {
        "connection": DataConnectionOut.model_validate(conn).model_dump(),
        "data_completeness": comp["data_completeness"],
    }


@router.post("/connectors/sync/{connection_id}/run")
def run_sync_connection_now(
    connection_id: str,
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    conn = db.execute(
        select(DataConnection).where(
            DataConnection.id == connection_id,
            DataConnection.factory_id == current_user.factory_id,
            DataConnection.connector_type == ConnectorType.FOLDER_SFTP_CLOUD.value,
        )
    ).scalar_one_or_none()
    if conn is None:
        raise HTTPException(status_code=404, detail="Sync connection not found.")
    if not conn.module_name:
        raise HTTPException(status_code=400, detail="Sync connection has no target module_name.")

    result = sync_connector.ingest(
        db=db,
        factory_id=current_user.factory_id,
        module_name=conn.module_name,
        payload=conn,
    )
    comp = evaluate_factory_completeness(db, current_user.factory_id, module_name=conn.module_name)
    return {
        "result": result.__dict__,
        "data_completeness": comp["data_completeness"],
    }


@router.get("/connectors/sync/scheduler-status")
def get_scheduler_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    comp = evaluate_factory_completeness(db, current_user.factory_id)
    return {
        "scheduler": sync_scheduler.status(),
        "data_completeness": comp["data_completeness"],
    }


# =====================================================================
# Option D — Drag-and-Drop Messy File Uploader (Zero ERP Changes)
# =====================================================================
@router.post("/ingest/upload/{module_name}")
async def upload_messy_file(
    module_name: str,
    file: UploadFile = File(...),
    preview_only: bool = Form(False),
    deduplicate: bool = Form(False),
    date_format_hint: str = Form("DMY"),
    mapping_json: Optional[str] = Form(None),
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    if module_name not in ALL_MODULES:
        raise HTTPException(status_code=400, detail=f"Unsupported module: '{module_name}'")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    explicit_mapping: Optional[Dict[str, str]] = None
    if mapping_json:
        try:
            explicit_mapping = json.loads(mapping_json)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid mapping_json format.")

    try:
        if preview_only:
            preview = upload_connector.preview_file(
                filename=file.filename or "upload.csv",
                content=content,
                module_name=module_name,
                explicit_mapping=explicit_mapping,
                date_format_hint=date_format_hint,
            )
            comp = evaluate_factory_completeness(db, current_user.factory_id, module_name=module_name)
            return {
                "preview": preview,
                "data_completeness": comp["data_completeness"],
            }

        result = upload_connector.ingest(
            db=db,
            factory_id=current_user.factory_id,
            module_name=module_name,
            payload=(file.filename or "upload.csv", content),
            mapping_json=explicit_mapping,
            date_format_hint=date_format_hint,
            deduplicate=deduplicate,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    comp = evaluate_factory_completeness(db, current_user.factory_id, module_name=module_name)
    return {
        "result": result.__dict__,
        "data_completeness": comp["data_completeness"],
    }


# =====================================================================
# Option E — Vision / OCR Document Parser (Handwritten & Scanned Sheets)
# =====================================================================
@router.post("/ingest/ocr/parse")
async def parse_ocr_document(
    file: UploadFile = File(...),
    doc_type: str = Form("gate_pass"),  # "gate_pass" or "npt_sheet"
    hint_text: Optional[str] = Form(None),
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded document is empty.")

    try:
        preview = ocr_connector.parse_document_preview(
            factory_id=current_user.factory_id,
            filename=file.filename or "scan.png",
            content=content,
            doc_type=doc_type,
            hint_text=hint_text,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    comp = evaluate_factory_completeness(
        db, current_user.factory_id, module_name=preview["target_module"]
    )
    return {
        "preview": preview,
        "data_completeness": comp["data_completeness"],
    }


@router.post("/ingest/ocr/confirm")
def confirm_ocr_document(
    payload: OCRConfirmRequest,
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    try:
        result = ocr_connector.confirm_and_save(
            db=db,
            factory_id=current_user.factory_id,
            preview_id=payload.preview_id,
            confirmed_rows=payload.rows,
            target_module=payload.target_module,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    comp = evaluate_factory_completeness(
        db, current_user.factory_id, module_name=result.module_name
    )
    return {
        "result": result.__dict__,
        "data_completeness": comp["data_completeness"],
    }
