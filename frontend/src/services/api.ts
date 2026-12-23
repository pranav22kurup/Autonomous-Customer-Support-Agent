import type {
  AgentRunDetail,
  AgentRunSummary,
  ApprovalDetail,
  ApprovalRequest,
  AuthSession,
  Customer,
  DashboardMetrics,
  HealthInfo,
  OrderDetail,
  TicketDetail,
  TicketMessage,
  TicketPriority,
  TicketSummary,
} from "../types";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "";
const TOKEN_STORAGE_KEY = "supportops_jwt_session";

let cachedSession: AuthSession | null = null;
let inFlightSession: Promise<AuthSession> | null = null;

function clearStoredSession(): void {
  cachedSession = null;
  try {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // ignore storage errors
  }
}

function loadStoredSession(): AuthSession | null {
  try {
    const raw = localStorage.getItem(TOKEN_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as AuthSession;
    if (new Date(parsed.expires_at).getTime() <= Date.now() + 30_000) {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export async function ensureReviewerSession(forceRefresh = false): Promise<AuthSession> {
  if (forceRefresh) {
    clearStoredSession();
  }
  if (!forceRefresh && cachedSession && cachedSession.role === "reviewer") {
    return cachedSession;
  }
  if (!forceRefresh) {
    const stored = loadStoredSession();
    if (stored && stored.role === "reviewer") {
      cachedSession = stored;
      return stored;
    }
  }
  if (!inFlightSession) {
    inFlightSession = (async () => {
      const resp = await fetch(`${API_BASE}/api/auth/token`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ role: "reviewer" }),
      });
      if (!resp.ok) {
        throw new Error(`Failed to authenticate reviewer session (${resp.status})`);
      }
      const session = (await resp.json()) as AuthSession;
      cachedSession = session;
      localStorage.setItem(TOKEN_STORAGE_KEY, JSON.stringify(session));
      return session;
    })().finally(() => {
      inFlightSession = null;
    });
  }
  return inFlightSession;
}

async function request<T>(path: string, init: RequestInit = {}, retried = false): Promise<T> {
  const session = await ensureReviewerSession();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Authorization: `Bearer ${session.access_token}`,
    ...(init.headers as Record<string, string> | undefined),
  };
  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  // If backend secret rotated or token expired server-side, refresh token once and retry cleanly
  if (resp.status === 401 && !retried) {
    await ensureReviewerSession(true);
    return request<T>(path, init, true);
  }
  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    try {
      const data = await resp.json();
      message = data.message || data.detail || message;
    } catch {
      // keep fallback message
    }
    throw new Error(message);
  }
  return (await resp.json()) as T;
}

export const api = {
  health: async (): Promise<HealthInfo> => {
    const resp = await fetch(`${API_BASE}/health`);
    if (!resp.ok) throw new Error("Backend offline");
    return (await resp.json()) as HealthInfo;
  },

  dashboardMetrics: () => request<DashboardMetrics>("/api/dashboard/metrics"),

  listCustomers: () => request<Customer[]>("/api/customers?limit=100"),
  listOrders: (customerId?: string) =>
    request<OrderDetail[]>(
      `/api/orders?limit=200${customerId ? `&customer_id=${encodeURIComponent(customerId)}` : ""}`
    ),

  listTickets: (params?: { status?: string; priority?: string; search?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.status && params.status !== "ALL") qs.set("status", params.status);
    if (params?.priority && params.priority !== "ALL") qs.set("priority", params.priority);
    if (params?.search) qs.set("search", params.search);
    if (params?.limit) qs.set("limit", String(params.limit));
    const query = qs.toString();
    return request<TicketSummary[]>(`/api/tickets${query ? `?${query}` : ""}`);
  },

  getTicket: (ticketId: string) => request<TicketDetail>(`/api/tickets/${ticketId}`),

  createTicket: (payload: {
    customer_id: string;
    order_number?: string;
    subject: string;
    message: string;
    priority: TicketPriority;
    auto_process: boolean;
  }) =>
    request<TicketDetail>("/api/tickets", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  postMessage: (ticketId: string, message: string, isInternal = false) =>
    request<TicketMessage>(`/api/tickets/${ticketId}/messages`, {
      method: "POST",
      body: JSON.stringify({ message, sender_type: "HUMAN_AGENT", is_internal: isInternal }),
    }),

  processTicket: (ticketId: string) =>
    request<AgentRunDetail>(`/api/tickets/${ticketId}/process`, { method: "POST" }),

  listTicketRuns: (ticketId: string) => request<AgentRunSummary[]>(`/api/tickets/${ticketId}/runs`),

  getAgentRun: (runId: string) => request<AgentRunDetail>(`/api/agent-runs/${runId}`),

  listApprovals: (status?: string) => {
    const qs = status && status !== "ALL" ? `?status=${encodeURIComponent(status)}` : "";
    return request<ApprovalRequest[]>(`/api/approvals${qs}`);
  },

  getApproval: (approvalId: string) => request<ApprovalDetail>(`/api/approvals/${approvalId}`),

  approveRequest: (approvalId: string, reviewerNotes: string) =>
    request<ApprovalDetail>(`/api/approvals/${approvalId}/approve`, {
      method: "POST",
      body: JSON.stringify({ reviewer_notes: reviewerNotes }),
    }),

  rejectRequest: (approvalId: string, reviewerNotes: string) =>
    request<ApprovalDetail>(`/api/approvals/${approvalId}/reject`, {
      method: "POST",
      body: JSON.stringify({ reviewer_notes: reviewerNotes }),
    }),

  editRequest: (
    approvalId: string,
    payload: { amount?: number; reason?: string; reviewer_notes: string; approve: boolean }
  ) =>
    request<ApprovalDetail>(`/api/approvals/${approvalId}/edit`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
