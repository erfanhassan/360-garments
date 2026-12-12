"use client";

import { useState } from "react";
import { Bot, Send, ShieldCheck, Sparkles, X } from "lucide-react";
import { AIChatResponse, apiRequest } from "@/lib/api";
import { useWorkspace } from "@/context/WorkspaceContext";

interface ChatTurn {
  role: "user" | "assistant";
  content: string;
  tools?: { tool: string; args: Record<string, unknown> }[];
  missingNotices?: string[];
  provider?: string;
}

const SUGGESTIONS = [
  "What is bleeding time or money today?",
  "Show all active alerts across modules",
  "What is our monthly shipment FOB and OTD?",
  "Summarize production efficiency and NPT",
];

export function AskAIDrawer() {
  const { activeSession, askAIOpen, setAskAIOpen, dateFrom, dateTo } = useWorkspace();
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [messages, setMessages] = useState<ChatTurn[]>([]);

  if (!askAIOpen || !activeSession) return null;

  async function sendQuestion(q: string) {
    const trimmed = q.trim();
    if (!trimmed || !activeSession) return;
    setMessages((prev) => [...prev, { role: "user", content: trimmed }]);
    setInput("");
    setLoading(true);
    try {
      const res = await apiRequest<AIChatResponse>("/ai/chat", {
        method: "POST",
        token: activeSession.token,
        body: {
          factory_id: activeSession.factory.id,
          question: trimmed,
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
        },
      });
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.answer_markdown,
          tools: res.tool_calls_executed,
          missingNotices: res.missing_data_notices,
          provider: `${res.provider} / ${res.model}`,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: `Error: ${err instanceof Error ? err.message : "Failed to query AI"}`,
        },
      ]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-[1px]">
      <div className="flex h-full w-full max-w-md flex-col bg-white shadow-2xl border-l border-slate-200">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-200 bg-slate-900 px-5 py-4 text-white">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold">Ask Your Dashboard (AI)</h2>
              <p className="text-[11px] text-slate-300 flex items-center gap-1">
                <ShieldCheck className="h-3 w-3 text-emerald-400" />
                PII-Free Read-Only Summary Tools Only
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setAskAIOpen(false)}
            className="rounded-lg p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {messages.length === 0 && (
            <div className="space-y-3">
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600">
                Ask about any of the 11 modules for{" "}
                <b className="text-slate-900">{activeSession.factory.name}</b>. The AI
                only calls read-only summary tools and never invents numbers.
              </div>
              <div className="space-y-1.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Quick Prompts
                </p>
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => sendQuestion(s)}
                    className="block w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-xs text-slate-700 hover:border-blue-400 hover:bg-blue-50/50 transition"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m, idx) => (
            <div
              key={idx}
              className={`flex flex-col ${
                m.role === "user" ? "items-end" : "items-start"
              }`}
            >
              <div
                className={`max-w-[90%] rounded-xl px-3.5 py-2.5 text-xs whitespace-pre-wrap leading-relaxed ${
                  m.role === "user"
                    ? "bg-blue-600 text-white"
                    : "border border-slate-200 bg-slate-50 text-slate-800"
                }`}
              >
                {m.role === "assistant" && (
                  <div className="mb-1.5 flex items-center gap-1.5 text-[10px] font-semibold text-slate-500">
                    <Bot className="h-3.5 w-3.5 text-blue-600" />
                    <span>{m.provider || "Executive AI"}</span>
                  </div>
                )}
                {m.content}
              </div>

              {m.tools && m.tools.length > 0 && (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {m.tools.map((t, i) => (
                    <span
                      key={i}
                      className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[10px] text-slate-600"
                    >
                      {t.tool}
                      {t.args?.module_slug ? `(${String(t.args.module_slug)})` : "()"}
                    </span>
                  ))}
                </div>
              )}

              {m.missingNotices && m.missingNotices.length > 0 && (
                <div className="mt-1.5 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-800">
                  {m.missingNotices.join(" ")}
                </div>
              )}
            </div>
          ))}

          {loading && (
            <div className="flex items-center gap-2 text-xs text-slate-500">
              <div className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-blue-600 border-t-transparent" />
              Querying sanitized Layer 1 summaries...
            </div>
          )}
        </div>

        {/* Input */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendQuestion(input);
          }}
          className="border-t border-slate-200 p-3 flex gap-2 bg-white"
        >
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about NPT, efficiency, OT, shipments..."
            className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="inline-flex items-center justify-center rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
          </button>
        </form>
      </div>
    </div>
  );
}
