import React from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  AlertOctagon,
  CheckCircle2,
  Clock,
  Hourglass,
  Inbox,
  RefreshCw,
  ShieldAlert,
  Ticket,
} from "lucide-react";
import { api } from "../services/api";
import { useAsyncData } from "../hooks/usePolling";
import { MetricCard } from "../components/MetricCard";
import { StatusBadge } from "../components/StatusBadge";

export const DashboardPage: React.FC = () => {
  const {
    data: metrics,
    loading: mLoading,
    error: mError,
    reload: reloadMetrics,
  } = useAsyncData(() => api.dashboardMetrics(), []);
  const { data: tickets, reload: reloadTickets } = useAsyncData(
    () => api.listTickets({ limit: 8 }),
    []
  );
  const { data: approvals, reload: reloadApprovals } = useAsyncData(
    () => api.listApprovals("PENDING"),
    []
  );

  const handleRefresh = () => {
    void reloadMetrics();
    void reloadTickets();
    void reloadApprovals();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Operations Overview</h2>
          <p className="text-sm text-slate-500">
            Real-time ticket triage, refund policy enforcement, and human approval metrics.
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={handleRefresh}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-sm font-medium text-slate-700 bg-white border border-slate-200 rounded-lg hover:bg-slate-50 whitespace-nowrap"
          >
            <RefreshCw className="w-4 h-4" />
            Refresh
          </button>
          <Link
            to="/tickets"
            className="inline-flex items-center gap-1.5 px-3 py-2 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 whitespace-nowrap"
          >
            View All Tickets
          </Link>
        </div>
      </div>

      {mError && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">
          {mError}
        </div>
      )}

      {mLoading && !metrics ? (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-24 bg-white border border-slate-200 rounded-xl animate-pulse" />
          ))}
        </div>
      ) : (
        metrics && (
          <>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <MetricCard
                label="Total Tickets"
                value={metrics.total_tickets}
                subtext={`${metrics.total_orders} orders in store`}
                icon={Ticket}
                tone="indigo"
              />
              <MetricCard
                label="Open Tickets"
                value={metrics.open_tickets}
                subtext={`${metrics.in_progress_tickets} in progress`}
                icon={Inbox}
                tone="sky"
              />
              <MetricCard
                label="Resolved Tickets"
                value={metrics.resolved_tickets}
                subtext={`${metrics.total_refunds_issued} refunds issued`}
                icon={CheckCircle2}
                tone="emerald"
              />
              <MetricCard
                label="Escalated Tickets"
                value={metrics.escalated_tickets}
                subtext={`${metrics.fraud_flagged_orders} fraud-flagged orders`}
                icon={AlertOctagon}
                tone="rose"
              />
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <MetricCard
                label="Pending Approvals"
                value={metrics.pending_approvals}
                subtext={`${metrics.waiting_for_approval_tickets} tickets paused`}
                icon={Hourglass}
                tone="amber"
              />
              <MetricCard
                label="Agent Success Rate"
                value={`${metrics.agent_success_rate}%`}
                subtext={`${metrics.agent_total_runs} total agent runs`}
                icon={Activity}
                tone="emerald"
              />
              <MetricCard
                label="Avg Resolution Time"
                value={`${Math.round(metrics.avg_resolution_time_ms)} ms`}
                subtext={`${metrics.total_tokens_used.toLocaleString()} tokens used`}
                icon={Clock}
                tone="neutral"
              />
            </div>
          </>
        )
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">Pending Approval Queue</h3>
            <Link to="/approvals" className="text-xs font-medium text-indigo-600 hover:underline">
              Review all
            </Link>
          </div>
          <div className="divide-y divide-slate-100">
            {approvals && approvals.length > 0 ? (
              approvals.slice(0, 5).map((a) => (
                <Link
                  key={a.id}
                  to={`/approvals?id=${a.id}`}
                  className="flex items-center justify-between px-5 py-3.5 hover:bg-slate-50 transition-colors"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-slate-900">
                        {a.ticket_number || "Ticket"} · {a.order_number || "Order"}
                      </span>
                      <StatusBadge value={a.approval_status} />
                    </div>
                    <p className="text-xs text-slate-500 truncate mt-0.5">
                      {a.customer_name} — {String(a.action_payload?.reason || "Refund approval")}
                    </p>
                  </div>
                  <span className="text-sm font-semibold text-amber-700 tabular-nums shrink-0 ml-3">
                    ${String(a.action_payload?.amount || "0.00")}
                  </span>
                </Link>
              ))
            ) : (
              <div className="px-5 py-8 text-center text-sm text-slate-500">
                No pending approvals right now.
              </div>
            )}
          </div>
        </section>

        <section className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">Recent Tickets</h3>
            <Link to="/tickets" className="text-xs font-medium text-indigo-600 hover:underline">
              View all
            </Link>
          </div>
          <div className="divide-y divide-slate-100">
            {tickets && tickets.length > 0 ? (
              tickets.slice(0, 6).map((t) => (
                <Link
                  key={t.id}
                  to={`/tickets/${t.id}`}
                  className="flex items-center justify-between px-5 py-3.5 hover:bg-slate-50 transition-colors"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono text-slate-500">{t.ticket_number}</span>
                      <span className="text-sm font-medium text-slate-900 truncate">{t.subject}</span>
                      {t.security_flag && (
                        <span title="Security flag detected" className="text-rose-600 shrink-0">
                          <ShieldAlert className="w-3.5 h-3.5" />
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-500 mt-0.5">
                      {t.customer_name} {t.order_number ? `· ${t.order_number}` : ""}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0 ml-3">
                    <StatusBadge value={t.status} />
                  </div>
                </Link>
              ))
            ) : (
              <div className="px-5 py-8 text-center text-sm text-slate-500">No tickets found.</div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
};
