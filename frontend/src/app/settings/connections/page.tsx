"use client";

import { useState } from "react";
import useSWR, { mutate } from "swr";
import {
  CheckCircle2,
  Copy,
  Database,
  FileSpreadsheet,
  FolderSync,
  Play,
  ScanLine,
  ShieldAlert,
  Sliders,
  Upload,
  Webhook,
} from "lucide-react";
import { FactorySettingsPanel } from "@/components/FactorySettingsPanel";
import {
  API_BASE,
  apiRequest,
  DataConnectionItem,
  INGESTION_MODULES,
  IngestionLogItem,
} from "@/lib/api";
import { useWorkspace } from "@/context/WorkspaceContext";

type HubTab = "sql" | "upload_ocr" | "webhooks" | "sync" | "rules";

interface IntrospectedObject {
  name: string;
  type: string;
  columns: { name: string; type: string; nullable: boolean }[];
  suggested_mapping?: Record<string, string>;
}

export default function ConnectionsOnboardingHubPage() {
  const { activeSession } = useWorkspace();
  const token = activeSession?.token || "";
  const factoryId = activeSession?.factory.id || "";

  const [tab, setTab] = useState<HubTab>("sql");
  const [notice, setNotice] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  // SWR live data
  const { data: connData, mutate: mutateConns } = useSWR<{ connections: DataConnectionItem[] }>(
    token ? ["/connectors", token] : null,
    ([u, t]: [string, string]) => apiRequest<{ connections: DataConnectionItem[] }>(u, { token: t })
  );
  const { data: logData, mutate: mutateLogs } = useSWR<{ logs: IngestionLogItem[] }>(
    token ? ["/factory/ingestion-logs", token] : null,
    ([u, t]: [string, string]) => apiRequest<{ logs: IngestionLogItem[] }>(u, { token: t })
  );
  const { data: moduleSchemaData } = useSWR<{
    modules: Record<string, { name: string; type: string; required: string }[]>;
  }>(
    token ? ["/connectors/modules", token] : null,
    ([u, t]: [string, string]) =>
      apiRequest<{ modules: Record<string, { name: string; type: string; required: string }[]> }>(u, {
        token: t,
      })
  );

  const connections = connData?.connections || [];
  const logs = logData?.logs || [];

  // ---- TAB 1: External SQL Wizard ----
  const [sqlForm, setSqlForm] = useState({
    name: "ERP Read Replica",
    dialect: "mssql",
    host: "",
    port: "1433",
    database: "",
    username: "",
    password: "",
    ssl_mode: "prefer",
    module_name: "daily_production",
    ssh_tunnel_enabled: false,
    ssh_host: "",
    ssh_port: "22",
    ssh_username: "",
    ssh_password: "",
  });
  const [selectedSqlConnId, setSelectedSqlConnId] = useState<string>("");
  const [introspectedTables, setIntrospectedTables] = useState<IntrospectedObject[]>([]);
  const [selectedTable, setSelectedTable] = useState<string>("");
  const [mapperModule, setMapperModule] = useState<string>("daily_production");
  const [columnMap, setColumnMap] = useState<Record<string, string>>({});

  // ---- TAB 2: Upload & OCR ----
  const [dropMode, setDropMode] = useState<"file" | "ocr">("file");
  const [uploadModule, setUploadModule] = useState<string>("daily_production");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadPreview, setUploadPreview] = useState<{
    filename: string;
    cleaner_stats: Record<string, number | boolean>;
    normalized_preview_rows: Record<string, unknown>[];
    total_cleaned_rows: number;
  } | null>(null);
  const [ocrDocType, setOcrDocType] = useState<"gate_pass" | "npt_sheet">("gate_pass");
  const [ocrFile, setOcrFile] = useState<File | null>(null);
  const [ocrPreview, setOcrPreview] = useState<{
    preview_id: string;
    target_module: string;
    ocr_engine: string;
    ditto_marks_resolved: number;
    rows: Record<string, unknown>[];
  } | null>(null);

  // ---- TAB 3: Webhooks ----
  const [whName, setWhName] = useState("ERP Live Push");
  const [whModule, setWhModule] = useState<string>("daily_production");
  const [whSnippetLang, setWhSnippetLang] = useState<"curl" | "python">("curl");
  const [whCreds, setWhCreds] = useState<{
    x_api_key: string;
    hmac_secret: string;
    webhook_url_template: string;
  } | null>(null);

  // ---- TAB 4: Folder / SFTP / Cloud Sync ----
  const [syncForm, setSyncForm] = useState({
    name: "Nightly Production Folder Sync",
    module_name: "daily_production",
    sync_mode: "local_folder",
    path: "/data/factory_exports",
    sftp_host: "",
    sftp_port: "22",
    username: "",
    password: "",
    sync_interval_minutes: 15,
  });

  function resetMessages() {
    setNotice(null);
    setErrMsg(null);
  }

  async function refreshAll() {
    await Promise.all([mutateConns(), mutateLogs(), mutate(() => true)]);
  }

  // ---- SQL Handlers ----
  async function handleTestSql() {
    resetMessages();
    try {
      const res = await apiRequest<{ test: { connected: boolean; dialect: string } }>(
        "/connectors/sql/test",
        {
          method: "POST",
          token,
          body: {
            ...sqlForm,
            port: sqlForm.port ? Number(sqlForm.port) : undefined,
            ssh_port: Number(sqlForm.ssh_port || 22),
          },
        }
      );
      setNotice(`Connection verified (${res.test.dialect}, strictly READ-ONLY).`);
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : "Connection test failed");
    }
  }

  async function handleSaveSql(e: React.FormEvent) {
    e.preventDefault();
    resetMessages();
    try {
      const res = await apiRequest<{ connection: DataConnectionItem }>("/connectors/sql", {
        method: "POST",
        token,
        body: {
          ...sqlForm,
          port: sqlForm.port ? Number(sqlForm.port) : undefined,
          ssh_port: Number(sqlForm.ssh_port || 22),
        },
      });
      setSelectedSqlConnId(res.connection.id);
      setNotice("SQL connection saved (Fernet encrypted at rest). Click 'Browse Tables' to map columns.");
      await refreshAll();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to save SQL connection");
    }
  }

  async function handleIntrospect(connId: string) {
    resetMessages();
    try {
      const res = await apiRequest<{ schema: { objects: IntrospectedObject[] } }>(
        "/connectors/sql/introspect",
        {
          method: "POST",
          token,
          body: { connection_id: connId, target_module: mapperModule, include_samples: true },
        }
      );
      setIntrospectedTables(res.schema.objects);
      if (res.schema.objects[0]) {
        setSelectedTable(res.schema.objects[0].name);
        setColumnMap(res.schema.objects[0].suggested_mapping || {});
      }
      setNotice(`Discovered ${res.schema.objects.length} table(s)/view(s).`);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Introspection failed");
    }
  }

  async function handleSaveMappingAndSync(runSync: boolean) {
    resetMessages();
    if (!selectedSqlConnId || !selectedTable) {
      setErrMsg("Select a SQL connection and introspected table first.");
      return;
    }
    try {
      const mapRes = await apiRequest<{ mapping: { id: string } }>("/connectors/sql/map", {
        method: "POST",
        token,
        body: {
          connection_id: selectedSqlConnId,
          module_name: mapperModule,
          source_table_or_sheet: selectedTable,
          mapping_json: columnMap,
        },
      });
      if (runSync) {
        const syncRes = await apiRequest<{ result: { rows_ingested: number } }>(
          `/connectors/sql/sync/${selectedSqlConnId}`,
          {
            method: "POST",
            token,
            body: { module_name: mapperModule, mapping_id: mapRes.mapping.id },
          }
        );
        setNotice(`Mapping saved & synced ${syncRes.result.rows_ingested} rows into ${mapperModule}.`);
        await refreshAll();
      } else {
        setNotice(`Column mapping saved for ${mapperModule}.`);
      }
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Mapping/sync failed");
    }
  }

  // ---- Upload / OCR Handlers ----
  async function handleFileUpload(previewOnly: boolean) {
    if (!uploadFile) {
      setErrMsg("Choose a .csv, .xlsx, .xls, or .pdf file first.");
      return;
    }
    resetMessages();
    const fd = new FormData();
    fd.append("file", uploadFile);
    fd.append("preview_only", String(previewOnly));
    fd.append("date_format_hint", "DMY");
    try {
      if (previewOnly) {
        const res = await apiRequest<{ preview: typeof uploadPreview }>(
          `/ingest/upload/${uploadModule}`,
          { method: "POST", token, formData: fd }
        );
        setUploadPreview(res.preview);
        setNotice("Print-Sheet Cleaner preview ready. Review cleaned rows & RMKS fields before committing.");
      } else {
        const res = await apiRequest<{ result: { rows_ingested: number } }>(
          `/ingest/upload/${uploadModule}`,
          { method: "POST", token, formData: fd }
        );
        setNotice(`Committed ${res.result.rows_ingested} normalized rows into ${uploadModule}.`);
        setUploadPreview(null);
        await refreshAll();
      }
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "File upload failed");
    }
  }

  async function handleOcrParse() {
    if (!ocrFile) {
      setErrMsg("Choose a .png, .jpg, .jpeg, or scanned .pdf first.");
      return;
    }
    resetMessages();
    const fd = new FormData();
    fd.append("file", ocrFile);
    fd.append("doc_type", ocrDocType);
    try {
      const res = await apiRequest<{ preview: typeof ocrPreview }>("/ingest/ocr/parse", {
        method: "POST",
        token,
        formData: fd,
      });
      setOcrPreview(res.preview);
      setNotice(
        `OCR parsed ${res.preview?.rows.length || 0} rows (${res.preview?.ditto_marks_resolved || 0} ditto '"' marks resolved).`
      );
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "OCR parse failed");
    }
  }

  async function handleOcrConfirm() {
    if (!ocrPreview) return;
    resetMessages();
    try {
      const res = await apiRequest<{ result: { rows_ingested: number } }>("/ingest/ocr/confirm", {
        method: "POST",
        token,
        body: {
          preview_id: ocrPreview.preview_id,
          target_module: ocrPreview.target_module,
          rows: ocrPreview.rows,
        },
      });
      setNotice(`Confirmed & saved ${res.result.rows_ingested} OCR rows to ${ocrPreview.target_module}.`);
      setOcrPreview(null);
      await refreshAll();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "OCR confirm failed");
    }
  }

  // ---- Webhook Handlers ----
  async function handleProvisionWebhook(e: React.FormEvent) {
    e.preventDefault();
    resetMessages();
    try {
      const res = await apiRequest<{ credentials_once: typeof whCreds }>("/connectors/webhook", {
        method: "POST",
        token,
        body: { name: whName, module_name: whModule },
      });
      setWhCreds(res.credentials_once);
      setNotice("New API Key & HMAC-SHA256 Secret provisioned (shown once below).");
      await refreshAll();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Webhook creation failed");
    }
  }

  // ---- Sync Handlers ----
  async function handleCreateSync(e: React.FormEvent) {
    e.preventDefault();
    resetMessages();
    try {
      await apiRequest("/connectors/sync", {
        method: "POST",
        token,
        body: {
          name: syncForm.name,
          module_name: syncForm.module_name,
          sync_mode: syncForm.sync_mode,
          folder_path: syncForm.sync_mode === "local_folder" ? syncForm.path : undefined,
          remote_path: syncForm.sync_mode === "sftp" ? syncForm.path : undefined,
          bucket_or_folder_id:
            syncForm.sync_mode !== "local_folder" && syncForm.sync_mode !== "sftp"
              ? syncForm.path
              : undefined,
          sftp_host: syncForm.sftp_host || undefined,
          sftp_port: Number(syncForm.sftp_port || 22),
          username: syncForm.username || undefined,
          password: syncForm.password || undefined,
          sync_interval_minutes: Number(syncForm.sync_interval_minutes || 15),
        },
      });
      setNotice("Automated sync job scheduled with SHA-256 deduplication.");
      await refreshAll();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Failed to create sync job");
    }
  }

  async function handleRunSyncNow(connId: string) {
    resetMessages();
    try {
      const res = await apiRequest<{ result: { rows_ingested: number } }>(
        `/connectors/sync/${connId}/run`,
        { method: "POST", token }
      );
      setNotice(`Sync completed: ${res.result.rows_ingested} rows ingested.`);
      await refreshAll();
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Manual sync failed");
    }
  }

  const sqlConnections = connections.filter((c) => c.connector_type === "SQL_DIRECT");
  const syncConnections = connections.filter((c) => c.connector_type === "FOLDER_SFTP_CLOUD");
  const webhookLogs = logs.filter((l) => l.connector_type === "WEBHOOK_PUSH");
  const activeTableObj = introspectedTables.find((t) => t.name === selectedTable);
  const targetFields = moduleSchemaData?.modules?.[mapperModule] || [];

  const webhookEndpoint = `${API_BASE}/ingest/webhook/${factoryId}/${whModule}`;
  const curlSnippet = `BODY='{"records":[{"production_date":"2026-12-11","line_no":"LINE-01","buyer":"H&M","style_id":"ST-100","sewing_output_qty":950}]}'
SIG=$(printf "%s" "$BODY" | openssl dgst -sha256 -hmac "${whCreds?.hmac_secret || "<HMAC_SECRET>"}" | sed 's/^.* //')
curl -X POST "${webhookEndpoint}" \\
  -H "Content-Type: application/json" \\
  -H "X-API-Key: ${whCreds?.x_api_key || "<X_API_KEY>"}" \\
  -H "X-Signature-256: sha256=$SIG" \\
  -d "$BODY"`;

  const pythonSnippet = `import hashlib, hmac, json, requests

url = "${webhookEndpoint}"
api_key = "${whCreds?.x_api_key || "<X_API_KEY>"}"
secret = "${whCreds?.hmac_secret || "<HMAC_SECRET>"}"
body = json.dumps({"records": [{"production_date": "2026-12-11", "line_no": "LINE-01", "sewing_output_qty": 950}]}).encode()
sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

resp = requests.post(url, data=body, headers={"Content-Type": "application/json", "X-API-Key": api_key, "X-Signature-256": sig})
print(resp.status_code, resp.json())`;

  const tabs: { id: HubTab; label: string; icon: React.ReactNode }[] = [
    { id: "sql", label: "1. External SQL Wizard", icon: <Database className="h-4 w-4" /> },
    { id: "upload_ocr", label: "2. File Upload & OCR Dropzone", icon: <FileSpreadsheet className="h-4 w-4" /> },
    { id: "webhooks", label: "3. Webhooks & API Keys", icon: <Webhook className="h-4 w-4" /> },
    { id: "sync", label: "4. Folder / SFTP / Cloud Sync", icon: <FolderSync className="h-4 w-4" /> },
    { id: "rules", label: "5. Factory Rules & Targets", icon: <Sliders className="h-4 w-4" /> },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-lg font-extrabold text-slate-900">
          Self-Serve Data Connections & Onboarding Hub
        </h1>
        <p className="text-xs text-slate-500">
          Activate any combination of all 5 ingestion channels simultaneously for{" "}
          <b>{activeSession?.factory.name}</b>.
        </p>
      </div>

      {/* 5-Tab Bar */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-2">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => {
              setTab(t.id);
              resetMessages();
            }}
            className={`flex items-center gap-2 rounded-xl border px-3.5 py-2.5 text-xs font-semibold transition ${
              tab === t.id
                ? "border-blue-600 bg-blue-50 text-blue-900 shadow-sm"
                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            {t.icon}
            <span className="truncate">{t.label}</span>
          </button>
        ))}
      </div>

      {notice && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          {notice}
        </div>
      )}
      {errMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-800">
          <ShieldAlert className="h-4 w-4 shrink-0" />
          {errMsg}
        </div>
      )}

      {/* TAB 1: External SQL Wizard + Live Table Browser + Dropdown Column Mapper */}
      {tab === "sql" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <form onSubmit={handleSaveSql} className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
            <h2 className="text-sm font-bold text-slate-900">
              External SQL Server / PostgreSQL / MySQL Connection
            </h2>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <input
                required
                value={sqlForm.name}
                onChange={(e) => setSqlForm({ ...sqlForm, name: e.target.value })}
                placeholder="Connection Name"
                className="col-span-2 rounded-lg border border-slate-300 px-3 py-2"
              />
              <select
                value={sqlForm.dialect}
                onChange={(e) => setSqlForm({ ...sqlForm, dialect: e.target.value })}
                className="rounded-lg border border-slate-300 px-3 py-2"
              >
                <option value="mssql">SQL Server (pyodbc)</option>
                <option value="postgresql">PostgreSQL (psycopg2)</option>
                <option value="mysql">MySQL / MariaDB (pymysql)</option>
                <option value="oracle">Oracle / Generic ODBC</option>
                <option value="sqlite">SQLite (Local Demo)</option>
              </select>
              <select
                value={sqlForm.ssl_mode}
                onChange={(e) => setSqlForm({ ...sqlForm, ssl_mode: e.target.value })}
                className="rounded-lg border border-slate-300 px-3 py-2"
              >
                <option value="prefer">SSL: Prefer</option>
                <option value="require">SSL: Require</option>
                <option value="disable">SSL: Disable</option>
              </select>
              <input
                value={sqlForm.host}
                onChange={(e) => setSqlForm({ ...sqlForm, host: e.target.value })}
                placeholder="Host / Public IP"
                className="rounded-lg border border-slate-300 px-3 py-2"
              />
              <input
                value={sqlForm.port}
                onChange={(e) => setSqlForm({ ...sqlForm, port: e.target.value })}
                placeholder="Port (1433 / 5432 / 3306)"
                className="rounded-lg border border-slate-300 px-3 py-2"
              />
              <input
                required
                value={sqlForm.database}
                onChange={(e) => setSqlForm({ ...sqlForm, database: e.target.value })}
                placeholder="Database Name"
                className="col-span-2 rounded-lg border border-slate-300 px-3 py-2"
              />
              <input
                value={sqlForm.username}
                onChange={(e) => setSqlForm({ ...sqlForm, username: e.target.value })}
                placeholder="Read-only Username"
                className="rounded-lg border border-slate-300 px-3 py-2"
              />
              <input
                type="password"
                value={sqlForm.password}
                onChange={(e) => setSqlForm({ ...sqlForm, password: e.target.value })}
                placeholder="Password (Fernet Encrypted)"
                className="rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-700 pt-1">
              <input
                type="checkbox"
                checked={sqlForm.ssh_tunnel_enabled}
                onChange={(e) => setSqlForm({ ...sqlForm, ssh_tunnel_enabled: e.target.checked })}
              />
              Enable SSH Tunneling (sshtunnel) for private server
            </label>

            {sqlForm.ssh_tunnel_enabled && (
              <div className="grid grid-cols-2 gap-2 rounded-xl bg-slate-50 p-3 text-xs border border-slate-200">
                <input
                  value={sqlForm.ssh_host}
                  onChange={(e) => setSqlForm({ ...sqlForm, ssh_host: e.target.value })}
                  placeholder="SSH Bastion Host"
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5"
                />
                <input
                  value={sqlForm.ssh_port}
                  onChange={(e) => setSqlForm({ ...sqlForm, ssh_port: e.target.value })}
                  placeholder="SSH Port (22)"
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5"
                />
                <input
                  value={sqlForm.ssh_username}
                  onChange={(e) => setSqlForm({ ...sqlForm, ssh_username: e.target.value })}
                  placeholder="SSH Username"
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5"
                />
                <input
                  type="password"
                  value={sqlForm.ssh_password}
                  onChange={(e) => setSqlForm({ ...sqlForm, ssh_password: e.target.value })}
                  placeholder="SSH Password"
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5"
                />
              </div>
            )}

            <div className="flex gap-2 pt-2">
              <button
                type="button"
                onClick={handleTestSql}
                className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Test Connection
              </button>
              <button
                type="submit"
                className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
              >
                Save Encrypted Connection
              </button>
            </div>
          </form>

          {/* Live Table Browser & Dropdown Column Mapper */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
            <h2 className="text-sm font-bold text-slate-900">
              Live Table Browser & Visual Column Mapper
            </h2>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
              <select
                value={selectedSqlConnId}
                onChange={(e) => setSelectedSqlConnId(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-2"
              >
                <option value="">Select SQL Connection...</option>
                {sqlConnections.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
              <select
                value={mapperModule}
                onChange={(e) => setMapperModule(e.target.value)}
                className="rounded-lg border border-slate-300 px-2.5 py-2"
              >
                {INGESTION_MODULES.map((m) => (
                  <option key={m} value={m}>
                    Target: {m}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => selectedSqlConnId && handleIntrospect(selectedSqlConnId)}
                disabled={!selectedSqlConnId}
                className="rounded-lg bg-slate-900 px-3 py-2 font-semibold text-white hover:bg-slate-800 disabled:opacity-40"
              >
                Browse Tables
              </button>
            </div>

            {introspectedTables.length > 0 && (
              <div className="space-y-3">
                <select
                  value={selectedTable}
                  onChange={(e) => {
                    const name = e.target.value;
                    setSelectedTable(name);
                    const found = introspectedTables.find((t) => t.name === name);
                    setColumnMap(found?.suggested_mapping || {});
                  }}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs font-mono"
                >
                  {introspectedTables.map((t) => (
                    <option key={t.name} value={t.name}>
                      {t.type.toUpperCase()}: {t.name} ({t.columns.length} cols)
                    </option>
                  ))}
                </select>

                <div className="max-h-60 overflow-y-auto rounded-xl border border-slate-200 divide-y divide-slate-100 text-xs">
                  {targetFields.map((tf) => (
                    <div key={tf.name} className="flex items-center justify-between gap-2 px-3 py-2">
                      <span className="font-mono text-slate-700">
                        {tf.name}{" "}
                        {tf.required === "true" && <span className="text-rose-500">*</span>}
                      </span>
                      <select
                        value={columnMap[tf.name] || ""}
                        onChange={(e) =>
                          setColumnMap({ ...columnMap, [tf.name]: e.target.value })
                        }
                        className="rounded border border-slate-300 px-2 py-1 text-xs"
                      >
                        <option value="">— Unmapped —</option>
                        {(activeTableObj?.columns || []).map((col) => (
                          <option key={col.name} value={col.name}>
                            {col.name} ({col.type})
                          </option>
                        ))}
                      </select>
                    </div>
                  ))}
                </div>

                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => handleSaveMappingAndSync(false)}
                    className="rounded-lg border border-slate-300 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Save Mapping
                  </button>
                  <button
                    type="button"
                    onClick={() => handleSaveMappingAndSync(true)}
                    className="rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                  >
                    Save & Sync Read-Only Now
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: Instant File Upload & OCR Dropzone */}
      {tab === "upload_ocr" && (
        <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="inline-flex rounded-lg bg-slate-100 p-1 text-xs font-semibold">
              <button
                type="button"
                onClick={() => setDropMode("file")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 ${
                  dropMode === "file" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
                }`}
              >
                <FileSpreadsheet className="h-3.5 w-3.5" />
                Messy CSV / Excel / PDF Upload
              </button>
              <button
                type="button"
                onClick={() => setDropMode("ocr")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 ${
                  dropMode === "ocr" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
                }`}
              >
                <ScanLine className="h-3.5 w-3.5" />
                Vision / OCR Gate Pass & NPT Images
              </button>
            </div>

            {dropMode === "file" ? (
              <select
                value={uploadModule}
                onChange={(e) => setUploadModule(e.target.value)}
                className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-semibold"
              >
                {INGESTION_MODULES.map((m) => (
                  <option key={m} value={m}>
                    Target Module: {m}
                  </option>
                ))}
              </select>
            ) : (
              <select
                value={ocrDocType}
                onChange={(e) => setOcrDocType(e.target.value as "gate_pass" | "npt_sheet")}
                className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-semibold"
              >
                <option value="gate_pass">Security Gate Pass (gate_passes)</option>
                <option value="npt_sheet">NPT / Dashboard Sheet (daily_npt_logs)</option>
              </select>
            )}
          </div>

          {dropMode === "file" ? (
            <>
              <label className="flex flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 p-7 cursor-pointer hover:border-blue-500">
                <Upload className="h-6 w-6 text-slate-400 mb-2" />
                <span className="text-xs font-semibold text-slate-700">
                  {uploadFile ? uploadFile.name : "Drop or browse .csv, .xlsx, .xls, or .pdf print-sheet"}
                </span>
                <input
                  type="file"
                  accept=".csv,.xlsx,.xls,.pdf"
                  className="hidden"
                  onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                />
              </label>

              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => handleFileUpload(true)}
                  className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  1. Preview Cleaned Data & RMKS
                </button>
                <button
                  type="button"
                  onClick={() => handleFileUpload(false)}
                  className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
                >
                  2. Commit to Database
                </button>
              </div>

              {uploadPreview && (
                <div className="space-y-3 border-t border-slate-200 pt-4">
                  <div className="flex flex-wrap gap-2 text-[11px]">
                    <span className="rounded bg-blue-50 text-blue-800 px-2.5 py-1 font-semibold">
                      Banner Rows Skipped: {String(uploadPreview.cleaner_stats.banner_rows_skipped)}
                    </span>
                    <span className="rounded bg-amber-50 text-amber-800 px-2.5 py-1 font-semibold">
                      TOTAL / Summary Rows Cleaned: {String(uploadPreview.cleaner_stats.summary_rows_filtered)}
                    </span>
                    <span className="rounded bg-emerald-50 text-emerald-800 px-2.5 py-1 font-semibold">
                      Forward-Filled Cells: {String(uploadPreview.cleaner_stats.forward_filled_cells)}
                    </span>
                    <span className="rounded bg-rose-50 text-rose-800 px-2.5 py-1 font-semibold">
                      Excel Errors Stripped: {String(uploadPreview.cleaner_stats.error_cells_stripped)}
                    </span>
                  </div>
                  <div className="overflow-x-auto rounded-xl border border-slate-200">
                    <table className="min-w-full text-left text-xs">
                      <thead className="bg-slate-50 text-slate-600">
                        <tr>
                          {uploadPreview.normalized_preview_rows[0] &&
                            Object.keys(uploadPreview.normalized_preview_rows[0]).map((k) => (
                              <th key={k} className="px-3 py-2 font-semibold whitespace-nowrap">
                                {k}
                              </th>
                            ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {uploadPreview.normalized_preview_rows.slice(0, 8).map((r, i) => (
                          <tr key={i}>
                            {Object.keys(uploadPreview.normalized_preview_rows[0]).map((k) => {
                              const isRmksExtracted = k.startsWith("extracted_") || k === "is_subcontract";
                              return (
                                <td
                                  key={k}
                                  className={`px-3 py-2 whitespace-nowrap ${
                                    isRmksExtracted && r[k]
                                      ? "bg-emerald-50 font-bold text-emerald-800"
                                      : "text-slate-700"
                                  }`}
                                >
                                  {r[k] === null || r[k] === undefined ? "—" : String(r[k])}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          ) : (
            <>
              <label className="flex flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 p-7 cursor-pointer hover:border-blue-500">
                <ScanLine className="h-6 w-6 text-slate-400 mb-2" />
                <span className="text-xs font-semibold text-slate-700">
                  {ocrFile ? ocrFile.name : "Drop or browse .png, .jpg, .jpeg, or scanned .pdf"}
                </span>
                <input
                  type="file"
                  accept=".png,.jpg,.jpeg,.pdf"
                  className="hidden"
                  onChange={(e) => setOcrFile(e.target.files?.[0] || null)}
                />
              </label>

              <button
                type="button"
                onClick={handleOcrParse}
                className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
              >
                Parse Handwritten / Scanned Preview
              </button>

              {ocrPreview && (
                <div className="space-y-3 border-t border-slate-200 pt-4">
                  <div className="flex items-center justify-between text-xs">
                    <span>
                      Engine: <b>{ocrPreview.ocr_engine}</b> • Ditto (&quot;) Marks Resolved:{" "}
                      <b>{ocrPreview.ditto_marks_resolved}</b>
                    </span>
                    <button
                      type="button"
                      onClick={handleOcrConfirm}
                      className="rounded-lg bg-emerald-600 px-4 py-2 font-semibold text-white hover:bg-emerald-700"
                    >
                      1-Click Confirm & Commit ({ocrPreview.rows.length} rows)
                    </button>
                  </div>
                  <div className="overflow-x-auto rounded-xl border border-slate-200">
                    <table className="min-w-full text-left text-xs">
                      <thead className="bg-slate-50 text-slate-600">
                        <tr>
                          {ocrPreview.rows[0] &&
                            Object.keys(ocrPreview.rows[0]).map((k) => (
                              <th key={k} className="px-3 py-2 font-semibold whitespace-nowrap">
                                {k}
                              </th>
                            ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {ocrPreview.rows.map((r, i) => (
                          <tr key={i}>
                            {Object.keys(ocrPreview.rows[0]).map((k) => (
                              <td key={k} className="px-3 py-2 whitespace-nowrap text-slate-700">
                                {r[k] === null || r[k] === undefined ? "—" : String(r[k])}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      )}

      {/* TAB 3: Webhooks & API Keys */}
      {tab === "webhooks" && (
        <div className="space-y-5">
          <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
            <form onSubmit={handleProvisionWebhook} className="flex flex-wrap items-end gap-3 text-xs">
              <div className="flex-1 min-w-[200px]">
                <label className="block font-semibold text-slate-600 mb-1">Key Label</label>
                <input
                  value={whName}
                  onChange={(e) => setWhName(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Target Module</label>
                <select
                  value={whModule}
                  onChange={(e) => setWhModule(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-2"
                >
                  {INGESTION_MODULES.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              </div>
              <button
                type="submit"
                className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700"
              >
                Generate / Rotate API Key & HMAC Secret
              </button>
            </form>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <div className="inline-flex rounded-lg bg-slate-100 p-0.5 text-xs font-semibold">
                  <button
                    type="button"
                    onClick={() => setWhSnippetLang("curl")}
                    className={`rounded-md px-3 py-1 ${
                      whSnippetLang === "curl" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
                    }`}
                  >
                    curl Example
                  </button>
                  <button
                    type="button"
                    onClick={() => setWhSnippetLang("python")}
                    className={`rounded-md px-3 py-1 ${
                      whSnippetLang === "python" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600"
                    }`}
                  >
                    Python Example
                  </button>
                </div>
                <button
                  type="button"
                  onClick={() =>
                    navigator.clipboard?.writeText(
                      whSnippetLang === "curl" ? curlSnippet : pythonSnippet
                    )
                  }
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-50"
                >
                  <Copy className="h-3.5 w-3.5" /> Copy Snippet
                </button>
              </div>
              <pre className="overflow-x-auto rounded-xl bg-slate-900 p-4 font-mono text-[11px] text-slate-100">
                {whSnippetLang === "curl" ? curlSnippet : pythonSnippet}
              </pre>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white overflow-hidden">
            <div className="border-b border-slate-200 px-5 py-3 text-xs font-bold text-slate-900">
              Recent Webhook Logs ({webhookLogs.length})
            </div>
            <table className="min-w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-2.5">Module</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Rows Ingested</th>
                  <th className="px-4 py-2.5">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {webhookLogs.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="px-4 py-6 text-center text-slate-500">
                      No webhook pushes received yet.
                    </td>
                  </tr>
                ) : (
                  webhookLogs.map((l) => (
                    <tr key={l.id}>
                      <td className="px-4 py-2.5 font-mono">{l.module_name}</td>
                      <td className="px-4 py-2.5 font-semibold">{l.status}</td>
                      <td className="px-4 py-2.5">{l.rows_ingested}</td>
                      <td className="px-4 py-2.5 text-slate-500">
                        {new Date(l.created_at).toLocaleString()}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 4: Folder / SFTP / Cloud Sync */}
      {tab === "sync" && (
        <div className="space-y-5">
          <form onSubmit={handleCreateSync} className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3 text-xs">
            <h2 className="text-sm font-bold text-slate-900">
              Configure Automated Folder / SFTP / Google Drive / Cloud Sync
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <input
                required
                value={syncForm.name}
                onChange={(e) => setSyncForm({ ...syncForm, name: e.target.value })}
                placeholder="Sync Job Name"
                className="rounded-lg border border-slate-300 px-3 py-2"
              />
              <select
                value={syncForm.sync_mode}
                onChange={(e) => setSyncForm({ ...syncForm, sync_mode: e.target.value })}
                className="rounded-lg border border-slate-300 px-3 py-2"
              >
                <option value="local_folder">Local Watch Folder</option>
                <option value="sftp">SFTP Server (paramiko)</option>
                <option value="google_drive">Google Drive Folder</option>
                <option value="s3">AWS S3 / GCS Bucket</option>
              </select>
              <select
                value={syncForm.module_name}
                onChange={(e) => setSyncForm({ ...syncForm, module_name: e.target.value })}
                className="rounded-lg border border-slate-300 px-3 py-2"
              >
                {INGESTION_MODULES.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
              <input
                value={syncForm.path}
                onChange={(e) => setSyncForm({ ...syncForm, path: e.target.value })}
                placeholder="Local Folder / Remote SFTP Path / Drive Folder ID"
                className="md:col-span-2 rounded-lg border border-slate-300 px-3 py-2"
              />
              <input
                type="number"
                min={1}
                value={syncForm.sync_interval_minutes}
                onChange={(e) =>
                  setSyncForm({ ...syncForm, sync_interval_minutes: Number(e.target.value) })
                }
                placeholder="Interval (mins)"
                className="rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>

            {syncForm.sync_mode === "sftp" && (
              <div className="grid grid-cols-2 md:grid-cols-4 gap-2 pt-1">
                <input
                  value={syncForm.sftp_host}
                  onChange={(e) => setSyncForm({ ...syncForm, sftp_host: e.target.value })}
                  placeholder="SFTP Host"
                  className="rounded-lg border border-slate-300 px-3 py-2"
                />
                <input
                  value={syncForm.sftp_port}
                  onChange={(e) => setSyncForm({ ...syncForm, sftp_port: e.target.value })}
                  placeholder="Port (22)"
                  className="rounded-lg border border-slate-300 px-3 py-2"
                />
                <input
                  value={syncForm.username}
                  onChange={(e) => setSyncForm({ ...syncForm, username: e.target.value })}
                  placeholder="SFTP Username"
                  className="rounded-lg border border-slate-300 px-3 py-2"
                />
                <input
                  type="password"
                  value={syncForm.password}
                  onChange={(e) => setSyncForm({ ...syncForm, password: e.target.value })}
                  placeholder="SFTP Password"
                  className="rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
            )}

            <button
              type="submit"
              className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700"
            >
              Save & Schedule Auto-Sync
            </button>
          </form>

          {syncConnections.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {syncConnections.map((c) => (
                <div key={c.id} className="flex items-center justify-between rounded-xl border border-slate-200 bg-white p-4 text-xs">
                  <div>
                    <div className="font-bold text-slate-900">{c.name}</div>
                    <div className="text-slate-500">
                      Module: <b>{c.module_name}</b> • Every {c.sync_interval_minutes}m
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleRunSyncNow(c.id)}
                    className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 font-semibold text-white hover:bg-slate-800"
                  >
                    <Play className="h-3 w-3" /> Run Now
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* Ingestion History & Error Details */}
          <div className="rounded-2xl border border-slate-200 bg-white overflow-hidden">
            <div className="border-b border-slate-200 px-5 py-3 text-xs font-bold text-slate-900">
              Ingestion History & Error Details ({logs.length})
            </div>
            <div className="overflow-x-auto">
              <table className="min-w-full text-left text-xs">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-2.5">Channel</th>
                    <th className="px-4 py-2.5">Module</th>
                    <th className="px-4 py-2.5">Source</th>
                    <th className="px-4 py-2.5">Status</th>
                    <th className="px-4 py-2.5">Ingested</th>
                    <th className="px-4 py-2.5">Warnings / Errors</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {logs.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-4 py-6 text-center text-slate-500">
                        No ingestion runs recorded yet.
                      </td>
                    </tr>
                  ) : (
                    logs.map((l) => (
                      <tr key={l.id}>
                        <td className="px-4 py-2.5 font-semibold text-blue-700">{l.connector_type}</td>
                        <td className="px-4 py-2.5 font-mono">{l.module_name}</td>
                        <td className="px-4 py-2.5 text-slate-600">{l.source_name || "—"}</td>
                        <td className="px-4 py-2.5 font-semibold">{l.status}</td>
                        <td className="px-4 py-2.5">
                          {l.rows_ingested} / {l.rows_received}
                        </td>
                        <td className="px-4 py-2.5 text-rose-600 max-w-xs truncate">
                          {l.error_message || (l.warnings_json?.length ? l.warnings_json[0] : "—")}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TAB 5: Factory Rules & Targets */}
      {tab === "rules" && (
        <FactorySettingsPanel token={token} onUpdated={() => refreshAll()} />
      )}
    </div>
  );
}
