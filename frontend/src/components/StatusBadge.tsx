import React from "react";

const STYLES: Record<string, string> = {
  OPEN: "bg-sky-50 text-sky-700 border-sky-200",
  IN_PROGRESS: "bg-indigo-50 text-indigo-700 border-indigo-200",
  WAITING_FOR_APPROVAL: "bg-amber-50 text-amber-800 border-amber-200",
  PAUSED_FOR_APPROVAL: "bg-amber-50 text-amber-800 border-amber-200",
  PAUSED: "bg-amber-50 text-amber-800 border-amber-200",
  PENDING: "bg-amber-50 text-amber-800 border-amber-200",
  RESOLVED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  COMPLETED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  SUCCESS: "bg-emerald-50 text-emerald-700 border-emerald-200",
  APPROVED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  EDITED_APPROVED: "bg-teal-50 text-teal-700 border-teal-200",
  DELIVERED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  PAID: "bg-emerald-50 text-emerald-700 border-emerald-200",
  ESCALATED: "bg-rose-50 text-rose-700 border-rose-200",
  FAILED: "bg-rose-50 text-rose-700 border-rose-200",
  REJECTED: "bg-rose-50 text-rose-700 border-rose-200",
  MAX_STEPS_REACHED: "bg-rose-50 text-rose-700 border-rose-200",
  FRAUD: "bg-rose-100 text-rose-800 border-rose-300",
  WARNING: "bg-orange-50 text-orange-700 border-orange-200",
  DELAYED: "bg-orange-50 text-orange-700 border-orange-200",
  IN_TRANSIT: "bg-sky-50 text-sky-700 border-sky-200",
  PARTIALLY_SHIPPED: "bg-violet-50 text-violet-700 border-violet-200",
  LOW: "bg-slate-100 text-slate-600 border-slate-200",
  MEDIUM: "bg-sky-50 text-sky-700 border-sky-200",
  HIGH: "bg-orange-50 text-orange-700 border-orange-200",
  URGENT: "bg-rose-100 text-rose-800 border-rose-300",
  RUNNING: "bg-indigo-50 text-indigo-700 border-indigo-200",
  CANCELLED: "bg-slate-100 text-slate-600 border-slate-200",
  VOIDED: "bg-slate-100 text-slate-600 border-slate-200",
  REFUNDED: "bg-teal-50 text-teal-700 border-teal-200",
  RETURNED: "bg-teal-50 text-teal-700 border-teal-200",
};

export const StatusBadge: React.FC<{ value: string; label?: string }> = ({ value, label }) => {
  const cls = STYLES[value] || "bg-slate-100 text-slate-700 border-slate-200";
  const text = label || value.replace(/_/g, " ");
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium border whitespace-nowrap ${cls}`}
    >
      {text}
    </span>
  );
};
