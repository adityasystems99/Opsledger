// Same-origin calls to the API (proxied by next.config.ts). The session lives in an
// HttpOnly cookie, so nothing here ever holds a credential.

export type Role = "CUSTOMER" | "REVIEWER";

export type Config = {
  session: boolean;
  model: string;
  backup_model?: string | null;
  live_model: boolean;
  customers: { ref: string; name: string; tier: string }[];
  presets: { title: string; customer: string; turns: string[] }[];
  products: Product[];
};

export type Product = { sku: string; name: string; category: string; price: string };

export type Order = {
  order_number: string;
  customer: string;
  tier: string;
  status: string;
  placed_at: string;
  total: string;
  items: string[];
  chaos: string | null;
  payment_status: string;
  refund_status: string;
  test_order: boolean;
};

export type Refund = {
  quote_id: string;
  number: string;
  order_number: string;
  reason: string;
  status: string;
  amount: string;
  executed: string;
  transaction_state: string | null;
  attempts: number;
  reconciliation: string | null;
  provider_reference: string | null;
  requested_at: string;
};

export type Quote = {
  order_number: string;
  reason: string;
  refund_method: string;
  amount: string;
  lines: { line_number: number; name: string; quantity: number; amount: string }[];
  shipping_refund: string;
  pickup_fee: string;
  restocking_fee: string;
  decision: string;
  reasons: string[];
  citations: string[];
  conditions: string[];
  requires_cancellation: boolean;
};

export type Clause = { id: string; heading: string; content: string };

export type Approval = {
  quote_id: string;
  number: string;
  amount: string;
  expires_at: string;
  quote: Quote;
  clauses: Clause[];
  security_flags: string[];
};

export type Claim = {
  claim_id: string;
  order_number: string;
  item: string;
  claimed_quantity: number;
  description: string;
  evidence: { type: string; description: string }[];
};

export type Case = {
  case_id: string;
  number: string;
  state: string;
  priority: string;
  category: string;
  escalation_reason: string | null;
  opened_at: string;
};

export type Dashboard = {
  role: Role;
  senior: boolean;
  business_date: string;
  chaos_enabled: boolean;
  expires_at: string | null;
  customer?: string;
  orders: Order[];
  refunds: Refund[];
  claims: Claim[];
  cases: Case[];
  approvals?: Approval[];
  security_events?: { type: string; severity: string; source: string; detected_at: string }[];
  audit?: { sequence: number; type: string; actor: string; entity: string; hash: string }[];
  integrity?: Record<string, unknown[]>;
};

export type Trace = {
  number: string;
  state: string;
  messages: { author: string; body: string; at: string }[];
  approvals: { refund: string; event: string; actor: string; reason: string | null; at: string }[];
  turns: {
    turn: number;
    status: string;
    model: string;
    model_calls: number;
    tokens: number;
    prompt_tokens: number;
    completion_tokens: number;
    cost_usd: string | null;
    latency_ms: number | null;
    steps: unknown[];
    tools: {
      name: string;
      status: string;
      latency_ms: number | null;
      arguments: unknown;
      result: unknown;
    }[];
  }[];
  money: {
    refund: string;
    event: string;
    from: string | null;
    to: string | null;
    attempt: number | null;
    status_code: number | null;
    error: string | null;
    at: string;
  }[];
};

export type ChatReply = {
  quote: Quote | null;
  reply: string;
  case_id: string;
  case_state: string;
  decision: string | null;
  quote_id: string | null;
  amount: string | null;
  citations: string[];
};

export type ConversationTurn = { message: string; at: string; reply: ChatReply | null };

export type NewOrder = {
  items: { sku: string; quantity: number }[];
  delivery: "NOT_DISPATCHED" | "IN_TRANSIT" | "DELAYED" | "DELIVERED";
  delivered_days_ago: number;
  payment_method: string;
  note: string;
};

export type OrderPreview = {
  lines: { name: string; quantity: number; amount: string }[];
  shipping: string;
  tax: string;
  total: string;
  placed_on: string;
  delivered_on: string | null;
};

export type OrderRefund = {
  quote_id: string;
  case_id: string | null;
  number: string;
  reason: string;
  status: string;
  amount: string;
  executed: string;
  approval_status: string | null;
  transaction_state: string | null;
  attempts: number;
  reconciliation: string | null;
  provider_reference: string | null;
  provider_payments: number;
  citations: string[];
};

export type OrderDetail = {
  order_number: string;
  test_order: boolean;
  status: string;
  placed_at: string;
  customer: { ref: string; name: string; tier: string };
  total: string;
  shipping: string;
  payment: { method: string; status: string; amount: string; refunded: string } | null;
  chaos: string | null;
  items: {
    line_number: number;
    name: string;
    quantity: number;
    line_total: string;
    refunded_quantity: number;
    cancelled_quantity: number;
  }[];
  shipments: {
    number: number;
    status: string;
    carrier: string;
    tracking_number: string;
    promised_on: string | null;
    delivered_at: string | null;
    events: { status: string; at: string; place: string | null }[];
  }[];
  refunds: OrderRefund[];
  note: string;
};

export type Eligibility = {
  decision: string;
  amount: string;
  lines: { line_number: number; name: string; quantity: number; amount: string }[];
  shipping_refund: string;
  pickup_fee: string;
  restocking_fee: string;
  reasons: string[];
  conditions: string[];
  missing: string[];
  citations: string[];
  clauses: Clause[];
};

export type Metrics = {
  turns: number;
  tickets: number;
  p50_ms: number | null;
  p95_ms: number | null;
  prompt_tokens: number;
  completion_tokens: number;
  tokens_per_ticket: number | null;
  cost_usd: string;
  cost_usd_per_ticket: string | null;
  unpriced_turns: number;
  models: Record<string, number>;
  prices: { source: string; as_of: string; usd_per_million: Record<string, [string, string]> };
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export function errorMessage(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "message" in detail) {
    return String((detail as { message: unknown }).message);
  }
  if (Array.isArray(detail)) return "That input was not accepted.";
  return `The request failed (${status}).`;
}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch(path, {
    method,
    cache: "no-store",
    headers: { "Content-Type": "application/json", "X-OpsLedger": "1" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, errorMessage(response.status, data));
  return data as T;
}

export function rupees(amount: string | number): string {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" }).format(
    Number(amount),
  );
}
