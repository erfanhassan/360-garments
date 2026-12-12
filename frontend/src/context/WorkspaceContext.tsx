"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { FactoryProfile, TenantSession, UserProfile } from "@/lib/api";

export type DatePreset = "today" | "mtd" | "last_6m" | "custom";

interface WorkspaceContextValue {
  sessions: TenantSession[];
  activeSession: TenantSession | null;
  addSession: (token: string, user: UserProfile, factory: FactoryProfile) => void;
  switchFactory: (factoryId: string) => void;
  logoutActive: () => void;
  datePreset: DatePreset;
  dateFrom: string;
  dateTo: string;
  setDatePreset: (preset: DatePreset) => void;
  setCustomRange: (from: string, to: string) => void;
  askAIOpen: boolean;
  setAskAIOpen: (open: boolean) => void;
  openAuthModal: boolean;
  setOpenAuthModal: (open: boolean) => void;
}

const STORAGE_KEY = "garments360_sessions_v1";
const ACTIVE_KEY = "garments360_active_factory_v1";

function toIso(d: Date): string {
  return d.toISOString().slice(0, 10);
}

function computePresetRange(preset: DatePreset): { from: string; to: string } {
  const now = new Date();
  const to = toIso(now);
  if (preset === "today") {
    return { from: to, to };
  }
  if (preset === "mtd") {
    const start = new Date(now.getFullYear(), now.getMonth(), 1);
    return { from: toIso(start), to };
  }
  // last_6m (default wide executive window)
  const start = new Date(now.getFullYear(), now.getMonth() - 6, 1);
  return { from: toIso(start), to };
}

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const [sessions, setSessions] = useState<TenantSession[]>([]);
  const [activeFactoryId, setActiveFactoryId] = useState<string | null>(null);
  const [hydrated, setHydrated] = useState(false);

  const [datePreset, setDatePresetState] = useState<DatePreset>("last_6m");
  const initialRange = computePresetRange("last_6m");
  const [dateFrom, setDateFrom] = useState<string>(initialRange.from);
  const [dateTo, setDateTo] = useState<string>(initialRange.to);

  const [askAIOpen, setAskAIOpen] = useState(false);
  const [openAuthModal, setOpenAuthModal] = useState(false);

  useEffect(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      const savedActive = localStorage.getItem(ACTIVE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as TenantSession[];
        setSessions(parsed);
        if (savedActive && parsed.some((s) => s.factory.id === savedActive)) {
          setActiveFactoryId(savedActive);
        } else if (parsed[0]) {
          setActiveFactoryId(parsed[0].factory.id);
        }
      }
    } catch {
      // ignore storage errors
    } finally {
      setHydrated(true);
    }
  }, []);

  const persist = useCallback((nextSessions: TenantSession[], nextActiveId: string | null) => {
    setSessions(nextSessions);
    setActiveFactoryId(nextActiveId);
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(nextSessions));
      if (nextActiveId) {
        localStorage.setItem(ACTIVE_KEY, nextActiveId);
      } else {
        localStorage.removeItem(ACTIVE_KEY);
      }
    } catch {
      // ignore
    }
  }, []);

  const addSession = useCallback(
    (token: string, user: UserProfile, factory: FactoryProfile) => {
      const filtered = sessions.filter((s) => s.factory.id !== factory.id);
      const updated = [{ token, user, factory }, ...filtered];
      persist(updated, factory.id);
      setOpenAuthModal(false);
    },
    [sessions, persist]
  );

  const switchFactory = useCallback(
    (factoryId: string) => {
      if (sessions.some((s) => s.factory.id === factoryId)) {
        persist(sessions, factoryId);
      }
    },
    [sessions, persist]
  );

  const logoutActive = useCallback(() => {
    const remaining = sessions.filter((s) => s.factory.id !== activeFactoryId);
    persist(remaining, remaining[0]?.factory.id || null);
  }, [sessions, activeFactoryId, persist]);

  const setDatePreset = useCallback((preset: DatePreset) => {
    setDatePresetState(preset);
    if (preset !== "custom") {
      const r = computePresetRange(preset);
      setDateFrom(r.from);
      setDateTo(r.to);
    }
  }, []);

  const setCustomRange = useCallback((from: string, to: string) => {
    setDatePresetState("custom");
    setDateFrom(from);
    setDateTo(to);
  }, []);

  const activeSession =
    sessions.find((s) => s.factory.id === activeFactoryId) || sessions[0] || null;

  if (!hydrated) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center">
        <div className="h-8 w-8 animate-spin rounded-full border-4 border-blue-600 border-t-transparent" />
      </div>
    );
  }

  return (
    <WorkspaceContext.Provider
      value={{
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
        askAIOpen,
        setAskAIOpen,
        openAuthModal,
        setOpenAuthModal,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace() {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) {
    throw new Error("useWorkspace must be used within WorkspaceProvider");
  }
  return ctx;
}
