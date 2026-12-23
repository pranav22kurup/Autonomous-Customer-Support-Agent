import React, { useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  PauseCircle,
  RefreshCw,
  ShieldAlert,
  Wrench,
  XCircle,
} from "lucide-react";
import type { AgentExecutionLog } from "../types";
import { StatusBadge } from "./StatusBadge";

function getStepIcon(log: AgentExecutionLog) {
  if (log.action_type === "SECURITY_EVENT") {
    return <ShieldAlert className="w-4 h-4 text-rose-600" />;
  }
  if (log.execution_status === "PAUSED" || log.action_type === "APPROVAL_WAIT") {
    return <PauseCircle className="w-4 h-4 text-amber-600" />;
  }
  if (log.execution_status === "FAILED" || log.execution_status === "REJECTED") {
    return <XCircle className="w-4 h-4 text-rose-600" />;
  }
  if (log.action_type === "RETRY") {
    return <RefreshCw className="w-4 h-4 text-orange-600" />;
  }
  if (log.action_type === "LLM_CALL") {
    return <Bot className="w-4 h-4 text-indigo-600" />;
  }
  if (log.action_type === "TOOL_CALL") {
    return <Wrench className="w-4 h-4 text-sky-600" />;
  }
  if (log.execution_status === "WARNING") {
    return <AlertTriangle className="w-4 h-4 text-orange-600" />;
  }
  return <CheckCircle2 className="w-4 h-4 text-emerald-600" />;
}

function getBorderTone(log: AgentExecutionLog) {
  if (log.action_type === "SECURITY_EVENT") return "border-l-rose-500 bg-rose-50/30";
  if (log.execution_status === "PAUSED") return "border-l-amber-500 bg-amber-50/30";
  if (log.execution_status === "FAILED" || log.execution_status === "REJECTED")
    return "border-l-rose-400 bg-rose-50/20";
  if (log.execution_status === "WARNING") return "border-l-orange-400 bg-orange-50/20";
  return "border-l-emerald-500 bg-white";
}

export const ExecutionTimeline: React.FC<{ logs: AgentExecutionLog[] }> = ({ logs }) => {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  if (logs.length === 0) {
    return (
      <div className="bg-white border border-slate-200 rounded-xl p-8 text-center text-sm text-slate-500">
        No execution log entries recorded for this run.
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {logs.map((log) => {
        const isOpen = expanded[log.id] ?? (log.execution_status !== "SUCCESS" || log.action_type === "TOOL_CALL");
        return (
          <div
            key={log.id}
            className={`border border-slate-200 border-l-4 rounded-xl overflow-hidden shadow-sm ${getBorderTone(log)}`}
          >
            <button
              type="button"
              onClick={() => setExpanded((prev) => ({ ...prev, [log.id]: !isOpen }))}
              className="w-full px-4 py-3 flex items-center justify-between gap-3 text-left hover:bg-slate-50/60 transition-colors"
            >
              <div className="flex items-center gap-3 min-w-0">
                <span className="shrink-0 w-7 h-7 rounded-full bg-slate-100 border border-slate-200 flex items-center justify-center text-xs font-semibold text-slate-700 tabular-nums">
                  {log.step_number}
                </span>
                <span className="shrink-0">{getStepIcon(log)}</span>
                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-sm font-semibold text-slate-900">
                      {log.tool_name ? log.tool_name : log.action_type.replace(/_/g, " ")}
                    </span>
                    <span className="text-[11px] font-mono text-slate-500 bg-slate-100 px-1.5 py-0.5 rounded">
                      {log.action_type}
                    </span>
                    <StatusBadge value={log.execution_status} />
                  </div>
                  {log.error_message && (
                    <p className="mt-0.5 text-xs text-rose-700 truncate">{log.error_message}</p>
                  )}
                </div>
              </div>
              <div className="flex items-center gap-4 shrink-0 text-xs text-slate-500 tabular-nums">
                {log.tokens_used > 0 && <span>{log.tokens_used} tok</span>}
                <span className="inline-flex items-center gap-1">
                  <Clock className="w-3 h-3" />
                  {log.execution_time_ms} ms
                </span>
                {isOpen ? (
                  <ChevronDown className="w-4 h-4 text-slate-400" />
                ) : (
                  <ChevronRight className="w-4 h-4 text-slate-400" />
                )}
              </div>
            </button>

            {isOpen && (
              <div className="border-t border-slate-200 bg-slate-50/70 px-4 py-3 grid grid-cols-1 lg:grid-cols-2 gap-3">
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1">
                    Input / Arguments
                  </p>
                  <pre className="text-xs font-mono bg-white border border-slate-200 rounded-lg p-2.5 overflow-x-auto max-h-56 text-slate-700">
                    {log.input_data ? JSON.stringify(log.input_data, null, 2) : "—"}
                  </pre>
                </div>
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1">
                    Output / Result
                  </p>
                  <pre className="text-xs font-mono bg-white border border-slate-200 rounded-lg p-2.5 overflow-x-auto max-h-56 text-slate-700">
                    {log.output_data ? JSON.stringify(log.output_data, null, 2) : "—"}
                  </pre>
                </div>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
};
