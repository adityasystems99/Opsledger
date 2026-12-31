// Order filtering for the records table. The rows are the API's; nothing is invented here.

import type { Order } from "./api";

export type OrderFilters = { query: string; status: string; payment: string; refund: string };

export const NO_FILTERS: OrderFilters = { query: "", status: "", payment: "", refund: "" };

/** Every word of the query must appear somewhere in the values. */
export function matches(query: string, ...values: (string | null | undefined)[]): boolean {
  const text = values.filter(Boolean).join(" ").toLowerCase();
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => text.includes(word));
}

export function filterOrders(orders: Order[], filters: OrderFilters): Order[] {
  return orders.filter(
    (order) =>
      (!filters.status || order.status === filters.status) &&
      (!filters.payment || order.payment_status === filters.payment) &&
      (!filters.refund || order.refund_status === filters.refund) &&
      matches(filters.query, order.order_number, order.customer, order.items.join(" ")),
  );
}

/** The values present in the data, for a filter's choices. */
export function choices<T>(rows: T[], pick: (row: T) => string): string[] {
  return [...new Set(rows.map(pick))].sort();
}

export function isFiltered(filters: OrderFilters): boolean {
  return Object.values(filters).some((value) => value.trim() !== "");
}
