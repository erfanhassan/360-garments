"use client";

import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import {
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  Database,
  Sparkles,
} from "lucide-react";
import { BriefingBanner } from "@/components/BriefingBanner";
import { ExplainAlertModal } from "@/components/ExplainAlertModal";
import {
  apiRequest,
  buildQueryString,
  DashboardOverviewResponse,
  ModuleAlert,
  OverviewModuleSummary,
} from "@/lib/api";
import { formatKpiValue, MODULE_CATALOG, ModuleCardMeta } from "@/lib/modules";
import { useWorkspace } from "@/context/WorkspaceContext";

function resolveCardBadge(
  mod: OverviewModuleSummary | undefined,
  moduleAlerts: ModuleAlert[]
): { label: string; cls: string } {
  if (!mod || mod.status === "MISSING_SOURCE") {
    return {
      label: "Missing Source",
      cls: "bg-slate-100 text-slate-600 border-slate-200",
    };
  }
  const hasCritical = moduleAlerts.some((a) => a.severity === "CRITICAL");
  const hasHighOrWarn = moduleAlerts.length > 0;

  if (hasCritical) {
    return {
      label: "Critical",
      cls: "bg-rose-50 text-rose-700 border-rose-200",
    };
  }
  if (mod.status === "PARTIAL") {
    const missingLabel = mod.missing_fields?.[0]
      ? `Partial Data — Missing ${mod.missing_fields[0]}`
      : "Partial Data";
    return {
      label: missingLabel,
      cls: "bg-amber-50 text-amber-800 border-amber-200",
    };
  }
  if (hasHighOrWarn) {
    return {
      label: `Warning (${moduleAlerts.length})`,
      cls: "bg-amber-50 text-amber-800 border-amber-200",
    };
  }
  return {
    label: "Healthy",
    cls: "bg-emerald-50 text-emerald-700 border-emerald-200",
  };
}

function resolvePrimaryMetric(
  meta: ModuleCardMeta,
  kpis: Record<string, unknown> | undefined
): { label: string; value: string } {
  if (!kpis) return { label: meta.primaryLabel, value: "—" };
  const primary = kpis[meta.primaryKpiKey];
  if (primary !== null && primary !== undefined) {
    return {
      label: meta.primaryLabel,
      value: formatKpiValue(primary, meta.primaryPrefix, meta.primarySuffix),
    };
  }
  if (meta.fallbackPrimaryKey && kpis[meta.fallbackPrimaryKey] !== undefined) {
    return {
      label: meta.fallbackPrimaryLabel || meta.primaryLabel,
      value: formatKpiValue(kpis[meta.fallbackPrimaryKey]),
    };
  }
  return { label: meta.primaryLabel, value: "—" };
}

