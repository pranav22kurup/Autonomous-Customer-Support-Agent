import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Plus, Search, ShieldAlert, X } from "lucide-react";
import { api } from "../services/api";
import { useAsyncData } from "../hooks/usePolling";
import { StatusBadge } from "../components/StatusBadge";
import type { TicketPriority } from "../types";

const STATUS_TABS = ["ALL", "OPEN", "IN_PROGRESS", "WAITING_FOR_APPROVAL", "RESOLVED", "ESCALATED"];

export const TicketsPage: React.FC = () => {
  const navigate = useNavigate();
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [modalOpen, setModalOpen] = useState(false);

  const { data: tickets, loading, error, reload } = useAsyncData(
    () => api.listTickets({ status: statusFilter, search }),
    [statusFilter, search]
  );

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Support Tickets</h2>
          <p className="text-sm text-slate-500">
            Track customer issues, conversation threads, and autonomous agent runs.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setModalOpen(true)}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700"
        >
          <Plus className="w-4 h-4" />
          New Ticket
        </button>
      </div>

      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-1.5 flex-wrap">
          {STATUS_TABS.map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                statusFilter === st
                  ? "bg-slate-900 text-white border-slate-900"
                  : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
              }`}
            >
              {st.replace(/_/g, " ")}
            </button>
          ))}
        </div>
        <div className="relative w-full sm:w-64">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search ticket # or subject..."
            className="w-full pl-9 pr-3 py-1.5 text-sm bg-white border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">
          {error}
        </div>
      )}

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-x-auto">
        <table className="w-full text-sm text-left">
          <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500 border-b border-slate-200">
            <tr>
              <th className="px-3 py-2.5">Ticket</th>
              <th className="px-3 py-2.5">Customer</th>
              <th className="px-3 py-2.5">Order</th>
              <th className="px-3 py-2.5">Subject</th>
              <th className="px-3 py-2.5">Priority</th>
              <th className="px-3 py-2.5">Status</th>
              <th className="px-3 py-2.5">Created</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {loading && !tickets ? (
              <tr>
                <td colSpan={7} className="px-3 py-8 text-center text-slate-500">
                  Loading tickets...
                </td>
              </tr>
            ) : tickets && tickets.length > 0 ? (
              tickets.map((t) => (
                <tr key={t.id} className="hover:bg-slate-50 transition-colors">
                  <td className="px-3 py-2.5 font-mono text-xs whitespace-nowrap">
                    <Link to={`/tickets/${t.id}`} className="text-indigo-600 font-semibold hover:underline">
                      {t.ticket_number}
                    </Link>
                  </td>
                  <td className="px-3 py-2.5 max-w-[160px]">
                    <div className="font-medium text-slate-900 truncate">{t.customer_name || "—"}</div>
                    <div className="text-[11px] text-slate-500 truncate">{t.customer_email || ""}</div>
                  </td>
                  <td className="px-3 py-2.5 font-mono text-xs text-slate-600 whitespace-nowrap">
                    {t.order_number || "—"}
                  </td>
                  <td className="px-3 py-2.5 max-w-[220px]">
                    <Link to={`/tickets/${t.id}`} className="font-medium text-slate-900 hover:text-indigo-600 flex items-center gap-1.5">
                      <span className="truncate">{t.subject}</span>
                      {t.security_flag && (
                        <ShieldAlert className="w-3.5 h-3.5 text-rose-600 shrink-0" />
                      )}
                    </Link>
                  </td>
                  <td className="px-3 py-2.5 whitespace-nowrap">
                    <StatusBadge value={t.priority} />
                  </td>
                  <td className="px-3 py-2.5 whitespace-nowrap">
                    <StatusBadge value={t.status} />
                  </td>
                  <td className="px-3 py-2.5 text-[11px] text-slate-500 whitespace-nowrap tabular-nums">
                    {new Date(t.created_at).toLocaleString(undefined, {
                      month: "short",
                      day: "numeric",
                      hour: "numeric",
                      minute: "2-digit",
                    })}
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan={7} className="px-3 py-8 text-center text-slate-500">
                  No tickets match the current filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {modalOpen && (
        <CreateTicketModal
          onClose={() => setModalOpen(false)}
          onCreated={(ticketId) => {
            setModalOpen(false);
            void reload();
            navigate(`/tickets/${ticketId}`);
          }}
        />
      )}
    </div>
  );
};

const CreateTicketModal: React.FC<{
  onClose: () => void;
  onCreated: (id: string) => void;
}> = ({ onClose, onCreated }) => {
  const { data: customers } = useAsyncData(() => api.listCustomers(), []);
  const [customerId, setCustomerId] = useState("");
  const { data: orders } = useAsyncData(
    () => (customerId ? api.listOrders(customerId) : Promise.resolve([])),
    [customerId]
  );

  const [orderNumber, setOrderNumber] = useState("");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [priority, setPriority] = useState<TicketPriority>("MEDIUM");
  const [autoProcess, setAutoProcess] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!customerId) {
      setErr("Please select a customer.");
      return;
    }
    setSubmitting(true);
    setErr(null);
    try {
      const created = await api.createTicket({
        customer_id: customerId,
        order_number: orderNumber || undefined,
        subject,
        message,
        priority,
        auto_process: autoProcess,
      });
      onCreated(created.id);
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Failed to create ticket");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="bg-white rounded-xl border border-slate-200 shadow-xl w-full max-w-lg overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
          <h3 className="text-base font-semibold text-slate-900">Create Support Ticket</h3>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-slate-600">
            <X className="w-5 h-5" />
          </button>
        </div>
        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          {err && (
            <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
              {err}
            </div>
          )}
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Customer</label>
            <select
              required
              value={customerId}
              onChange={(e) => {
                setCustomerId(e.target.value);
                setOrderNumber("");
              }}
              className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white"
            >
              <option value="">Select a customer...</option>
              {customers?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.email})
                </option>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Order (optional)</label>
              <select
                value={orderNumber}
                onChange={(e) => setOrderNumber(e.target.value)}
                className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white"
              >
                <option value="">None / Mentioned in text</option>
                {orders?.map((o) => (
                  <option key={o.id} value={o.order_number}>
                    {o.order_number} · ${o.total_amount} · {o.order_status}
                    {o.fraud_flag ? " [FRAUD]" : ""}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Priority</label>
              <select
                value={priority}
                onChange={(e) => setPriority(e.target.value as TicketPriority)}
                className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white"
              >
                <option value="LOW">LOW</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="HIGH">HIGH</option>
                <option value="URGENT">URGENT</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Subject</label>
            <input
              required
              minLength={3}
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              placeholder="e.g. Refund request for damaged item"
              className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Customer Message</label>
            <textarea
              required
              rows={4}
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              placeholder="Describe the issue..."
              className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg"
            />
          </div>
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={autoProcess}
              onChange={(e) => setAutoProcess(e.target.checked)}
              className="rounded border-slate-300"
            />
            Process immediately with Autonomous AI Agent
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-sm font-medium text-slate-700 bg-white border border-slate-200 rounded-lg hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 disabled:opacity-50"
            >
              {submitting ? "Creating..." : "Create Ticket"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
