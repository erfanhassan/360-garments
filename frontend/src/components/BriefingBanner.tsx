"use client";

import { useState } from "react";
import useSWR from "swr";
import {
  Check,
  ChevronDown,
  ChevronUp,
  Mail,
  RefreshCw,
  Sparkles,
  Sun,
  Moon,
} from "lucide-react";
import { AIBriefingResponse, apiRequest, buildQueryString } from "@/lib/api";
import { useWorkspace } from "@/context/WorkspaceContext";

export function BriefingBanner() {
  const { activeSession, dateFrom, dateTo } = useWorkspace();
  const [period, setPeriod] = useState<"morning" | "evening">("morning");
  const [expanded, setExpanded] = useState(true);
  const [copied, setCopied] = useState(false);

  const url = activeSession
    ? `/ai/briefing${buildQueryString({
        period,
        factory_id: activeSession.factory.id,
        date_from: dateFrom,
        date_to: dateTo,
        save: "false",
      })}`
    : null;

  const { data, isLoading, isValidating, mutate } = useSWR<AIBriefingResponse>(
    url && activeSession ? [url, activeSession.token] : null,
    ([u, token]: [string, string]) => apiRequest<AIBriefingResponse>(u, { token }),
    { revalidateOnFocus: false }
  );

  async function handleCopyEmail() {
    if (!data?.email_format?.copy_ready_text) return;
    try {
      await navigator.clipboard.writeText(data.email_format.copy_ready_text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    } catch {
      // clipboard fallback ignored
    }
  }

  return (
    <div className="rounded-2xl border border-slate-200 bg-gradient-to-r from-slate-900 via-slate-900 to-blue-950 text-white shadow-sm overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600/90">
            <Sparkles className="h-4 w-4 text-white" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-bold">
                AI {period === "morning" ? "Morning" : "Evening"} Executive Briefing
              </h2>
              {data && (
                <span className="rounded-full bg-white/10 px-2 py-0.5 text-[10px] font-semibold text-blue-200">
                  {data.data_completeness}
                </span>
              )}
            </div>
            <p className="text-[11px] text-slate-300">
              Grounded strictly in sanitized Layer 1 KPIs • Zero raw DB/PII exposure
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg bg-white/10 p-0.5 text-[11px] font-semibold">
            <button
              type="button"
              onClick={() => setPeriod("morning")}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 transition ${
                period === "morning" ? "bg-white text-slate-900" : "text-slate-300 hover:text-white"
              }`}
            >
              <Sun className="h-3 w-3" /> Morning
            </button>
            <button
              type="button"
              onClick={() => setPeriod("evening")}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 transition ${
                period === "evening" ? "bg-white text-slate-900" : "text-slate-300 hover:text-white"
              }`}
            >
              <Moon className="h-3 w-3" /> Evening
            </button>
          </div>

          <button
            type="button"
            onClick={() => mutate()}
            disabled={isValidating}
            className="inline-flex items-center gap-1.5 rounded-lg bg-white/10 px-3 py-1.5 text-xs font-semibold text-white hover:bg-white/20 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isValidating ? "animate-spin" : ""}`} />
            Regenerate
          </button>

          <button
            type="button"
            onClick={handleCopyEmail}
            disabled={!data}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
          >
            {copied ? <Check className="h-3.5 w-3.5" /> : <Mail className="h-3.5 w-3.5" />}
            {copied ? "Copied Email!" : "Copy for Email"}
          </button>

          <button
            type="button"
            onClick={() => setExpanded((e) => !e)}
            className="rounded-lg bg-white/10 p-1.5 text-slate-200 hover:bg-white/20"
            aria-label="Toggle briefing"
          >
            {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          </button>
        </div>
      </div>

      {expanded && (
        <div className="border-t border-white/10 bg-slate-950/40 px-5 py-4">
          {isLoading ? (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
              {[0, 1, 2, 3].map((i) => (
                <div key={i} className="h-24 animate-pulse rounded-xl bg-white/10" />
              ))}
            </div>
          ) : data ? (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 text-xs">
              <div className="rounded-xl bg-white/5 border border-white/10 p-3.5 space-y-1.5">
                <h3 className="text-[11px] font-bold uppercase tracking-wider text-blue-300">
                  (a) Factory Pulse
                </h3>
                <ul className="space-y-1 text-slate-200">
                  {(data.sections?.factory_pulse || []).slice(0, 4).map((l, i) => (
                    <li key={i} className="leading-snug">
                      {l.replace(/\*\*/g, "")}
                    </li>
                  ))}
                </ul>
              </div>

              <div className="rounded-xl bg-rose-500/10 border border-rose-400/20 p-3.5 space-y-1.5">
                <h3 className="text-[11px] font-bold uppercase tracking-wider text-rose-300">
                  (b) Bleeding Time / Money
                </h3>
                <ul className="space-y-1 text-slate-200">
                  {(data.sections?.bleeding_time_or_money || []).slice(0, 4).map((l, i) => (
                    <li key={i} className="leading-snug">
                      {l.replace(/\*\*/g, "")}
                    </li>
                  ))}
                </ul>
              </div>

              <div className="rounded-xl bg-amber-500/10 border border-amber-400/20 p-3.5 space-y-1.5">
                <h3 className="text-[11px] font-bold uppercase tracking-wider text-amber-300">
                  (c) Data Completeness Warnings
                </h3>
                <ul className="space-y-1 text-slate-200">
                  {(data.sections?.missing_data_warnings || []).slice(0, 4).map((l, i) => (
                    <li key={i} className="leading-snug">
                      {l.replace(/[\*`]/g, "")}
                    </li>
                  ))}
                </ul>
              </div>

              <div className="rounded-xl bg-emerald-500/10 border border-emerald-400/20 p-3.5 space-y-1.5">
                <h3 className="text-[11px] font-bold uppercase tracking-wider text-emerald-300">
                  (d) Top 3 Action Items
                </h3>
                <ol className="space-y-1 text-slate-200 list-decimal list-inside">
                  {(data.sections?.top_3_action_items || []).slice(0, 3).map((l, i) => (
                    <li key={i} className="leading-snug">
                      {l.replace(/[\*`]/g, "")}
                    </li>
                  ))}
                </ol>
              </div>
            </div>
          ) : (
            <p className="text-xs text-slate-300">Unable to load executive briefing.</p>
          )}
        </div>
      )}
    </div>
  );
}
