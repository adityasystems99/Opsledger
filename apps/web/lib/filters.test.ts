import { describe, expect, it } from "vitest";

import type { Order } from "./api";
import { NO_FILTERS, choices, filterOrders, isFiltered, matches } from "./filters";

const order = (number: string, extra: Partial<Order> = {}): Order => ({
  order_number: number,
  customer: "Asha Nair",
  tier: "GOLD",
  status: "DELIVERED",
  placed_at: "2026-12-20T00:00:00Z",
  total: "100.00",
  items: ["1 x Electric Kettle 1.5 L"],
  chaos: null,
  payment_status: "CAPTURED",
  refund_status: "NONE",
  test_order: false,
  ...extra,
});

const ORDERS = [
  order("ORD-1033"),
  order("ORD-T-AB12", { status: "CONFIRMED", refund_status: "EXECUTED" }),
];

describe("order filters", () => {
  it("searches by order ID and item, ignoring case", () => {
    expect(filterOrders(ORDERS, { ...NO_FILTERS, query: "ord-t" })).toEqual([ORDERS[1]]);
    expect(filterOrders(ORDERS, { ...NO_FILTERS, query: "kettle 1033" })).toEqual([ORDERS[0]]);
    expect(filterOrders(ORDERS, { ...NO_FILTERS, query: "sofa" })).toEqual([]);
  });

  it("combines order, payment and refund status", () => {
    const executed = { ...NO_FILTERS, status: "CONFIRMED", refund: "EXECUTED" };
    expect(filterOrders(ORDERS, executed)).toEqual([ORDERS[1]]);
    expect(filterOrders(ORDERS, { ...executed, payment: "FAILED" })).toEqual([]);
  });

  it("offers only the values present and knows when to show Clear", () => {
    expect(choices(ORDERS, (row) => row.status)).toEqual(["CONFIRMED", "DELIVERED"]);
    expect(isFiltered(NO_FILTERS)).toBe(false);
    expect(isFiltered({ ...NO_FILTERS, refund: "NONE" })).toBe(true);
  });

  it("treats an empty query as matching anything", () => {
    expect(matches("  ", null, undefined)).toBe(true);
  });
});
