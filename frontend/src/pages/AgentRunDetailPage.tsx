import React from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Clock, Cpu, DollarSign, Layers, Zap } from "lucide-react";
import { api } from "../services/api";
import { useAsyncData } from "../hooks/usePolling";
import { StatusBadge } from "../components/StatusBadge";
import { ExecutionTimeline } from "../components/ExecutionTimeline";

export const AgentRunDetailPage: React.FC = () => {
  const { runId = "" } = useParams();
  const { data: run, loading, error } = useAsyncData(() => api.getAgentRun(runId), [runId]);

  if (loading && !run) {
    return <div className="p-8 text-center text-sm text-slate-500">Loading execution trace...</div>;
  }
  if (error || !run) {
    return (
      <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">
        {error || "Agent run not found"}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <Link
          to={`/tickets/${run.ticket_id}`}
          className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-800 mb-2"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          Back to ticket
        </Link>
        <div className="flex items-center gap-3 flex-wrap">
          <h2 className="text-xl font-bold text-slate-900">Agent Execution Trace</h2>
          <StatusBadge value={run.run_status} />
        </div>
        <p className="text-xs font-mono text-slate-500 mt-1">Run ID: {run.id}</p>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <div className="bg-white rounded-xl border border-slate-200 p-3.5">
          <p className="text-[11px] text-slate-500 flex items-center gap-1">
            <Cpu className="w-3 h-3" /> Model
          </p>
          <p className="text-xs font-mono font-semibold text-slate-900 mt-1 truncate">
            {run.model_provider} · {run.model_name}
          </p>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-3.5">
          <p className="text-[11px] text-slate-500 flex items-center gap-1">
            <Layers className="w-3 h-3" /> Steps
          </p>
          <p className="text-sm font-semibold text-slate-900 mt-1 tabular-nums">
            {run.current_step} / {run.max_steps}
          </p>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-3.5">
          <p className="text-[11px] text-slate-500 flex items-center gap-1">
            <Zap className="w-3 h-3" /> Tokens
          </p>
          <p className="text-sm font-semibold text-slate-900 mt-1 tabular-nums">
            {run.total_tokens.toLocaleString()}
          </p>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-3.5">
          <p className="text-[11px] text-slate-500 flex items-center gap-1">
            <DollarSign className="w-3 h-3" /> Est. Cost
          </p>
          <p className="text-sm font-semibold text-slate-900 mt-1 tabular-nums">
            ${Number(run.estimated_cost).toFixed(4)}
          </p>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-3.5">
          <p className="text-[11px] text-slate-500 flex items-center gap-1">
            <Clock className="w-3 h-3" /> Duration
          </p>
          <p className="text-sm font-semibold text-slate-900 mt-1 tabular-nums">
            {run.execution_time_ms} ms
          </p>
        </div>
      </div>

      {run.error_message && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-800">
          <strong>Error:</strong> {run.error_message}
        </div>
      )}

      <div>
        <h3 className="text-sm font-semibold text-slate-900 mb-3">
          Chronological Execution Timeline ({run.logs.length} events)
        </h3>
        <ExecutionTimeline logs={run.logs} />
      </div>
    </div>
  );
};
