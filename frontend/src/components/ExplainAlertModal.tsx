"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, Sparkles, X } from "lucide-react";
import { apiRequest, ExplainAlertResponse, ModuleAlert } from "@/lib/api";
import { useWorkspace } from "@/context/WorkspaceContext";

export function ExplainAlertModal({
  alert,
  onClose,
}: {
  alert: ModuleAlert | null;
  onClose: () => void;
}) {
  const { activeSession, dateFrom, dateTo } = useWorkspace();
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<ExplainAlertResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!alert || !activeSession) return;
    setLoading(true);
    setResult(null);
    setError(null);
    apiRequest<ExplainAlertResponse>("/ai/explain-alert", {
      method: "POST",
      token: activeSession.token,
      body: {
        factory_id: activeSession.factory.id,
        alert_code: alert.code,
        module_slug: alert.module || "production",
        entity: alert.entity || undefined,
        alert_message: alert.message,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      },
    })
      .then((res) => setResult(res))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to explain alert"))
      .finally(() => setLoading(false));
  }, [alert, activeSession, dateFrom, dateTo]);

  if (!alert) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]">
      <div className="w-full max-w-2xl rounded-2xl border border-slate-200 bg-white shadow-2xl overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 bg-slate-900 px-5 py-4 text-white">
          <div className="flex items-center gap-2.5">
            <Sparkles className="h-4 w-4 text-blue-400" />
            <div>
              <h3 className="text-sm font-bold">
                AI Root-Cause Correlation: {alert.code}
              </h3>
              <p className="text-[11px] text-slate-300">
                Module: {alert.module} {alert.entity ? `• Entity: ${alert.entity}` : ""}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-[75vh] overflow-y-auto p-5 space-y-4 text-xs">
          <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-rose-800">
            <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{alert.message}</span>
          </div>

          {loading && (
            <div className="space-y-2.5">
              <div className="h-4 w-2/3 animate-pulse rounded bg-slate-200" />
              <div className="h-20 animate-pulse rounded-xl bg-slate-100" />
              <div className="h-16 animate-pulse rounded-xl bg-slate-100" />
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-rose-700">
              {error}
            </div>
          )}

          {result && (
            <>
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 whitespace-pre-wrap leading-relaxed text-slate-800">
                {result.root_cause_narrative}
              </div>

              {result.correlated_signals.length > 0 && (
                <div>
                  <h4 className="font-bold text-slate-700 mb-2">
                    Cross-Module Correlated Signals ({result.correlated_signals.length})
                  </h4>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {result.correlated_signals.map((sig, i) => (
                      <div
                        key={i}
                        className="rounded-lg border border-blue-100 bg-blue-50/50 p-2.5"
                      >
                        <span className="font-mono text-[10px] font-bold uppercase text-blue-700">
                          {sig.module}
                        </span>
                        <p className="mt-0.5 text-slate-700">{sig.signal}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {result.missing_data_caveats.length > 0 && (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-800">
                  <b>Data Completeness Caveats:</b> {result.missing_data_caveats.join(" ")}
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