export default function CommandCenterPage() {
  const { activeSession, dateFrom, dateTo } = useWorkspace();
  const [selectedAlert, setSelectedAlert] = useState<ModuleAlert | null>(null);

  const overviewUrl = activeSession
    ? `/dashboard/overview${buildQueryString({
        factory_id: activeSession.factory.id,
        date_from: dateFrom,
        date_to: dateTo,
      })}`
    : null;

  const { data: overview, isLoading } = useSWR<DashboardOverviewResponse>(
    overviewUrl && activeSession ? [overviewUrl, activeSession.token] : null,
    ([url, token]: [string, string]) => apiRequest<DashboardOverviewResponse>(url, { token })
  );

  const alerts = overview?.alerts || [];

  return (
    <div className="space-y-6">
      {/* 1. Collapsible AI Morning/Evening Briefing Banner */}
      <BriefingBanner />

      {/* 2. 11 Interactive Module Cards Grid */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-slate-900">
              11-Module Executive Command Center
            </h2>
            <p className="text-xs text-slate-500">
              Click any module card for interactive charts, drill-down tables, and CSV export.
            </p>
          </div>
          {overview?.status === "MISSING_SOURCE" && (
            <Link
              href="/settings/connections"
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700"
            >
              <Database className="h-3.5 w-3.5" />
              Connect Your First Data Source
            </Link>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
          {MODULE_CATALOG.map((meta) => {
            if (isLoading) {
              return (
                <div
                  key={meta.slug}
                  className="h-40 animate-pulse rounded-2xl border border-slate-200 bg-white p-5"
                />
              );
            }

            const modData = overview?.modules?.[meta.slug];
            const modAlerts = alerts.filter((a) => a.module === meta.slug);
            const badge = resolveCardBadge(modData, modAlerts);
            const primary = resolvePrimaryMetric(meta, modData?.kpis);
            const secondaryVal = formatKpiValue(
              modData?.kpis?.[meta.secondaryKpiKey],
              meta.secondaryPrefix,
              meta.secondarySuffix
            );

            return (
              <Link
                key={meta.slug}
                href={`/modules/${meta.slug}`}
                className="group flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-5 shadow-sm hover:border-blue-400 hover:shadow-md transition"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-bold text-slate-900 group-hover:text-blue-700 transition">
                      {meta.title}
                    </h3>
                    <p className="text-[11px] text-slate-500">{meta.subtitle}</p>
                  </div>
                  <ArrowUpRight className="h-4 w-4 text-slate-400 group-hover:text-blue-600 shrink-0" />
                </div>

                <div className="my-4">
                  <div className="text-[11px] font-medium text-slate-500">
                    {primary.label}
                  </div>
                  <div className="text-2xl font-extrabold tracking-tight text-slate-900">
                    {primary.value}
                  </div>
                </div>

                <div className="flex items-center justify-between gap-2 border-t border-slate-100 pt-3">
                  <div className="text-[11px] text-slate-600 truncate">
                    {meta.secondaryLabel}: <b className="text-slate-900">{secondaryVal}</b>
                  </div>
                  <span
                    className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold truncate max-w-[165px] ${badge.cls}`}
                    title={badge.label}
                  >
                    {badge.label}
                  </span>
                </div>
              </Link>
            );
          })}
        </div>
      </section>

      {/* 3. Live Exception & Alert Feed with "Explain Why (AI)" */}
      <section className="rounded-2xl border border-slate-200 bg-white shadow-sm overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-amber-600" />
            <h2 className="text-sm font-bold text-slate-900">
              Live Exception & Alert Feed ({alerts.length})
            </h2>
          </div>
          <span className="text-[11px] text-slate-500">
            Click &quot;Explain Why (AI)&quot; for cross-module root-cause correlation
          </span>
        </div>

        {isLoading ? (
          <div className="p-5 space-y-2.5">
            {[0, 1, 2].map((i) => (
              <div key={i} className="h-12 animate-pulse rounded-xl bg-slate-100" />
            ))}
          </div>
        ) : alerts.length === 0 ? (
          <div className="flex items-center gap-2.5 px-5 py-8 text-xs text-slate-500 justify-center">
            <CheckCircle2 className="h-4 w-4 text-emerald-500" />
            No active rule-break alerts in the selected date window.
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {alerts.map((al, idx) => {
              const sevCls =
                al.severity === "CRITICAL"
                  ? "bg-rose-100 text-rose-800"
                  : al.severity === "HIGH"
                    ? "bg-amber-100 text-amber-800"
                    : "bg-slate-100 text-slate-700";
              return (
                <div
                  key={`${al.code}-${idx}`}
                  className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 hover:bg-slate-50/70"
                >
                  <div className="flex items-start gap-3 min-w-0 flex-1">
                    <span
                      className={`rounded-md px-2 py-0.5 text-[10px] font-bold uppercase shrink-0 mt-0.5 ${sevCls}`}
                    >
                      {al.severity}
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <span className="font-mono font-bold text-slate-900">{al.code}</span>
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                          {al.module}
                        </span>
                        {al.entity && (
                          <span className="text-[11px] font-semibold text-blue-700">
                            {al.entity}
                          </span>
                        )}
                      </div>
                      <p className="mt-0.5 text-xs text-slate-600">{al.message}</p>
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={() => setSelectedAlert(al)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-100 shrink-0"
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    Explain Why (AI)
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </section>

      <ExplainAlertModal alert={selectedAlert} onClose={() => setSelectedAlert(null)} />
    </div>
  );
}
