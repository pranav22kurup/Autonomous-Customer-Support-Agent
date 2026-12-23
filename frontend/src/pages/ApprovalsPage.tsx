import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Check, Edit3, ExternalLink, X } from "lucide-react";
import { api } from "../services/api";
import { useAsyncData } from "../hooks/usePolling";
import { StatusBadge } from "../components/StatusBadge";
import type { ApprovalDetail } from "../types";

export const ApprovalsPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [statusFilter, setStatusFilter] = useState("PENDING");
  const { data: approvals, loading, error, reload } = useAsyncData(
    () => api.listApprovals(statusFilter),
    [statusFilter]
  );

  const selectedId = searchParams.get("id") || approvals?.[0]?.id || "";
  const [detail, setDetail] = useState<ApprovalDetail | null>(null);
  const [editAmount, setEditAmount] = useState("");
  const [editReason, setEditReason] = useState("");
  const [reviewerNotes, setReviewerNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let active = true;
    api
      .getApproval(selectedId)
      .then((d) => {
        if (!active) return;
        setDetail(d);
        setEditAmount(String(d.action_payload?.amount || ""));
        setEditReason(String(d.action_payload?.reason || ""));
        setReviewerNotes(d.reviewer_notes || "");
      })
      .catch(() => {
        if (active) setDetail(null);
      });
    return () => {
      active = false;
    };
  }, [selectedId]);

  const handleAction = async (mode: "approve" | "edit_approve" | "reject") => {
    if (!detail) return;
    setBusy(true);
    setFeedback(null);
    try {
      let updated: ApprovalDetail;
      if (mode === "approve") {
        updated = await api.approveRequest(detail.id, reviewerNotes);
        setFeedback({ kind: "ok", text: "Refund approved, executed once, and agent workflow resumed." });
      } else if (mode === "edit_approve") {
        const numericAmt = Number(editAmount);
        if (!Number.isFinite(numericAmt) || numericAmt <= 0) {
          throw new Error("Enter a valid positive refund amount.");
        }
        updated = await api.editRequest(detail.id, {
          amount: numericAmt,
          reason: editReason,
          reviewer_notes: reviewerNotes,
          approve: true,
        });
        setFeedback({ kind: "ok", text: "Edited refund approved, executed, and agent workflow resumed." });
      } else {
        updated = await api.rejectRequest(detail.id, reviewerNotes);
        setFeedback({ kind: "ok", text: "Approval rejected and customer notified via resumed workflow." });
      }
      setDetail(updated);
      await reload();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Action failed",
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Human Approval Queue</h2>
          <p className="text-sm text-slate-500">
            Review refunds exceeding $100.00. Approvals revalidate deterministic policy before executing.
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          {["PENDING", "ALL", "APPROVED", "EDITED_APPROVED", "REJECTED"].map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium border ${
                statusFilter === st
                  ? "bg-slate-900 text-white border-slate-900"
                  : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
              }`}
            >
              {st.replace(/_/g, " ")}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 text-xs font-semibold uppercase tracking-wide text-slate-500">
            Approval Requests ({approvals?.length ?? 0})
          </div>
          <div className="divide-y divide-slate-100 max-h-[680px] overflow-y-auto">
            {loading && !approvals ? (
              <div className="p-6 text-center text-sm text-slate-500">Loading queue...</div>
            ) : approvals && approvals.length > 0 ? (
              approvals.map((a) => (
                <button
                  key={a.id}
                  type="button"
                  onClick={() => {
                    setFeedback(null);
                    setSearchParams({ id: a.id });
                  }}
                  className={`w-full text-left px-4 py-3.5 hover:bg-slate-50 transition-colors ${
                    a.id === selectedId ? "bg-indigo-50/60 border-l-4 border-l-indigo-600" : ""
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs text-slate-500">
                      {a.ticket_number} · {a.order_number}
                    </span>
                    <span className="text-sm font-bold text-slate-900 tabular-nums">
                      ${String(a.action_payload?.amount || "0.00")}
                    </span>
                  </div>
                  <p className="text-sm font-medium text-slate-900 mt-1">{a.customer_name}</p>
                  <p className="text-xs text-slate-500 truncate mt-0.5">
                    {String(a.action_payload?.reason || "")}
                  </p>
                  <div className="mt-2 flex items-center justify-between">
                    <StatusBadge value={a.approval_status} />
                    <span className="text-[11px] text-slate-400">
                      {new Date(a.created_at).toLocaleDateString()}
                    </span>
                  </div>
                </button>
              ))
            ) : (
              <div className="p-8 text-center text-sm text-slate-500">
                No approval requests in this view.
              </div>
            )}
          </div>
        </div>

        <div className="lg:col-span-7">
          {detail ? (
            <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 space-y-5">
              <div className="flex items-start justify-between gap-3 flex-wrap">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <h3 className="text-base font-bold text-slate-900">
                      Refund Review · {detail.order_number}
                    </h3>
                    <StatusBadge value={detail.approval_status} />
                  </div>
                  <p className="text-xs font-mono text-slate-400 mt-1">Approval ID: {detail.id}</p>
                </div>
                <div className="flex items-center gap-3 text-xs">
                  <Link
                    to={`/tickets/${detail.ticket_id}`}
                    className="inline-flex items-center gap-1 font-medium text-indigo-600 hover:underline"
                  >
                    Ticket {detail.ticket_number} <ExternalLink className="w-3 h-3" />
                  </Link>
                  <Link
                    to={`/agent-runs/${detail.agent_run_id}`}
                    className="inline-flex items-center gap-1 font-medium text-indigo-600 hover:underline"
                  >
                    Agent Trace <ExternalLink className="w-3 h-3" />
                  </Link>
                </div>
              </div>

              {feedback && (
                <div
                  className={`p-3 rounded-lg text-sm border ${
                    feedback.kind === "ok"
                      ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                      : "bg-rose-50 border-rose-200 text-rose-700"
                  }`}
                >
                  {feedback.text}
                </div>
              )}

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-slate-50 rounded-lg border border-slate-200 p-3.5 text-xs">
                <div>
                  <p className="text-slate-500">Customer</p>
                  <p className="font-semibold text-slate-900 mt-0.5">{detail.customer?.name || "—"}</p>
                </div>
                <div>
                  <p className="text-slate-500">Order Total</p>
                  <p className="font-semibold text-slate-900 mt-0.5 tabular-nums">
                    ${detail.order?.total_amount || String(detail.action_payload?.order_total || "—")}
                  </p>
                </div>
                <div>
                  <p className="text-slate-500">Requested Refund</p>
                  <p className="font-bold text-amber-700 mt-0.5 tabular-nums">
                    ${String(detail.action_payload?.amount || "0.00")}
                  </p>
                </div>
                <div>
                  <p className="text-slate-500">Order Status</p>
                  <div className="mt-0.5">
                    <StatusBadge value={detail.order?.order_status || "UNKNOWN"} />
                  </div>
                </div>
              </div>

              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2">
                  Conversation Context
                </p>
                <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
                  {detail.messages
                    .filter((m) => !m.is_internal)
                    .map((m) => (
                      <div key={m.id} className="p-2.5 rounded-lg border border-slate-200 text-xs bg-slate-50/70">
                        <span className="font-semibold text-slate-700">{m.sender_type}: </span>
                        <span className="text-slate-700">{m.message}</span>
                      </div>
                    ))}
                </div>
              </div>

              {detail.approval_status === "PENDING" ? (
                <div className="space-y-4 pt-3 border-t border-slate-200">
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Refund Amount (USD)
                      </label>
                      <input
                        type="number"
                        step="0.01"
                        min="0.01"
                        value={editAmount}
                        onChange={(e) => setEditAmount(e.target.value)}
                        className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg tabular-nums"
                      />
                    </div>
                    <div className="sm:col-span-2">
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Refund Reason
                      </label>
                      <input
                        value={editReason}
                        onChange={(e) => setEditReason(e.target.value)}
                        className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-700 mb-1">
                      Reviewer Notes
                    </label>
                    <textarea
                      rows={2}
                      value={reviewerNotes}
                      onChange={(e) => setReviewerNotes(e.target.value)}
                      placeholder="Add rationale for approval, adjustment, or rejection..."
                      className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg"
                    />
                  </div>
                  <div className="flex flex-wrap items-center gap-2.5">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleAction("approve")}
                      className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium text-white bg-emerald-600 rounded-lg hover:bg-emerald-700 disabled:opacity-50"
                    >
                      <Check className="w-4 h-4" />
                      Approve
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleAction("edit_approve")}
                      className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 disabled:opacity-50"
                    >
                      <Edit3 className="w-4 h-4" />
                      Edit &amp; Approve
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleAction("reject")}
                      className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium text-white bg-rose-600 rounded-lg hover:bg-rose-700 disabled:opacity-50"
                    >
                      <X className="w-4 h-4" />
                      Reject
                    </button>
                  </div>
                </div>
              ) : (
                <div className="pt-3 border-t border-slate-200 text-xs space-y-1 text-slate-600">
                  <p>
                    <strong>Reviewed by:</strong> {detail.reviewer_id || "—"}
                  </p>
                  <p>
                    <strong>Reviewed at:</strong>{" "}
                    {detail.reviewed_at ? new Date(detail.reviewed_at).toLocaleString() : "—"}
                  </p>
                  <p>
                    <strong>Notes:</strong> {detail.reviewer_notes || "None"}
                  </p>
                </div>
              )}
            </div>
          ) : (
            <div className="bg-white rounded-xl border border-slate-200 p-10 text-center text-sm text-slate-500">
              Select an approval request from the queue to review details.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
