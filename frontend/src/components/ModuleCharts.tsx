"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

export function ModuleCharts({
  slug,
  series,
}: {
  slug: string;
  series: Record<string, unknown>;
}) {
  if (!series || Object.keys(series).length === 0) return null;

  // 1. NPT: 6-Month Trend (Time vs BDT Loss) + Department Breakdown
  if (slug === "npt") {
    const trend = (series.six_month_trend as Record<string, unknown>[]) || [];
    const byDept = (series.by_department as Record<string, unknown>[]) || [];
    if (!trend.length && !byDept.length) return null;
    return (
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {trend.length > 0 && (
          <div className="rounded-2xl border border-slate-200 bg-white p-5">
            <h3 className="text-xs font-bold text-slate-800 mb-3">
              NPT Monthly Trend: Lost Minutes vs BDT Loss
            </h3>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={trend}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="year_month" tick={{ fontSize: 11 }} />
                  <YAxis yAxisId="left" tick={{ fontSize: 11 }} />
                  <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar yAxisId="left" dataKey="npt_minutes" name="NPT Mins" fill="#2563eb" radius={[4, 4, 0, 0]} />
                  <Line yAxisId="right" type="monotone" dataKey="bdt_loss" name="BDT Loss" stroke="#dc2626" strokeWidth={2} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}
        {byDept.length > 0 && (
          <div className="rounded-2xl border border-slate-200 bg-white p-5">
            <h3 className="text-xs font-bold text-slate-800 mb-3">
              NPT Loss by Responsible Department
            </h3>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={byDept}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="department" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="npt_minutes" name="NPT Mins" fill="#f59e0b" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="bdt_loss" name="BDT Loss" fill="#ef4444" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}
      </div>
    );
  }

  // 2. Production: Output vs Target Bar Chart
  if (slug === "production") {
    const byLine = (series.by_line as Record<string, unknown>[]) || [];
    if (!byLine.length) return null;
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-5">
        <h3 className="text-xs font-bold text-slate-800 mb-3">
          Daily Production vs Target by Sewing Line
        </h3>
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={byLine}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="line_no" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar dataKey="target_qty" name="Daily Target" fill="#94a3b8" radius={[4, 4, 0, 0]} />
              <Bar dataKey="sewing_output" name="Actual Output" fill="#2563eb" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    );
  }

  // 3. Overtime: OT Spend vs Extra CM Value by Line/Section
  if (slug === "overtime") {
    const byLine = (series.by_line as Record<string, unknown>[]) || [];
    if (!byLine.length) return null;
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-5">
        <h3 className="text-xs font-bold text-slate-800 mb-3">
          Overtime Cost vs Extra CM Value by Line / Section (ROI Check)
        </h3>
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={byLine}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="line_no" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar dataKey="ot_cost_bdt" name="OT Cost (BDT)" fill="#ef4444" radius={[4, 4, 0, 0]} />
              <Bar dataKey="extra_cm_value_bdt" name="Extra CM Value (BDT)" fill="#10b981" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    );
  }

  // 4. Inventory: Aging Buckets (0-30, 31-60, 61-90, >90 days)
  if (slug === "inventory") {
    const buckets = (series.aging_buckets as Record<string, unknown>[]) || [];
    if (!buckets.length) return null;
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-5">
        <h3 className="text-xs font-bold text-slate-800 mb-3">
          Inventory Stock Aging Buckets (Days Since Last Movement)
        </h3>
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={buckets}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="bucket" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar dataKey="valuation_usd" name="Valuation (USD)" fill="#6366f1" radius={[4, 4, 0, 0]} />
              <Bar dataKey="qty" name="Closing Qty" fill="#0ea5e9" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    );
  }

  // 5. Monthly Summary: Output & Weighted Efficiency
  if (slug === "monthly_summary") {
    const rollup = (series.monthly_rollup as Record<string, unknown>[]) || [];
    if (!rollup.length) return null;
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-5">
        <h3 className="text-xs font-bold text-slate-800 mb-3">
          Monthly Output vs Weighted Efficiency %
        </h3>
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={rollup}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="year_month" tick={{ fontSize: 11 }} />
              <YAxis yAxisId="left" tick={{ fontSize: 11 }} />
              <YAxis yAxisId="right" orientation="right" domain={[0, 100]} tick={{ fontSize: 11 }} />
              <Tooltip />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar yAxisId="left" dataKey="output_qty" name="Monthly Output" fill="#2563eb" radius={[4, 4, 0, 0]} />
              <Line yAxisId="right" type="monotone" dataKey="weighted_efficiency_pct" name="Weighted Eff %" stroke="#10b981" strokeWidth={2.5} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </div>
    );
  }

  // 6. Attendance: Absenteeism by Sewing Line
  if (slug === "attendance") {
    const lines = (series.sewing_lines as Record<string, unknown>[]) || [];
    if (!lines.length) return null;
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-5">
        <h3 className="text-xs font-bold text-slate-800 mb-3">
          Operator Absenteeism % by Sewing Line
        </h3>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={lines}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="line_no" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Bar dataKey="absenteeism_pct" name="Absenteeism %" fill="#f97316" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    );
  }

  // 7. Generic fallback charts for samples, shipments, order_value, after_shipment
  const fallbackArray =
    (series.by_month as Record<string, unknown>[]) ||
    (series.by_shipment_month as Record<string, unknown>[]) ||
    (series.by_buyer as Record<string, unknown>[]) ||
    (series.status_breakdown as Record<string, unknown>[]) ||
    (series.by_po as Record<string, unknown>[]) ||
    [];

  if (!fallbackArray.length) return null;

  const sampleObj = fallbackArray[0];
  const xKey =
    ["year_month", "buyer", "status", "po_number", "line_no"].find((k) => k in sampleObj) ||
    Object.keys(sampleObj)[0];
  const numKeys = Object.keys(sampleObj)
    .filter((k) => k !== xKey && typeof sampleObj[k] === "number")
    .slice(0, 2);

  if (!numKeys.length) return null;

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5">
      <h3 className="text-xs font-bold text-slate-800 mb-3">
        Module Breakdown Chart
      </h3>
      <div className="h-64">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={fallbackArray}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis dataKey={xKey} tick={{ fontSize: 11 }} />
            <YAxis tick={{ fontSize: 11 }} />
            <Tooltip />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Bar dataKey={numKeys[0]} fill="#2563eb" radius={[4, 4, 0, 0]} />
            {numKeys[1] && <Bar dataKey={numKeys[1]} fill="#10b981" radius={[4, 4, 0, 0]} />}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
