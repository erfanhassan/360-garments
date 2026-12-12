"use client";

import { useState } from "react";
import { Building2, Factory, ShieldCheck } from "lucide-react";
import { apiRequest, FactoryProfile, UserProfile } from "@/lib/api";

interface AuthGateProps {
  onAuthenticated: (token: string, user: UserProfile, factory: FactoryProfile) => void;
}

export function AuthGate({ onAuthenticated }: AuthGateProps) {
  const [mode, setMode] = useState<"onboard" | "login">("onboard");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [factoryName, setFactoryName] = useState("Apex Knitwear & Garments Ltd.");
  const [factoryCode, setFactoryCode] = useState("APEX-BD-01");
  const [ownerName, setOwnerName] = useState("Erfan Hassan");
  const [email, setEmail] = useState("owner@apexgarments.com");
  const [password, setPassword] = useState("SecurePass123!");

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      if (mode === "onboard") {
        const res = await apiRequest<{
          access_token: string;
          user: UserProfile;
          factory: FactoryProfile;
        }>("/auth/onboard", {
          method: "POST",
          body: {
            factory_name: factoryName,
            factory_code: factoryCode,
            owner_name: ownerName,
            owner_email: email,
            owner_password: password,
          },
        });
        onAuthenticated(res.access_token, res.user, res.factory);
      } else {
        const res = await apiRequest<{
          access_token: string;
          user: UserProfile;
          factory: FactoryProfile;
        }>("/auth/login", {
          method: "POST",
          body: {
            email,
            password,
            factory_code: factoryCode || undefined,
          },
        });
        onAuthenticated(res.access_token, res.user, res.factory);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-slate-900 via-slate-800 to-blue-950 p-6">
      <div className="w-full max-w-lg rounded-2xl bg-white shadow-2xl border border-slate-200 overflow-hidden">
        <div className="bg-slate-900 px-8 py-6 text-white">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-600">
              <Factory className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold tracking-tight">
                360° Garments Executive Hub
              </h1>
              <p className="text-xs text-slate-300">
                Multi-Tenant SaaS • Universal 5-Channel Data Ingestion
              </p>
            </div>
          </div>
        </div>

        <div className="p-8">
          <div className="grid grid-cols-2 gap-2 rounded-lg bg-slate-100 p-1 mb-6">
            <button
              type="button"
              onClick={() => setMode("onboard")}
              className={`rounded-md py-2 text-sm font-semibold transition ${
                mode === "onboard"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Onboard New Factory
            </button>
            <button
              type="button"
              onClick={() => setMode("login")}
              className={`rounded-md py-2 text-sm font-semibold transition ${
                mode === "login"
                  ? "bg-white text-slate-900 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Sign In
            </button>
          </div>

          {error && (
            <div className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === "onboard" && (
              <>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">
                    Factory Name
                  </label>
                  <input
                    type="text"
                    required
                    value={factoryName}
                    onChange={(e) => setFactoryName(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">
                    Owner Full Name
                  </label>
                  <input
                    type="text"
                    required
                    value={ownerName}
                    onChange={(e) => setOwnerName(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                  />
                </div>
              </>
            )}

            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">
                Factory Code (Tenant ID)
              </label>
              <input
                type="text"
                required={mode === "onboard"}
                value={factoryCode}
                onChange={(e) => setFactoryCode(e.target.value)}
                placeholder="e.g. APEX-BD-01"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm uppercase focus:border-blue-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">
                Work Email
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">
                Password
              </label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-lg bg-blue-600 py-2.5 text-sm font-semibold text-white shadow hover:bg-blue-700 disabled:opacity-50"
            >
              {loading
                ? "Please wait..."
                : mode === "onboard"
                  ? "Create Isolated Factory Workspace"
                  : "Sign In to Factory Dashboard"}
            </button>
          </form>

          <div className="mt-6 flex items-center justify-between border-t border-slate-100 pt-4 text-xs text-slate-500">
            <span className="inline-flex items-center gap-1">
              <Building2 className="h-3.5 w-3.5 text-blue-600" />
              Strict factory_id Isolation
            </span>
            <span className="inline-flex items-center gap-1">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
              RBAC: OWNER / MANAGER / IE_ADMIN / VIEWER
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
