"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import {
  AlertTriangle,
  ArrowLeft,
  Download,
  Filter,
  Search,
  Sparkles,
} from "lucide-react";
import { CompletenessBadge } from "@/components/CompletenessBadge";
import { ExplainAlertModal } from "@/components/ExplainAlertModal";
import { ModuleCharts } from "@/components/ModuleCharts";
import {
  apiRequest,
  buildQueryString,
  ModuleAlert,
  ModuleDetailResponse,
} from "@/lib/api";
import { MODULE_CATALOG } from "@/lib/modules";
import { useWorkspace } from "@/context/WorkspaceContext";

function exportRecordsToCSV(slug: string, records: Record<string, unknown>[]) {
  if (!records.length) return;
  const cols = Object.keys(records[0]);
  const escapeCsv = (val: unknown) => {
    if (val === null || val === undefined) return "";
    const str = typeof val === "object" ? JSON.stringify(val) : String(val);
    if (str.includes(",") || str.includes('"') || str.includes("\n")) {
      return `"${str.replace(/"/g, '""')}"`;
    }
    return str;
  };
  const csv = [
    cols.join(","),
    ...records.map((r) => cols.map((c) => escapeCsv(r[c])).join(",")),
  ].join("\n");

  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${slug}_report_${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export default function ModuleDrillDownPage() {
  const params = useParams<{ slug: string }>();
  const slug = params?.slug || "production";
  const meta = MODULE_CATALOG.find((m) => m.slug === slug);

  const { activeSession, dateFrom, dateTo } = useWorkspace();
  const [buyer, setBuyer] = useState("");
  const [styleId, setStyleId] = useState("");
  const [lineId, setLineId] = useState("");
  const [search, setSearch] = useState("");
  const [selectedAlert, setSelectedAlert] = useState<ModuleAlert | null>(null);

  const apiUrl = activeSession
    ? `/modules/${slug}${buildQueryString({
        factory_id: activeSession.factory.id,
        date_from: dateFrom,
        date_to: dateTo,
        buyer: buyer.trim() || undefined,
        style_id: styleId.trim() || undefined,
        line_id: lineId.trim() || undefined,
      })}`
    : null;

  const { data, isLoading, error } = useSWR<ModuleDetailResponse>(
    apiUrl && activeSession ? [apiUrl, activeSession.token] : null,
    ([u, token]: [string, string]) => apiRequest<ModuleDetailResponse>(u, { token })
  );

  const filteredRecords = useMemo(() => {
    const rows = data?.records || [];
    if (!search.trim()) return rows;
    const q = search.toLowerCase();
    return rows.filter((r) =>
      Object.values(r).some((v) => String(v ?? "").toLowerCase().includes(q))
    );
  }, [data?.records, search]);

  const tableCols = useMemo(() => {
    if (!filteredRecords.length) return [];
    return Object.keys(filteredRecords[0]).filter((k) => k !== "id");
  }, [filteredRecords]);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            href="/"
            className="rounded-lg border border-slate-200 bg-white p-2 text-slate-600 hover:bg-slate-100"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className="text-lg font-extrabold text-slate-900">
                {meta?.title || slug}
              </h1>
              {data && <CompletenessBadge status={data.status} size="md" />}
            </div>
            <p className="text-xs text-slate-500">
              {meta?.subtitle || "Deterministic Module Analytics"} • Range: {dateFrom} to {dateTo}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => exportRecordsToCSV(slug, filteredRecords)}
          disabled={!filteredRecords.length}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-40"
        >
          <Download className="h-3.5 w-3.5" />
          Export to CSV ({filteredRecords.length})
        </button>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2.5 rounded-xl border border-slate-200 bg-white p-3.5">
        <Filter className="h-4 w-4 text-slate-400" />
        <input
          value={buyer}
          onChange={(e) => setBuyer(e.target.value)}
          placeholder="Filter Buyer (e.g. H&M)"
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs focus:border-blue-500 focus:outline-none"
        />
        <input
          value={styleId}
          onChange={(e) => setStyleId(e.target.value)}
          placeholder="Filter Style ID"
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs focus:border-blue-500 focus:outline-none"
        />
        <input
          value={lineId}
          onChange={(e) => setLineId(e.target.value)}
          placeholder="Filter Line (e.g. LINE-04)"
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs focus:border-blue-500 focus:outline-none"
        />
        <div className="relative ml-auto min-w-[200px]">
          <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search table rows..."
            className="w-full rounded-lg border border-slate-300 pl-8 pr-3 py-1.5 text-xs focus:border-blue-500 focus:outline-none"
          />
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-xs text-rose-700">
          {error.message}
        </div>
      )}

      {/* Missing fields banner */}
      {data && data.missing_fields.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <div>
            <b>{data.status} Mode:</b> Missing source fields:{" "}
            <span className="font-mono font-semibold">
              {data.missing_fields.join(", ")}
            </span>
          </div>
          <Link
            href="/settings/connections"
            className="rounded-lg bg-amber-600 px-3 py-1 text-[11px] font-semibold text-white hover:bg-amber-700"
          >
            Connect / Upload Missing Data
          </Link>
        </div>
      )}

      {/* KPI Strip */}
      {isLoading ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
          {[0, 1, 2, 3, 4].map((i) => (
            <div key={i} className="h-20 animate-pulse rounded-xl border border-slate-200 bg-white" />
          ))}
        </div>
      ) : data && Object.keys(data.kpis).length > 0 ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
          {Object.entries(data.kpis)
            .filter(([, v]) => typeof v !== "object" || v === null)
            .map(([k, v]) => (
              <div
                key={k}
                className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
              >
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 truncate">
                  {k.replace(/_/g, " ")}
                </div>
                <div className="mt-1 text-lg font-extrabold text-slate-900">
                  {v === null || v === undefined
                    ? "—"
                    : typeof v === "number"
                      ? v.toLocaleString(undefined, { maximumFractionDigits: 2 })
                      : String(v)}
                </div>
              </div>
            ))}
        </div>
      ) : null}

      {/* Interactive Recharts Visualizations */}
      {data && <ModuleCharts slug={slug} series={data.series} />}

      {/* Module Alerts */}
      {data && data.alerts.length > 0 && (
        <div className="rounded-2xl border border-slate-200 bg-white overflow-hidden">
          <div className="flex items-center gap-2 border-b border-slate-200 px-5 py-3 text-xs font-bold text-slate-900">
            <AlertTriangle className="h-4 w-4 text-amber-600" />
            Module Alerts ({data.alerts.length})
          </div>
          <div className="divide-y divide-slate-100">
            {data.alerts.map((al, i) => (
              <div key={i} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 text-xs">
                <div>
                  <span className="font-mono font-bold text-rose-700 mr-2">{al.code}</span>
                  <span className="text-slate-700">{al.message}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedAlert({ ...al, module: slug })}
                  className="inline-flex items-center gap-1 rounded-lg bg-blue-50 border border-blue-200 px-2.5 py-1 text-[11px] font-semibold text-blue-700 hover:bg-blue-100"
                >
                  <Sparkles className="h-3 w-3" />
                  Explain Why (AI)
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Drill-Down Records Table */}
      <div className="rounded-2xl border border-slate-200 bg-white shadow-sm overflow-hidden">
        <div className="border-b border-slate-200 px-5 py-3.5 flex items-center justify-between">
          <h2 className="text-xs font-bold text-slate-900">
            Drill-Down Records ({filteredRecords.length})
          </h2>
        </div>

        {isLoading ? (
          <div className="p-5 space-y-2">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="h-10 animate-pulse rounded bg-slate-100" />
            ))}
          </div>
        ) : filteredRecords.length === 0 ? (
          <div className="px-5 py-10 text-center text-xs text-slate-500">
            No records found for this module and filter selection. Connect or upload data in the{" "}
            <Link href="/settings/connections" className="font-semibold text-blue-600 underline">
              Data Connections Hub
            </Link>
            .
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  {tableCols.map((c) => (
                    <th key={c} className="px-4 py-2.5 font-semibold whitespace-nowrap">
                      {c.replace(/_/g, " ")}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredRecords.slice(0, 100).map((row, rIdx) => (
                  <tr key={rIdx} className="hover:bg-slate-50/70">
                    {tableCols.map((c) => {
                      const val = row[c];
                      return (
                        <td key={c} className="px-4 py-2.5 text-slate-700 whitespace-nowrap">
                          {val === null || val === undefined
                            ? "—"
                            : typeof val === "object"
                              ? JSON.stringify(val)
                              : String(val)}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ExplainAlertModal alert={selectedAlert} onClose={() => setSelectedAlert(null)} />
    </div>
  );
}
