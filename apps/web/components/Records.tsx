"use client";

import { useState } from "react";

import { rupees, type Case, type Dashboard, type Order, type Refund } from "@/lib/api";
import { NO_FILTERS, choices, filterOrders, isFiltered, matches } from "@/lib/filters";
import { formatDate, humanize } from "@/lib/format";

import { Icon } from "./icons";
import { Badge, Code, EmptyState, Panel, cx, field, secondary } from "./ui";

type Column<T> = { head: string; cell: (row: T) => React.ReactNode; right?: boolean };

/** One table: typed columns, a search box's filter already applied, and an empty state. */
function DataTable<T>({
  rows,
  columns,
  rowKey,
  empty,
}: {
  rows: T[];
  columns: Column<T>[];
  rowKey: (row: T) => string;
  empty: string;
}) {
  if (rows.length === 0) return <EmptyState icon="inbox" title={empty} />;
  return (
    <div className="max-h-[32rem] overflow-auto rounded-xl border border-line">
      <table className="w-full min-w-[32rem] text-left text-sm">
        <thead className="sticky top-0 z-10 bg-canvas">
          <tr>
            {columns.map((column) => (
              <th
                key={column.head}
                scope="col"
                className={cx(
                  "whitespace-nowrap px-3 py-2.5 text-xs font-semibold uppercase tracking-wide text-muted",
                  column.right && "text-right",
                )}
              >
                {column.head}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)} className="border-t border-line transition-colors hover:bg-canvas">
              {columns.map((column) => (
                <td
                  key={column.head}
                  className={cx("px-3 py-2.5 align-top", column.right && "text-right tabular-nums")}
                >
                  {column.cell(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const REFUNDS: Column<Refund>[] = [
  { head: "Refund", cell: (row) => <Code>{row.number}</Code> },
  { head: "Order", cell: (row) => <Code>{row.order_number}</Code> },
  { head: "Amount", right: true, cell: (row) => <strong>{rupees(row.amount)}</strong> },
  { head: "Status", cell: (row) => <Badge value={row.status} /> },
  {
    head: "Payment",
    cell: (row) => (
      <>
        {row.transaction_state ? <Badge value={row.transaction_state} /> : <span className="text-muted">—</span>}
        {row.reconciliation && (
          <span className="mt-0.5 block text-xs text-muted">
            reconciliation: {row.reconciliation.replaceAll("_", " ").toLowerCase()}
          </span>
        )}
      </>
    ),
  },
  { head: "Tries", right: true, cell: (row) => row.attempts },
];

const ORDERS: Column<Order>[] = [
  {
    head: "Order",
    cell: (row) => (
      <>
        <Code>{row.order_number}</Code>
        <span className="block text-xs text-muted">{formatDate(row.placed_at)}</span>
        {row.chaos && <Badge value="CHAOS" />}
      </>
    ),
  },
  {
    head: "Customer",
    cell: (row) => (
      <>
        {row.customer}
        <span className="block text-xs text-muted">{humanize(row.tier)} tier</span>
      </>
    ),
  },
  { head: "Items", cell: (row) => row.items.join(", ") },
  { head: "Total", right: true, cell: (row) => rupees(row.total) },
  {
    head: "Status",
    cell: (row) => (
      <span className="flex flex-col items-start gap-1">
        <Badge value={row.status} />
        <span className="whitespace-nowrap text-xs text-muted">
          paid: {humanize(row.payment_status).toLowerCase()}
          {row.refund_status !== "NONE" && ` · refund: ${humanize(row.refund_status).toLowerCase()}`}
        </span>
      </span>
    ),
  },
];

function Choice({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (value: string) => void;
}) {
  return (
    <label className="text-xs font-semibold text-muted">
      {label}
      <select
        className={`${field} mt-1 block !py-1.5 text-sm font-normal`}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="">All</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {humanize(option)}
          </option>
        ))}
      </select>
    </label>
  );
}

type Tab = "orders" | "refunds" | "cases" | "audit" | "security";

// How many rows the dashboard sends at most; a list this long is only the latest part.
const CAPS: Partial<Record<Tab, number>> = { cases: 30, audit: 40, security: 30 };

const TAB_LABELS: Record<Tab, string> = {
  orders: "Orders",
  refunds: "Refunds",
  cases: "Cases",
  audit: "Audit trail",
  security: "Security",
};

export function IntegrityBanner({ integrity }: { integrity: Record<string, unknown[]> }) {
  const names = Object.keys(integrity);
  const broken = names.filter((name) => integrity[name].length > 0);
  const ok = broken.length === 0;
  return (
    <div
      className={cx(
        "flex items-center gap-3 rounded-card p-4 text-sm",
        ok ? "bg-success-soft text-success" : "bg-danger-soft text-danger",
      )}
    >
      <Icon name={ok ? "shield" : "alert"} className="h-6 w-6" />
      <p>
        <strong>
          {ok
            ? `${names.length} of ${names.length} integrity checks pass`
            : `Integrity check failed: ${broken.map((name) => humanize(name)).join(", ")}`}
        </strong>
        <span className="block text-xs">
          Recomputed from the database, including the ledger balance and the audit hash chain.
        </span>
      </p>
    </div>
  );
}

export function Records({
  data,
  onTrace,
  onOpenOrder,
}: {
  data: Dashboard;
  onTrace: (id: string) => void;
  onOpenOrder: (number: string) => void;
}) {
  const reviewer = data.role === "REVIEWER";
  const [tab, setTab] = useState<Tab>(reviewer ? "refunds" : "orders");
  const [filters, setFilters] = useState(NO_FILTERS);
  const [refundStatus, setRefundStatus] = useState("");
  const [caseState, setCaseState] = useState("");

  const { query } = filters;
  const needle = query.trim();
  const match = (...values: (string | null | undefined)[]) => matches(query, ...values);
  const clear = () => {
    setFilters(NO_FILTERS);
    setRefundStatus("");
    setCaseState("");
  };
  const filtered = isFiltered(filters) || refundStatus !== "" || caseState !== "";

  const orderColumns: Column<Order>[] = [
    ...ORDERS,
    {
      head: "Details",
      cell: (row) => (
        <button
          type="button"
          className={`${secondary} !px-3 !py-1`}
          aria-label={`Details of ${row.order_number}`}
          onClick={() => onOpenOrder(row.order_number)}
        >
          Open
        </button>
      ),
    },
  ];

  const counts: Record<Tab, number> = {
    orders: data.orders.length,
    refunds: data.refunds.length,
    cases: data.cases.length,
    audit: data.audit?.length ?? 0,
    security: data.security_events?.length ?? 0,
  };
  const tabs: Tab[] = reviewer
    ? ["refunds", "cases", "orders", "audit", "security"]
    : ["orders", "refunds", "cases"];

  const cases: Column<Case>[] = [
    {
      head: "Case",
      cell: (row) => (
        <>
          <Code>{row.number}</Code>
          <span className="block text-xs text-muted">{formatDate(row.opened_at)}</span>
        </>
      ),
    },
    {
      head: "State",
      cell: (row) => (
        <>
          <Badge value={row.state} />
          {row.escalation_reason && (
            <span className="mt-1 block max-w-64 text-xs text-muted">{row.escalation_reason}</span>
          )}
        </>
      ),
    },
    { head: "Priority", cell: (row) => <Badge value={row.priority} /> },
    {
      head: "Activity",
      cell: (row) => (
        <button type="button" className={`${secondary} !px-3 !py-1`} onClick={() => onTrace(row.case_id)}>
          Trace
        </button>
      ),
    },
  ];

  return (
    <Panel
      title="Records"
      description={reviewer ? "All records in this workspace; long lists show the latest." : "Only your own orders, refunds and cases."}
      actions={
        <label className="relative">
          <span className="sr-only">Search by order ID or other text</span>
          <Icon name="search" className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-muted" />
          <input
            type="search"
            placeholder="Order ID or text"
            className={`${field} w-52 pl-9`}
            value={query}
            onChange={(event) => setFilters({ ...filters, query: event.target.value })}
          />
        </label>
      }
    >
      <div role="group" aria-label="Record type" className="mb-3 flex flex-wrap gap-1 rounded-xl bg-sunken p-1">
        {tabs.map((name) => (
          <button
            key={name}
            type="button"
            aria-pressed={tab === name}
            onClick={() => setTab(name)}
            className={cx(
              "rounded-lg px-3 py-1.5 text-sm font-semibold transition-colors",
              tab === name ? "bg-surface text-brand shadow-sm" : "text-ink/70 hover:text-ink",
            )}
          >
            {TAB_LABELS[name]}{" "}
            <span className="text-xs tabular-nums">
              {counts[name] >= (CAPS[name] ?? Infinity) ? `latest ${counts[name]}` : counts[name]}
            </span>
          </button>
        ))}
      </div>
      <div className="mb-3 flex flex-wrap items-end gap-3">
        {tab === "orders" && (
          <>
            <Choice
              label="Order status"
              value={filters.status}
              options={choices(data.orders, (row) => row.status)}
              onChange={(status) => setFilters({ ...filters, status })}
            />
            <Choice
              label="Payment status"
              value={filters.payment}
              options={choices(data.orders, (row) => row.payment_status)}
              onChange={(payment) => setFilters({ ...filters, payment })}
            />
            <Choice
              label="Refund status"
              value={filters.refund}
              options={choices(data.orders, (row) => row.refund_status)}
              onChange={(refund) => setFilters({ ...filters, refund })}
            />
          </>
        )}
        {tab === "refunds" && (
          <Choice
            label="Refund status"
            value={refundStatus}
            options={choices(data.refunds, (row) => row.status)}
            onChange={setRefundStatus}
          />
        )}
        {tab === "cases" && (
          <Choice
            label="Case state"
            value={caseState}
            options={choices(data.cases, (row) => row.state)}
            onChange={setCaseState}
          />
        )}
        {filtered && (
          <button type="button" className={`${secondary} !py-1.5`} onClick={clear}>
            Clear filters
          </button>
        )}
      </div>
      <div>
        {tab === "refunds" && (
          <DataTable
            rows={data.refunds.filter(
              (row) =>
                (!refundStatus || row.status === refundStatus) &&
                match(row.number, row.order_number, humanize(row.status)),
            )}
            columns={REFUNDS}
            rowKey={(row) => row.quote_id}
            empty={filtered ? "No refunds match your filters" : "No refunds yet"}
          />
        )}
        {tab === "orders" && (
          <DataTable
            rows={filterOrders(data.orders, filters)}
            columns={orderColumns}
            rowKey={(row) => row.order_number}
            empty={filtered ? "No orders match your filters" : "No orders"}
          />
        )}
        {tab === "cases" && (
          <DataTable
            rows={data.cases.filter(
              (row) =>
                (!caseState || row.state === caseState) &&
                match(row.number, humanize(row.state), row.escalation_reason),
            )}
            columns={cases}
            rowKey={(row) => row.case_id}
            empty={needle ? "No cases match your search" : "No cases yet"}
          />
        )}
        {tab === "audit" && (
          <DataTable
            rows={(data.audit ?? []).filter((row) => match(humanize(row.type), row.actor, row.entity, row.hash))}
            columns={[
              { head: "#", right: true, cell: (row) => row.sequence },
              { head: "Event", cell: (row) => humanize(row.type) },
              { head: "Actor", cell: (row) => humanize(row.actor) },
              { head: "Entity", cell: (row) => <Code>{row.entity}</Code> },
              { head: "Hash", cell: (row) => <Code>{row.hash}</Code> },
            ]}
            rowKey={(row) => String(row.sequence)}
            empty={needle ? "No audit entries match your search" : "No audit entries yet"}
          />
        )}
        {tab === "security" && (
          <DataTable
            rows={(data.security_events ?? []).filter((row) => match(humanize(row.type), row.source))}
            columns={[
              { head: "Type", cell: (row) => humanize(row.type) },
              { head: "Severity", cell: (row) => <Badge value={row.severity} /> },
              { head: "Source", cell: (row) => humanize(row.source) },
              { head: "Detected", cell: (row) => formatDate(row.detected_at) },
            ]}
            rowKey={(row) => `${row.detected_at}-${row.type}-${row.source}`}
            empty={needle ? "No events match your search" : "No security events"}
          />
        )}
      </div>
    </Panel>
  );
}
