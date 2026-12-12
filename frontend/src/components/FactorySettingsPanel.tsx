"use client";

import { useEffect, useState } from "react";
import { Save, Sliders } from "lucide-react";
import { apiRequest, FactorySettingsData } from "@/lib/api";

export function FactorySettingsPanel({
  token,
  onUpdated,
}: {
  token: string;
  onUpdated?: () => void;
}) {
  const [settings, setSettings] = useState<FactorySettingsData | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    apiRequest<{ settings: FactorySettingsData }>("/factory/settings", { token })
      .then((res) => setSettings(res.settings))
      .catch(() => {});
  }, [token]);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    setMessage(null);
    try {
      const res = await apiRequest<{ settings: FactorySettingsData }>(
        "/factory/settings",
        {
          method: "PUT",
          token,
          body: {
            cost_per_minute_bdt: Number(settings.cost_per_minute_bdt),
            standard_monthly_hours: Number(settings.standard_monthly_hours),
            ot_multiplier: Number(settings.ot_multiplier),
            absenteeism_alert_threshold_pct: Number(
              settings.absenteeism_alert_threshold_pct
            ),
            cut_to_ship_alert_pct: Number(settings.cut_to_ship_alert_pct),
            efficiency_alert_pct: Number(settings.efficiency_alert_pct),
            currency: settings.currency,
            ai_provider: settings.ai_provider,
            ai_model: settings.ai_model || null,
          },
        }
      );
      setSettings(res.settings);
      setMessage("Factory business rules saved successfully.");
      onUpdated?.();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSaving(false);
    }
  }

  if (!settings) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-500">
        Loading factory settings...
      </div>
    );
  }

  return (
    <form
      onSubmit={handleSave}
      className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm"
    >
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-2.5">
          <Sliders className="h-5 w-5 text-blue-600" />
          <div>
            <h2 className="text-base font-bold text-slate-900">
              Factory Business Rules & Alert Thresholds
            </h2>
            <p className="text-xs text-slate-500">
              Per-tenant configurable KPI parameters scoped strictly to your factory_id.
            </p>
          </div>
        </div>
        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5" />
          {saving ? "Saving..." : "Save Rules"}
        </button>
      </div>

      {message && (
        <div className="mb-4 rounded-lg bg-blue-50 border border-blue-200 px-4 py-2.5 text-xs text-blue-800">
          {message}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        <label className="block">
          <span className="text-xs font-semibold text-slate-700">
            Cost Per Minute (BDT)
          </span>
          <input
            type="number"
            step="0.1"
            value={settings.cost_per_minute_bdt}
            onChange={(e) =>
              setSettings({ ...settings, cost_per_minute_bdt: Number(e.target.value) })
            }
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </label>

        <label className="block">
          <span className="text-xs font-semibold text-slate-700">
            Standard Monthly Hours
          </span>
          <input
            type="number"
            step="1"
            value={settings.standard_monthly_hours}
            onChange={(e) =>
              setSettings({ ...settings, standard_monthly_hours: Number(e.target.value) })
            }
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </label>

        <label className="block">
          <span className="text-xs font-semibold text-slate-700">
            OT Multiplier (x)
          </span>
          <input
            type="number"
            step="0.1"
            value={settings.ot_multiplier}
            onChange={(e) =>
              setSettings({ ...settings, ot_multiplier: Number(e.target.value) })
            }
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </label>

        <label className="block">
          <span className="text-xs font-semibold text-slate-700">
            Absenteeism Alert Threshold (%)
          </span>
          <input
            type="number"
            step="0.5"
            value={settings.absenteeism_alert_threshold_pct}
            onChange={(e) =>
              setSettings({
                ...settings,
                absenteeism_alert_threshold_pct: Number(e.target.value),
              })
            }
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </label>

        <label className="block">
          <span className="text-xs font-semibold text-slate-700">
            Cut-to-Ship Alert Threshold (%)
          </span>
          <input
            type="number"
            step="0.5"
            value={settings.cut_to_ship_alert_pct}
            onChange={(e) =>
              setSettings({
                ...settings,
                cut_to_ship_alert_pct: Number(e.target.value),
              })
            }
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </label>

        <label className="block">
          <span className="text-xs font-semibold text-slate-700">
            Efficiency Alert Threshold (%)
          </span>
          <input
            type="number"
            step="0.5"
            value={settings.efficiency_alert_pct}
            onChange={(e) =>
              setSettings({
                ...settings,
                efficiency_alert_pct: Number(e.target.value),
              })
            }
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </label>

        <label className="block">
          <span className="text-xs font-semibold text-slate-700">
            Display Currency
          </span>
          <input
            type="text"
            value={settings.currency}
            onChange={(e) => setSettings({ ...settings, currency: e.target.value })}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </label>

        <label className="block">
          <span className="text-xs font-semibold text-slate-700">
            AI Reasoning Provider
          </span>
          <select
            value={settings.ai_provider || "auto"}
            onChange={(e) => setSettings({ ...settings, ai_provider: e.target.value })}
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="auto">Auto (Env Key Priority)</option>
            <option value="gemini">Google Gemini</option>
            <option value="anthropic">Anthropic Claude</option>
            <option value="openai">OpenAI</option>
            <option value="deterministic">Deterministic Grounded Only</option>
          </select>
        </label>

        <label className="block">
          <span className="text-xs font-semibold text-slate-700">
            AI Model Override (Optional)
          </span>
          <input
            type="text"
            value={settings.ai_model || ""}
            onChange={(e) => setSettings({ ...settings, ai_model: e.target.value })}
            placeholder="e.g. gemini-2.0-flash"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
        </label>
      </div>
    </form>
  );
}
