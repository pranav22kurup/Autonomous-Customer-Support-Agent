export type TicketStatus =
  | "OPEN"
  | "IN_PROGRESS"
  | "WAITING_FOR_APPROVAL"
  | "RESOLVED"
  | "ESCALATED";

export type TicketPriority = "LOW" | "MEDIUM" | "HIGH" | "URGENT";
export type SenderType = "CUSTOMER" | "AGENT" | "HUMAN_AGENT" | "SYSTEM";
export type ApprovalStatus =
  | "PENDING"
  | "APPROVED"
  | "EDITED_APPROVED"
  | "REJECTED"
  | "CANCELLED";
export type AgentRunStatus =
  | "RUNNING"
  | "PAUSED_FOR_APPROVAL"
  | "COMPLETED"
  | "ESCALATED"
  | "FAILED"
  | "MAX_STEPS_REACHED";
export type ExecutionStatus = "SUCCESS" | "FAILED" | "REJECTED" | "PAUSED" | "WARNING";

export interface AuthSession {
  access_token: string;
  role: "reviewer" | "admin" | "customer";
  customer_id: string | null;
  display_name: string;
  expires_at: string;
}

export interface Customer {
  id: string;
  name: string;
  email: string;
  phone: string;
  created_at: string;
}

export interface OrderItem {
  id: string;
  product_name: string;
  quantity: number;
  unit_price: string;
}

export interface Shipment {
  id: string;
  tracking_number: string;
  carrier: string;
  shipment_status: string;
  shipped_items_summary: string | null;
  estimated_delivery: string | null;
  actual_delivery: string | null;
}

export interface Payment {
  id: string;
  payment_method: string;
  payment_status: string;
  amount: string;
  transaction_reference: string;
}

export interface Refund {
  id: string;
  order_id: string;
  customer_id: string;
  amount: string;
  refund_status: string;
  reason: string;
  idempotency_key: string;
  created_at: string;
}

export interface OrderDetail {
  id: string;
  customer_id: string;
  order_number: string;
  order_status: string;
  total_amount: string;
  order_date: string;
  delivery_date: string | null;
  fraud_flag: boolean;
  fraud_reason: string | null;
  created_at: string;
  items: OrderItem[];
  shipments: Shipment[];
  payments: Payment[];
  refunds: Refund[];
}

export interface TicketMessage {
  id: string;
  ticket_id: string;
  sender_type: SenderType;
  message: string;
  is_internal: boolean;
  created_at: string;
}

export interface TicketSummary {
  id: string;
  ticket_number: string;
  customer_id: string;
  customer_name: string | null;
  customer_email: string | null;
  order_id: string | null;
  order_number: string | null;
  subject: string;
  status: TicketStatus;
  priority: TicketPriority;
  escalation_reason: string | null;
  security_flag: boolean;
  created_at: string;
  updated_at: string;
}

export interface TicketDetail extends TicketSummary {
  customer: Customer | null;
  order: OrderDetail | null;
  messages: TicketMessage[];
}

export interface AgentExecutionLog {
  id: string;
  agent_run_id: string;
  step_number: number;
  action_type: string;
  tool_name: string | null;
  input_data: Record<string, unknown> | null;
  output_data: Record<string, unknown> | null;
  execution_status: ExecutionStatus;
  error_message: string | null;
  tokens_used: number;
  execution_time_ms: number;
  created_at: string;
}

export interface AgentRunSummary {
  id: string;
  ticket_id: string;
  run_status: AgentRunStatus;
  model_provider: string;
  model_name: string;
  current_step: number;
  max_steps: number;
  pending_approval_id: string | null;
  final_summary: string | null;
  error_message: string | null;
  started_at: string;
  completed_at: string | null;
  total_tokens: number;
  estimated_cost: string;
  execution_time_ms: number;
}

export interface AgentRunDetail extends AgentRunSummary {
  logs: AgentExecutionLog[];
}

export interface ApprovalRequest {
  id: string;
  ticket_id: string;
  ticket_number: string | null;
  agent_run_id: string;
  order_id: string | null;
  order_number: string | null;
  customer_name: string | null;
  customer_email: string | null;
  action_type: string;
  action_payload: Record<string, unknown>;
  original_payload: Record<string, unknown>;
  approval_status: ApprovalStatus;
  reviewer_id: string | null;
  reviewer_notes: string | null;
  created_at: string;
  reviewed_at: string | null;
}

export interface ApprovalDetail extends ApprovalRequest {
  ticket: TicketSummary | null;
  customer: Customer | null;
  order: OrderDetail | null;
  messages: TicketMessage[];
}

export interface DashboardMetrics {
  total_tickets: number;
  open_tickets: number;
  in_progress_tickets: number;
  waiting_for_approval_tickets: number;
  resolved_tickets: number;
  escalated_tickets: number;
  pending_approvals: number;
  total_orders: number;
  fraud_flagged_orders: number;
  total_refunds_issued: number;
  agent_total_runs: number;
  agent_success_rate: number;
  avg_resolution_time_ms: number;
  total_tokens_used: number;
}

export interface HealthInfo {
  status: string;
  service: string;
  llm_provider: string;
  llm_model: string;
}
