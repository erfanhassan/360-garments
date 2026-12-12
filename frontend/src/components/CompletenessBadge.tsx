"use client";

import { DataCompleteness } from "@/lib/api";

export function CompletenessBadge({
  status,
  size = "sm",
}: {
  status: DataCompleteness | string;
  size?: "sm" | "md";
}) {
  const styles: Record<string, string> = {
    FULL: "bg-emerald-50 text-emerald-700 border-emerald-200",
    PARTIAL: "bg-amber-50 text-amber-700 border-amber-200",
    MISSING_SOURCE: "bg-rose-50 text-rose-700 border-rose-200",
  };
  const dots: Record<string, string> = {
    FULL: "bg-emerald-500",
    PARTIAL: "bg-amber-500",
    MISSING_SOURCE: "bg-rose-500",
  };

  const cls = styles[status] || styles.MISSING_SOURCE;
  const dot = dots[status] || dots.MISSING_SOURCE;
  const pad = size === "md" ? "px-3 py-1 text-xs" : "px-2 py-0.5 text-[11px]";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border font-semibold tracking-wide ${cls} ${pad}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
      {status}
    </span>
  );
}
