export type DataCompleteness = "FULL" | "PARTIAL" | "MISSING_SOURCE";

export interface UserProfile {
  id: string;
  factory_id: string;
  email: string;
  full_name: string;
  role: "OWNER" | "MANAGER" | "IE_ADMIN" | "VIEWER";
  is_active: boolean;
}

export interface FactoryProfile {
  id: string;
  name: string;
  code: string;
  country: string;
  timezone: string;
  is_active: boolean;
}

export interface TenantSession {
  token: string;
  user: UserProfile;
  factory: FactoryProfile;
}

export interface ModuleAlert {
  module?: string;
  code: string;
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | "WARNING" | string;
  message: string;
  entity?: string | null;
  value?: unknown;
  threshold?: unknown;
}

export interface OverviewModuleSummary {
  status: DataCompleteness;
  missing_fields: string[];
  kpis: Record<string, unknown>;
  alert_count: number;
}

export interface DashboardOverviewResponse {
  factory_id: string;
  status: DataCompleteness;
  data_completeness: DataCompleteness;
  summary: {
    total_modules: number;
    full_modules: number;
    partial_modules: number;
    missing_modules: number;
    total_alerts: number;
  };
  alerts: ModuleAlert[];
  modules: Record<string, OverviewModuleSummary>;
}

export interface ModuleDetailResponse {
  module_slug: string;
  status: DataCompleteness;
  data_completeness: DataCompleteness;
  missing_fields: string[];
  kpis: Record<string, unknown>;
  alerts: ModuleAlert[];
  series: Record<string, unknown>;
  records: Record<string, unknown>[];
}

export interface AIBriefingResponse {
  briefing_id: string | null;
  factory_id: string;
  period: "morning" | "evening";
  title: string;
  data_completeness: DataCompleteness;
  provider: string;
  model: string;
  sections: {
    factory_pulse: string[];
    bleeding_time_or_money: string[];
    missing_data_warnings: string[];
    top_3_action_items: string[];
  };
  briefing_markdown: string;
  email_format: {
    email_subject: string;
    email_plain_text: string;
    email_html: string;
    copy_ready_text: string;
  };
}

export interface AIChatResponse {
  question: string;
  answer_markdown: string;
  tool_calls_executed: { tool: string; args: Record<string, unknown> }[];
  cited_modules: string[];
  missing_data_notices: string[];
  provider: string;
  model: string;
  data_completeness: DataCompleteness;
}

export interface ExplainAlertResponse {
  alert_code: string;
  module_slug: string;
  entity: string | null;
  scoped_line_id: string | null;
  root_cause_narrative: string;
  correlated_signals: { module: string; signal: string }[];
  recommended_actions: string[];
  missing_data_caveats: string[];
  provider: string;
  model: string;
  data_completeness: DataCompleteness;
}

export interface FactorySettingsData {
  id: string;
  factory_id: string;
  cost_per_minute_bdt: number;
  standard_monthly_hours: number;
  ot_multiplier: number;
  absenteeism_alert_threshold_pct: number;
  cut_to_ship_alert_pct: number;
  efficiency_alert_pct: number;
  currency: string;
  ai_provider: string;
  ai_model: string | null;
}

export interface DataConnectionItem {
  id: string;
  factory_id: string;
  name: string;
  connector_type: string;
  module_name: string | null;
  is_active: boolean;
  config_json: Record<string, unknown>;
  api_key_prefix: string | null;
  sync_interval_minutes: number | null;
  last_synced_at: string | null;
  last_status: string | null;
  last_error: string | null;
  created_at: string;
}

export interface IngestionLogItem {
  id: string;
  connector_type: string;
  module_name: string;
  source_name: string | null;
  file_checksum: string | null;
  status: string;
  rows_received: number;
  rows_ingested: number;
  rows_skipped: number;
  warnings_json: string[];
  error_message: string | null;
  created_at: string;
}

export const INGESTION_MODULES = [
  "daily_production",
  "daily_attendance",
  "daily_overtime",
  "daily_npt_logs",
  "monthly_npt_summary",
  "sample_tracker",
  "commercial_orders",
  "commercial_shipments",
  "after_shipment_reconciliation",
  "inventory_ledger",
  "gate_passes",
] as const;

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export async function apiRequest<T>(
  path: string,
  options: {
    method?: string;
    token?: string | null;
    body?: unknown;
    formData?: FormData;
  } = {}
): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.token) {
    headers["Authorization"] = `Bearer ${options.token}`;
  }
  if (!options.formData && options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(`${API_BASE}${path}`, {
    method: options.method || "GET",
    headers,
    body: options.formData
      ? options.formData
      : options.body !== undefined
        ? JSON.stringify(options.body)
        : undefined,
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail =
      typeof data.detail === "string"
        ? data.detail
        : data.detail?.error || JSON.stringify(data.detail || "Request failed");
    throw new Error(detail);
  }
  return data as T;
}

export function buildQueryString(params: Record<string, string | undefined | null>): string {
  const usp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") {
      usp.set(k, v);
    }
  });
  const s = usp.toString();
  return s ? `?${s}` : "";
}
