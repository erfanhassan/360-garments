from contextlib import contextmanager
import json
from typing import Any, Dict, Generator, List, Optional
from urllib.parse import quote_plus

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.connectors.base import ConnectorAdapter, ConnectorResult
from app.connectors.sql_guard import quote_safe_identifier, validate_read_only_sql
from app.core.config import get_settings
from app.core.constants import ConnectorType
from app.core.security import decrypt_secret
from app.models import ColumnMapping, DataConnection
from app.services.ingestion_service import auto_suggest_mapping, ingest_rows


class DirectSQLConnector(ConnectorAdapter):
    """
    Option A — Direct External SQL Databases (MSSQL, PostgreSQL, MySQL/MariaDB, Oracle/ODBC, SQLite).
    Features:
    - Encrypted credentials at rest (Fernet)
    - SSL/TLS mode support
    - Optional SSH Tunneling (sshtunnel) for private on-prem servers
    - Strictly READ-ONLY execution (AST/regex guard + read-only transaction + timeouts)
    - Schema introspection & Visual Column Mapper sync
    """

    connector_type = ConnectorType.SQL_DIRECT.value

    def _build_sqlalchemy_url(
        self,
        config: Dict[str, Any],
        credentials: Dict[str, Any],
        host_override: Optional[str] = None,
        port_override: Optional[int] = None,
    ) -> tuple[str, Dict[str, Any]]:
        dialect = (config.get("dialect") or "postgresql").lower()
        host = host_override or config.get("host", "localhost")
        port = port_override or config.get("port")
        database = config.get("database", "")
        username = credentials.get("username") or config.get("username") or ""
        password = credentials.get("password") or ""
        ssl_mode = config.get("ssl_mode") or "prefer"
        settings = get_settings()
        timeout = int(config.get("connect_timeout", settings.SQL_CONNECT_TIMEOUT_SECONDS))

        u = quote_plus(username)
        p = quote_plus(password)

        if dialect == "sqlite":
            # Primarily for local testing/demo read replicas
            db_path = database or ":memory:"
            return f"sqlite:///{db_path}", {"timeout": timeout}

        if dialect in ("postgresql", "postgres"):
            port = port or 5432
            url = f"postgresql+psycopg2://{u}:{p}@{host}:{port}/{database}"
            connect_args = {
                "connect_timeout": timeout,
                "sslmode": ssl_mode,
                "options": f"-c default_transaction_read_only=on -c statement_timeout={settings.SQL_QUERY_TIMEOUT_SECONDS * 1000}",
            }
            return url, connect_args

        if dialect in ("mysql", "mariadb"):
            port = port or 3306
            url = f"mysql+pymysql://{u}:{p}@{host}:{port}/{database}"
            connect_args: Dict[str, Any] = {
                "connect_timeout": timeout,
                "read_timeout": settings.SQL_QUERY_TIMEOUT_SECONDS,
            }
            if ssl_mode in ("require", "verify-ca", "verify-full"):
                connect_args["ssl"] = {"ssl_mode": ssl_mode}
            return url, connect_args

        if dialect in ("mssql", "sqlserver", "odbc"):
            port = port or 1433
            driver = quote_plus(config.get("odbc_driver") or "ODBC Driver 18 for SQL Server")
            encrypt = "yes" if ssl_mode not in ("disable", "off") else "no"
            trust_cert = "yes" if ssl_mode in ("prefer", "require", "allow") else "no"
            url = (
                f"mssql+pyodbc://{u}:{p}@{host}:{port}/{database}"
                f"?driver={driver}&Encrypt={encrypt}&TrustServerCertificate={trust_cert}"
                f"&ApplicationIntent=ReadOnly&Connection+Timeout={timeout}"
            )
            return url, {"timeout": timeout}

        if dialect == "oracle":
            port = port or 1521
            url = f"oracle+oracledb://{u}:{p}@{host}:{port}/?service_name={database}"
            return url, {}

        raise ValueError(f"Unsupported SQL dialect: '{dialect}'")

    @contextmanager
    def _open_readonly_engine(
        self, config: Dict[str, Any], credentials: Dict[str, Any]
    ) -> Generator[Engine, None, None]:
        ssh_enabled = bool(config.get("ssh_tunnel_enabled", False))
        tunnel = None
        engine: Optional[Engine] = None
        try:
            host_override = None
            port_override = None

            if ssh_enabled:
                from sshtunnel import SSHTunnelForwarder

                ssh_host = config["ssh_host"]
                ssh_port = int(config.get("ssh_port", 22))
                ssh_user = credentials.get("ssh_username") or config.get("ssh_username")
                ssh_password = credentials.get("ssh_password")
                ssh_pkey = credentials.get("ssh_private_key_path")
                remote_host = config.get("host", "127.0.0.1")
                remote_port = int(config.get("port", 5432))

                tunnel = SSHTunnelForwarder(
                    (ssh_host, ssh_port),
                    ssh_username=ssh_user,
                    ssh_password=ssh_password,
                    ssh_pkey=ssh_pkey,
                    remote_bind_address=(remote_host, remote_port),
                )
                tunnel.start()
                host_override = "127.0.0.1"
                port_override = tunnel.local_bind_port

            url, connect_args = self._build_sqlalchemy_url(
                config, credentials, host_override=host_override, port_override=port_override
            )
            engine = create_engine(url, connect_args=connect_args, pool_pre_ping=True)
            yield engine
        finally:
            if engine is not None:
                engine.dispose()
            if tunnel is not None:
                tunnel.stop()

    def _enter_readonly_session(self, conn, dialect: str) -> None:
        d = (dialect or "").lower()
        if d == "sqlite":
            conn.execute(text("PRAGMA query_only = ON"))
        elif d in ("postgresql", "postgres"):
            conn.execute(text("SET TRANSACTION READ ONLY"))
        elif d in ("mysql", "mariadb"):
            conn.execute(text("SET TRANSACTION READ ONLY"))
        elif d in ("mssql", "sqlserver", "odbc"):
            conn.execute(text("SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED"))

    def test_connection(
        self, config: Dict[str, Any], credentials: Dict[str, Any]
    ) -> Dict[str, Any]:
        dialect = (config.get("dialect") or "postgresql").lower()
        with self._open_readonly_engine(config, credentials) as engine:
            with engine.connect() as conn:
                self._enter_readonly_session(conn, dialect)
                probe = "SELECT 1 FROM DUAL" if dialect == "oracle" else "SELECT 1"
                conn.execute(text(probe)).scalar()
        return {"connected": True, "dialect": dialect, "read_only_enforced": True}

    def introspect_schema(
        self,
        config: Dict[str, Any],
        credentials: Dict[str, Any],
        schema_name: Optional[str] = None,
        include_samples: bool = True,
        target_module: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Introspect external SQL tables & views, their columns, types, and sample rows,
        plus auto-suggested mappings when `target_module` is supplied.
        """
        dialect = (config.get("dialect") or "postgresql").lower()
        settings = get_settings()
        sample_limit = settings.SQL_MAX_INTROSPECT_ROWS

        objects: List[Dict[str, Any]] = []
        with self._open_readonly_engine(config, credentials) as engine:
            insp = inspect(engine)
            table_names = insp.get_table_names(schema=schema_name)
            try:
                view_names = insp.get_view_names(schema=schema_name)
            except Exception:
                view_names = []

            with engine.connect() as conn:
                self._enter_readonly_session(conn, dialect)

                for obj_type, names in (("table", table_names), ("view", view_names)):
                    for name in names:
                        cols = insp.get_columns(name, schema=schema_name)
                        col_list = [
                            {
                                "name": c["name"],
                                "type": str(c["type"]),
                                "nullable": bool(c.get("nullable", True)),
                            }
                            for c in cols
                        ]
                        sample_rows: List[Dict[str, Any]] = []
                        if include_samples:
                            safe_name = quote_safe_identifier(
                                f"{schema_name}.{name}" if schema_name else name
                            )
                            q = (
                                f"SELECT TOP {sample_limit} * FROM {safe_name}"
                                if dialect in ("mssql", "sqlserver", "odbc")
                                else f"SELECT * FROM {safe_name} LIMIT {sample_limit}"
                            )
                            validate_read_only_sql(q, dialect=dialect)
                            try:
                                res = conn.execute(text(q))
                                keys = list(res.keys())
                                for r in res.fetchall():
                                    sample_rows.append(
                                        {k: (str(v) if v is not None else None) for k, v in zip(keys, r)}
                                    )
                            except Exception:
                                sample_rows = []

                        entry: Dict[str, Any] = {
                            "name": name,
                            "type": obj_type,
                            "schema": schema_name,
                            "columns": col_list,
                            "sample_rows": sample_rows,
                        }
                        if target_module:
                            entry["suggested_mapping"] = auto_suggest_mapping(
                                [c["name"] for c in col_list], target_module
                            )
                        objects.append(entry)

        return {"dialect": dialect, "objects": objects, "object_count": len(objects)}

    def execute_readonly_query(
        self,
        config: Dict[str, Any],
        credentials: Dict[str, Any],
        query: str,
        max_rows: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        dialect = (config.get("dialect") or "postgresql").lower()
        _, safe_sql = validate_read_only_sql(query, dialect=dialect)
        settings = get_settings()
        limit = max_rows or settings.SQL_MAX_SYNC_ROWS

        with self._open_readonly_engine(config, credentials) as engine:
            with engine.connect() as conn:
                self._enter_readonly_session(conn, dialect)
                res = conn.execute(text(safe_sql))
                keys = list(res.keys())
                rows = res.fetchmany(limit)
                return [dict(zip(keys, r)) for r in rows]

    def ingest(
        self,
        db: Session,
        factory_id: str,
        module_name: str,
        payload: Any,
        **kwargs: Any,
    ) -> ConnectorResult:
        """
        Execute mapped read-only SQL sync for a saved DataConnection + ColumnMapping.
        `payload` should be a DataConnection instance.
        """
        connection: DataConnection = payload
        credentials = (
            json.loads(decrypt_secret(connection.encrypted_credentials))
            if connection.encrypted_credentials
            else {}
        )
        mapping_obj: Optional[ColumnMapping] = kwargs.get("column_mapping")
        custom_query = kwargs.get("custom_query") or (
            mapping_obj.custom_select_query if mapping_obj else None
        )
        source_table = kwargs.get("source_table") or (
            mapping_obj.source_table_or_sheet if mapping_obj else None
        )

        if custom_query:
            query = custom_query
        elif source_table:
            safe_tbl = quote_safe_identifier(source_table)
            query = f"SELECT * FROM {safe_tbl}"
        else:
            raise ValueError("Either a mapped source_table or custom_select_query is required for SQL sync.")

        raw_rows = self.execute_readonly_query(connection.config_json, credentials, query)
        explicit_mapping = mapping_obj.mapping_json if mapping_obj else kwargs.get("mapping_json")
        date_hint = mapping_obj.date_format_hint if mapping_obj else "DMY"

        log = ingest_rows(
            db=db,
            factory_id=factory_id,
            module_name=module_name,
            connector_type=self.connector_type,
            rows=raw_rows,
            source_name=f"sql:{connection.name}:{source_table or 'custom_query'}",
            connection_id=connection.id,
            explicit_mapping=explicit_mapping,
            date_format_hint=date_hint,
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
