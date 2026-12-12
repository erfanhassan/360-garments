"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import useSWR, { mutate } from "swr";
import {
  Calendar,
  Database,
  Factory,
  LayoutDashboard,
  LogOut,
  Plus,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { AuthGate } from "@/components/AuthGate";
import { AskAIDrawer } from "@/components/AskAIDrawer";
import { apiRequest, buildQueryString, DashboardOverviewResponse } from "@/lib/api";
import { DatePreset, useWorkspace } from "@/context/WorkspaceContext";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const {
    sessions,
    activeSession,
    addSession,
    switchFactory,
    logoutActive,
    datePreset,
    dateFrom,
    dateTo,
    setDatePreset,
    setCustomRange,
    setAskAIOpen,
    openAuthModal,
    setOpenAuthModal,
  } = useWorkspace();

  const [syncingAll, setSyncingAll] = useState(false);
  const [syncBanner, setSyncBanner] = useState<string | null>(null);

  const overviewUrl = activeSession
    ? `/dashboard/overview${buildQueryString({
        factory_id: activeSession.factory.id,
        date_from: dateFrom,
        date_to: dateTo,
      })}`
    : null;

  const { data: overview } = useSWR<DashboardOverviewResponse>(
    overviewUrl && activeSession ? [overviewUrl, activeSession.token] : null,
    ([url, token]: [string, string]) => apiRequest<DashboardOverviewResponse>(url, { token })
  );

  if (!activeSession) {
    return <AuthGate onAuthenticated={addSession} />;
  }

  async function handleSyncAll() {
    if (!activeSession) return;
    setSyncingAll(true);
    setSyncBanner(null);
    try {
      const res = await apiRequest<{ synced_count: number; errors: unknown[] }>(
        "/connectors/sync-all",
        { method: "POST", token: activeSession.token }
      );
      setSyncBanner(
        `Synced ${res.synced_count} active source(s)${res.errors.length ? ` (${res.errors.length} error(s))` : ""}.`
      );
      // Revalidate all SWR caches
      await mutate(() => true);
    } catch (err) {
      setSyncBanner(err instanceof Error ? err.message : "Sync failed");
    } finally {
      setSyncingAll(false);
      setTimeout(() => setSyncBanner(null), 5000);
    }
  }

  const healthSummary = overview?.summary;
  const healthPillCls =
    overview?.status === "FULL"
      ? "bg-emerald-50 text-emerald-700 border-emerald-200"
      : overview?.status === "PARTIAL"
        ? "bg-amber-50 text-amber-800 border-amber-200"
        : "bg-rose-50 text-rose-700 border-rose-200";

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col">
      {/* Top Executive Navigation */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto max-w-[1440px] px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          {/* Left: Brand & Multi-Factory Switcher */}
          <div className="flex items-center gap-3">
            <Link href="/" className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-900 text-white shadow-sm">
                <Factory className="h-5 w-5" />
              </div>
              <div className="hidden sm:block">
                <div className="text-sm font-bold text-slate-900 leading-tight">
                  360° Garments Hub
                </div>
                <div className="text-[11px] text-slate-500">
                  {activeSession.user.full_name} • {activeSession.user.role}
                </div>
              </div>
            </Link>

            <div className="h-6 w-px bg-slate-200 hidden sm:block" />

            {/* Multi-Factory Switcher */}
            <div className="flex items-center gap-1.5">
              <select
                aria-label="Select Factory"
                value={activeSession.factory.id}
                onChange={(e) => switchFactory(e.target.value)}
                className="rounded-lg border border-slate-300 bg-slate-50 px-2.5 py-1.5 text-xs font-semibold text-slate-800 focus:border-blue-500 focus:outline-none"
              >
                {sessions.map((s) => (
                  <option key={s.factory.id} value={s.factory.id}>
                    {s.factory.name} ({s.factory.code})
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => setOpenAuthModal(true)}
                title="Onboard or sign in to another factory"
                className="rounded-lg border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-100"
              >
                <Plus className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          {/* Center: Global Date Range Picker */}
          <div className="flex flex-wrap items-center gap-1.5">
            <div className="inline-flex items-center rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-[11px] font-semibold">
              {(
                [
                  { id: "today", label: "Today" },
                  { id: "mtd", label: "MTD" },
                  { id: "last_6m", label: "Last 6M" },
                  { id: "custom", label: "Custom" },
                ] as { id: DatePreset; label: string }[]
              ).map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => setDatePreset(p.id)}
                  className={`rounded-md px-2.5 py-1 transition ${
                    datePreset === p.id
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>

            {datePreset === "custom" && (
              <div className="flex items-center gap-1 text-xs">
                <Calendar className="h-3.5 w-3.5 text-slate-400" />
                <input
                  type="date"
                  value={dateFrom}
                  onChange={(e) => setCustomRange(e.target.value, dateTo)}
                  className="rounded border border-slate-300 px-2 py-1 text-[11px]"
                />
                <span className="text-slate-400">–</span>
                <input
                  type="date"
                  value={dateTo}
                  onChange={(e) => setCustomRange(dateFrom, e.target.value)}
                  className="rounded border border-slate-300 px-2 py-1 text-[11px]"
                />
              </div>
            )}
          </div>

          {/* Right: Data Health Pill, Sync All, Ask AI, Sign Out */}
          <div className="flex items-center gap-2">
            {healthSummary ? (
              <Link
                href="/settings/connections"
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold ${healthPillCls}`}
                title="View Data Connections & Completeness"
              >
                <span className="h-1.5 w-1.5 rounded-full bg-current" />
                {healthSummary.full_modules}/11 Full • {healthSummary.partial_modules}/11 Partial
              </Link>
            ) : (
              <div className="h-6 w-32 animate-pulse rounded-full bg-slate-200" />
            )}

            <button
              type="button"
              onClick={handleSyncAll}
              disabled={syncingAll}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncingAll ? "animate-spin" : ""}`} />
              <span className="hidden md:inline">Sync All Sources</span>
            </button>

            <button
              type="button"
              onClick={() => setAskAIOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-blue-700"
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span>Ask AI</span>
            </button>

            <button
              type="button"
              onClick={logoutActive}
              title="Sign out of active factory"
              className="rounded-lg border border-slate-200 p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
            >
              <LogOut className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {/* Secondary Route Nav */}
        <div className="border-t border-slate-100 bg-slate-50/70">
          <div className="mx-auto max-w-[1440px] px-4 sm:px-6 flex items-center gap-1 py-1.5 text-xs">
            <Link
              href="/"
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-semibold transition ${
                pathname === "/"
                  ? "bg-slate-900 text-white"
                  : "text-slate-600 hover:bg-slate-200/70 hover:text-slate-900"
              }`}
            >
              <LayoutDashboard className="h-3.5 w-3.5" />
              11-Module Command Center
            </Link>
            <Link
              href="/settings/connections"
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-semibold transition ${
                pathname?.startsWith("/settings/connections")
                  ? "bg-slate-900 text-white"
                  : "text-slate-600 hover:bg-slate-200/70 hover:text-slate-900"
              }`}
            >
              <Database className="h-3.5 w-3.5" />
              Data Connections & Onboarding Hub
            </Link>
            {syncBanner && (
              <span className="ml-auto rounded-md bg-blue-50 border border-blue-200 px-2.5 py-1 text-[11px] font-medium text-blue-800">
                {syncBanner}
              </span>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 sm:px-6 py-6">
        {children}
      </main>

      {/* Persistent Ask AI Side Drawer */}
      <AskAIDrawer />

      {/* Multi-Factory Add / Switch Modal */}
      {openAuthModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="relative w-full max-w-lg">
            <button
              type="button"
              onClick={() => setOpenAuthModal(false)}
              className="absolute right-4 top-4 z-10 rounded-lg bg-slate-800 px-2.5 py-1 text-xs font-semibold text-white hover:bg-slate-700"
            >
              Close
            </button>
            <AuthGate onAuthenticated={addSession} />
          </div>
        </div>
      )}
    </div>
  );
}
