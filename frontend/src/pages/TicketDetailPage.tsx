import React, { useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  Bot,
  ExternalLink,
  Package,
  Play,
  Send,
  ShieldAlert,
  User,
} from "lucide-react";
import { api } from "../services/api";
import { useAsyncData } from "../hooks/usePolling";
import { StatusBadge } from "../components/StatusBadge";

export const TicketDetailPage: React.FC = () => {
  const { ticketId = "" } = useParams();
  const { data: ticket, loading, error, reload } = useAsyncData(
    () => api.getTicket(ticketId),
    [ticketId]
  );
  const { data: runs, reload: reloadRuns } = useAsyncData(
    () => api.listTicketRuns(ticketId),
    [ticketId]
  );

  const [replyText, setReplyText] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionErr, setActionErr] = useState<string | null>(null);

  const handleProcess = async () => {
    setBusy(true);
    setActionErr(null);
    try {
      await api.processTicket(ticketId);
      await Promise.all([reload(), reloadRuns()]);
    } catch (err) {
      setActionErr(err instanceof Error ? err.message : "Failed to run agent");
    } finally {
      setBusy(false);
    }
  };

  const handleReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!replyText.trim()) return;
    setBusy(true);
    setActionErr(null);
    try {
      await api.postMessage(ticketId, replyText.trim(), false);
      setReplyText("");
      await reload();
    } catch (err) {
      setActionErr(err instanceof Error ? err.message : "Failed to send message");
    } finally {
      setBusy(false);
    }
  };

  if (loading && !ticket) {
    return <div className="p-8 text-center text-sm text-slate-500">Loading ticket details...</div>;
  }
  if (error || !ticket) {
    return (
      <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">
        {error || "Ticket not found"}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <Link to="/tickets" className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-800 mb-2">
            <ArrowLeft className="w-3.5 h-3.5" />
            Back to tickets
          </Link>
          <div className="flex items-center gap-2.5 flex-wrap">
            <span className="text-sm font-mono text-slate-500">{ticket.ticket_number}</span>
            <h2 className="text-xl font-bold text-slate-900">{ticket.subject}</h2>
            <StatusBadge value={ticket.status} />
            <StatusBadge value={ticket.priority} />
            {ticket.security_flag && <StatusBadge value="FRAUD" label="Security Flag" />}
          </div>
        </div>
        <button
          type="button"
          onClick={handleProcess}
          disabled={busy || ticket.status === "WAITING_FOR_APPROVAL"}
          className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 disabled:opacity-50"
        >
          <Play className="w-4 h-4" />
          {busy ? "Processing..." : "Process with Agent"}
        </button>
      </div>

      {actionErr && (
        <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">
          {actionErr}
        </div>
      )}

      {ticket.escalation_reason && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-rose-600 shrink-0 mt-0.5" />
          <div>
            <p className="text-sm font-semibold text-rose-900">Escalated to Human Support</p>
            <p className="text-sm text-rose-800 mt-0.5">{ticket.escalation_reason}</p>
          </div>
        </div>
      )}

      {ticket.status === "WAITING_FOR_APPROVAL" && (
        <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 flex items-center justify-between gap-3">
          <div className="text-sm text-amber-900">
            <strong>Paused for Human Approval:</strong> This ticket has a pending high-value refund awaiting review.
          </div>
          <Link
            to="/approvals"
            className="px-3 py-1.5 text-xs font-semibold rounded-lg bg-amber-600 text-white hover:bg-amber-700 shrink-0"
          >
            Open Approval Queue
          </Link>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-6">
          {/* Conversation Thread */}
          <section className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200">
              <h3 className="text-sm font-semibold text-slate-900">Conversation Thread</h3>
            </div>
            <div className="p-5 space-y-4">
              {ticket.messages.map((m) => {
                const isCust = m.sender_type === "CUSTOMER";
                const isSys = m.sender_type === "SYSTEM";
                return (
                  <div
                    key={m.id}
                    className={`rounded-xl p-3.5 border ${
                      isSys
                        ? "bg-slate-50 border-slate-200 text-slate-600 text-xs"
                        : isCust
                        ? "bg-sky-50/50 border-sky-100"
                        : m.sender_type === "AGENT"
                        ? "bg-indigo-50/40 border-indigo-100"
                        : "bg-emerald-50/40 border-emerald-100"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 mb-1.5">
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-700">
                        {m.sender_type === "AGENT" ? (
                          <Bot className="w-3.5 h-3.5 text-indigo-600" />
                        ) : (
                          <User className="w-3.5 h-3.5 text-slate-500" />
                        )}
                        {m.sender_type.replace(/_/g, " ")}
                        {m.is_internal && (
                          <span className="px-1.5 py-0.5 rounded bg-slate-200 text-slate-700 text-[10px]">
                            INTERNAL
                          </span>
                        )}
                      </span>
                      <span className="text-[11px] text-slate-400 tabular-nums">
                        {new Date(m.created_at).toLocaleString()}
                      </span>
                    </div>
                    <p className="text-sm whitespace-pre-wrap text-slate-800">{m.message}</p>
                  </div>
                );
              })}

              <form onSubmit={handleReply} className="pt-2 border-t border-slate-100 flex gap-2">
                <input
                  value={replyText}
                  onChange={(e) => setReplyText(e.target.value)}
                  placeholder="Send a human agent reply to this thread..."
                  className="flex-1 px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
                <button
                  type="submit"
                  disabled={busy || !replyText.trim()}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 text-sm font-medium text-white bg-slate-900 rounded-lg hover:bg-slate-800 disabled:opacity-50"
                >
                  <Send className="w-4 h-4" />
                  Send
                </button>
              </form>
            </div>
          </section>

          {/* Agent Execution History */}
          <section className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200">
              <h3 className="text-sm font-semibold text-slate-900">Agent Execution History</h3>
            </div>
            <div className="divide-y divide-slate-100">
              {runs && runs.length > 0 ? (
                runs.map((r) => (
                  <Link
                    key={r.id}
                    to={`/agent-runs/${r.id}`}
                    className="flex items-center justify-between px-5 py-3.5 hover:bg-slate-50 transition-colors"
                  >
                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <StatusBadge value={r.run_status} />
                        <span className="text-xs font-mono text-slate-600">
                          {r.model_provider} · {r.model_name}
                        </span>
                      </div>
                      <p className="text-xs text-slate-500 mt-1 tabular-nums">
                        {r.current_step}/{r.max_steps} steps · {r.total_tokens} tokens · {r.execution_time_ms} ms ·{" "}
                        {new Date(r.started_at).toLocaleString()}
                      </p>
                    </div>
                    <span className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600">
                      View Trace <ExternalLink className="w-3.5 h-3.5" />
                    </span>
                  </Link>
                ))
              ) : (
                <div className="px-5 py-6 text-center text-sm text-slate-500">
                  No agent runs yet. Click &ldquo;Process with Agent&rdquo; to start.
                </div>
              )}
            </div>
          </section>
        </div>

        {/* Side Column: Customer & Order Details */}
        <div className="space-y-5">
          <section className="bg-white rounded-xl border border-slate-200 shadow-sm p-5">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-3 flex items-center gap-1.5">
              <User className="w-3.5 h-3.5" /> Customer
            </h3>
            {ticket.customer ? (
              <div className="space-y-1.5 text-sm">
                <p className="font-semibold text-slate-900">{ticket.customer.name}</p>
                <p className="text-slate-600">{ticket.customer.email}</p>
                <p className="text-slate-500 font-mono text-xs">{ticket.customer.phone}</p>
              </div>
            ) : (
              <p className="text-sm text-slate-500">—</p>
            )}
          </section>

          <section className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 space-y-4">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 flex items-center gap-1.5">
              <Package className="w-3.5 h-3.5" /> Order Details
            </h3>
            {ticket.order ? (
              <>
                <div className="flex items-center justify-between">
                  <span className="font-mono font-semibold text-sm text-slate-900">
                    {ticket.order.order_number}
                  </span>
                  <StatusBadge value={ticket.order.order_status} />
                </div>
                {ticket.order.fraud_flag && (
                  <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-start gap-2">
                    <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5 text-rose-600" />
                    <div>
                      <strong>FRAUD FLAGGED:</strong> {ticket.order.fraud_reason || "Escalation mandatory."}
                    </div>
                  </div>
                )}
                <div className="text-xs space-y-1.5 text-slate-600">
                  <div className="flex justify-between">
                    <span>Total Amount</span>
                    <span className="font-semibold text-slate-900 tabular-nums">
                      ${ticket.order.total_amount}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span>Order Date</span>
                    <span>{new Date(ticket.order.order_date).toLocaleDateString()}</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Delivery Date</span>
                    <span>
                      {ticket.order.delivery_date
                        ? new Date(ticket.order.delivery_date).toLocaleDateString()
                        : "Not delivered"}
                    </span>
                  </div>
                </div>

                {ticket.order.items.length > 0 && (
                  <div className="pt-3 border-t border-slate-100">
                    <p className="text-[11px] font-semibold uppercase text-slate-500 mb-2">Items</p>
                    <ul className="space-y-1.5 text-xs">
                      {ticket.order.items.map((item) => (
                        <li key={item.id} className="flex justify-between gap-2">
                          <span className="text-slate-700">
                            {item.quantity}× {item.product_name}
                          </span>
                          <span className="font-mono text-slate-600">${item.unit_price}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {ticket.order.payments.length > 0 && (
                  <div className="pt-3 border-t border-slate-100">
                    <p className="text-[11px] font-semibold uppercase text-slate-500 mb-2">Payments</p>
                    {ticket.order.payments.map((p) => (
                      <div key={p.id} className="flex items-center justify-between text-xs">
                        <span className="text-slate-700">{p.payment_method}</span>
                        <StatusBadge value={p.payment_status} />
                      </div>
                    ))}
                  </div>
                )}

                {ticket.order.shipments.length > 0 && (
                  <div className="pt-3 border-t border-slate-100">
                    <p className="text-[11px] font-semibold uppercase text-slate-500 mb-2">Shipments</p>
                    <div className="space-y-2">
                      {ticket.order.shipments.map((s) => (
                        <div key={s.id} className="p-2 rounded-lg bg-slate-50 border border-slate-100 text-xs space-y-1">
                          <div className="flex items-center justify-between">
                            <span className="font-medium text-slate-800">{s.carrier}</span>
                            <StatusBadge value={s.shipment_status} />
                          </div>
                          <p className="font-mono text-[11px] text-slate-500">{s.tracking_number}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {ticket.order.refunds.length > 0 && (
                  <div className="pt-3 border-t border-slate-100">
                    <p className="text-[11px] font-semibold uppercase text-slate-500 mb-2">Refund History</p>
                    <div className="space-y-1.5">
                      {ticket.order.refunds.map((rf) => (
                        <div key={rf.id} className="p-2 rounded-lg bg-teal-50 border border-teal-200 text-xs">
                          <div className="flex justify-between font-semibold text-teal-900">
                            <span>${rf.amount}</span>
                            <span>{rf.refund_status}</span>
                          </div>
                          <p className="text-teal-800 mt-0.5">{rf.reason}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            ) : (
              <p className="text-sm text-slate-500">No order attached to this ticket.</p>
            )}
          </section>
        </div>
      </div>
    </div>
  );
};
