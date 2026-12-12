export interface ModuleCardMeta {
  slug: string;
  title: string;
  subtitle: string;
  primaryKpiKey: string;
  primaryLabel: string;
  primarySuffix?: string;
  primaryPrefix?: string;
  secondaryKpiKey: string;
  secondaryLabel: string;
  secondarySuffix?: string;
  secondaryPrefix?: string;
  fallbackPrimaryKey?: string;
  fallbackPrimaryLabel?: string;
}

export const MODULE_CATALOG: ModuleCardMeta[] = [
  {
    slug: "npt",
    title: "NPT Needed",
    subtitle: "Non-Productive Time & BDT Loss",
    primaryKpiKey: "bdt_loss",
    primaryLabel: "BDT Loss",
    primarySuffix: " BDT",
    secondaryKpiKey: "logged_npt_minutes",
    secondaryLabel: "Logged NPT",
    secondarySuffix: " mins",
  },
  {
    slug: "samples",
    title: "Daily Sample Submission",
    subtitle: "Fit, PP, Size Set & Approval",
    primaryKpiKey: "on_time_submission_pct",
    primaryLabel: "On-Time Rate",
    primarySuffix: "%",
    secondaryKpiKey: "overdue_backlog",
    secondaryLabel: "Overdue Backlog",
    fallbackPrimaryKey: "gate_pass_sample_dispatches",
    fallbackPrimaryLabel: "Gate Pass Dispatches",
  },
  {
    slug: "attendance",
    title: "Daily Attendance",
    subtitle: "Workforce Strength & Absenteeism",
    primaryKpiKey: "absenteeism_pct",
    primaryLabel: "Absenteeism",
    primarySuffix: "%",
    secondaryKpiKey: "total_present",
    secondaryLabel: "Present Headcount",
  },
  {
    slug: "production",
    title: "Daily Production",
    subtitle: "Cut-to-Carton WIP & Line Efficiency",
    primaryKpiKey: "line_efficiency_pct",
    primaryLabel: "Line Efficiency",
    primarySuffix: "%",
    secondaryKpiKey: "ttl_sewing_output",
    secondaryLabel: "Sewing Output",
    secondarySuffix: " pcs",
    fallbackPrimaryKey: "output_per_present_operator",
    fallbackPrimaryLabel: "Pcs / Operator",
  },
  {
    slug: "monthly_summary",
    title: "Monthly Summary",
    subtitle: "Weighted Efficiency & MoM Rollup",
    primaryKpiKey: "weighted_monthly_efficiency_pct",
    primaryLabel: "Weighted Eff.",
    primarySuffix: "%",
    secondaryKpiKey: "total_output_qty",
    secondaryLabel: "Total Output",
    secondarySuffix: " pcs",
  },
  {
    slug: "after_shipment",
    title: "After Shipment",
    subtitle: "Cut-to-Ship & Leakage Reconciliation",
    primaryKpiKey: "cut_to_ship_pct",
    primaryLabel: "Cut-to-Ship",
    primarySuffix: "%",
    secondaryKpiKey: "unaccounted_garments",
    secondaryLabel: "Unaccounted Pcs",
  },
  {
    slug: "monthly_shipment",
    title: "Monthly Shipment",
    subtitle: "FOB, CM, OTD & Air Freight Ratio",
    primaryKpiKey: "total_monthly_fob",
    primaryLabel: "Monthly FOB",
    primaryPrefix: "$",
    secondaryKpiKey: "otd_pct",
    secondaryLabel: "OTD Rate",
    secondarySuffix: "%",
    fallbackPrimaryKey: "total_shipped_qty",
    fallbackPrimaryLabel: "Shipped Pieces",
  },
  {
    slug: "order_value",
    title: "Order Value",
    subtitle: "Confirmed Order Book & Capacity",
    primaryKpiKey: "confirmed_order_book_value",
    primaryLabel: "Confirmed Book",
    primaryPrefix: "$",
    secondaryKpiKey: "capacity_booking_pct",
    secondaryLabel: "Capacity Booked",
    secondarySuffix: "%",
    fallbackPrimaryKey: "confirmed_order_qty",
    fallbackPrimaryLabel: "Confirmed Pieces",
  },
  {
    slug: "inventory",
    title: "Inventory",
    subtitle: "Store Valuation, BOM & Aging",
    primaryKpiKey: "stock_valuation_usd",
    primaryLabel: "Stock Valuation",
    primaryPrefix: "$",
    secondaryKpiKey: "dead_stock_items_count",
    secondaryLabel: "Dead Stock (>90d)",
    fallbackPrimaryKey: "total_closing_stock",
    fallbackPrimaryLabel: "Closing Stock",
  },
  {
    slug: "gate_pass",
    title: "Gate Pass",
    subtitle: "Returnables & Shipment Cross-Check",
    primaryKpiKey: "pending_return_balance",
    primaryLabel: "Pending Return",
    secondaryKpiKey: "overdue_returnables_count",
    secondaryLabel: "Overdue Passes",
  },
  {
    slug: "overtime",
    title: "Overtime Amount",
    subtitle: "OT2 + EOT Spend & Line ROI",
    primaryKpiKey: "total_ot_amount_bdt",
    primaryLabel: "Total OT Spend",
    primarySuffix: " BDT",
    secondaryKpiKey: "net_ot_roi_bdt",
    secondaryLabel: "Net OT ROI",
    secondarySuffix: " BDT",
  },
];

export function formatKpiValue(
  val: unknown,
  prefix = "",
  suffix = ""
): string {
  if (val === null || val === undefined) return "—";
  if (typeof val === "number") {
    return `${prefix}${val.toLocaleString(undefined, { maximumFractionDigits: 2 })}${suffix}`;
  }
  return `${prefix}${String(val)}${suffix}`;
}
