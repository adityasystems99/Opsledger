"use client";

import { useState } from "react";

import { api, rupees, type NewOrder, type OrderPreview, type Product } from "@/lib/api";
import { formatDate, humanize } from "@/lib/format";

import { button, field, quiet, secondary } from "./ui";

const DELIVERY = ["DELIVERED", "NOT_DISPATCHED", "IN_TRANSIT", "DELAYED"] as const;
const PAYMENT = ["CARD", "UPI", "NETBANKING", "WALLET", "CASH_ON_DELIVERY"];

/** Preview first, then an explicit confirmation. The request key is made with the preview,
    so pressing Confirm again after a lost reply cannot create a second order. */
export function NewOrderForm({
  products,
  onCreated,
}: {
  products: Product[];
  onCreated: (orderNumber: string, created: boolean) => void;
}) {
  const [order, setOrder] = useState<NewOrder>({
    items: [{ sku: products[0]?.sku ?? "", quantity: 1 }],
    delivery: "DELIVERED",
    delivered_days_ago: 3,
    payment_method: "CARD",
    note: "",
  });
  const [preview, setPreview] = useState<{ shown: OrderPreview; key: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const change = (next: Partial<NewOrder>) => {
    setOrder((current) => ({ ...current, ...next }));
    setPreview(null); // a changed order needs a new preview
    setError(null);
  };
  const setItem = (index: number, next: Partial<NewOrder["items"][number]>) =>
    change({ items: order.items.map((item, i) => (i === index ? { ...item, ...next } : item)) });

  const repeated = new Set(order.items.map((item) => item.sku)).size < order.items.length;
  const days = order.delivered_days_ago;
  const problem = repeated
    ? "List each product once and raise its quantity instead."
    : order.items.some((item) => !(item.quantity >= 1 && item.quantity <= 5))
      ? "Each quantity must be from 1 to 5."
      : !(Number.isInteger(days) && days >= 0 && days <= 60)
        ? "Days since delivery must be from 0 to 60."
        : null;

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      className="space-y-3 text-sm"
      onSubmit={(event) => {
        event.preventDefault();
        if (problem) return;
        void run(async () => {
          const shown = await api<OrderPreview>("/api/test-orders/preview", "POST", order);
          setPreview({ shown, key: crypto.randomUUID() });
        });
      }}
    >
      {order.items.map((item, index) => (
        <div key={index} className="flex flex-wrap items-end gap-2">
          <label className="min-w-0 flex-1 font-semibold">
            Product {order.items.length > 1 ? index + 1 : ""}
            <select
              className={`${field} mt-1 block w-full font-normal`}
              value={item.sku}
              onChange={(event) => setItem(index, { sku: event.target.value })}
            >
              {products.map((product) => (
                <option key={product.sku} value={product.sku}>
                  {product.name} · {rupees(product.price)}
                </option>
              ))}
            </select>
          </label>
          <label className="font-semibold">
            Quantity
            <input
              type="number"
              min={1}
              max={5}
              required
              className={`${field} mt-1 block w-20 font-normal`}
              value={item.quantity}
              onChange={(event) => setItem(index, { quantity: Number(event.target.value) })}
            />
          </label>
          {order.items.length > 1 && (
            <button
              type="button"
              className={quiet}
              onClick={() => change({ items: order.items.filter((_, i) => i !== index) })}
            >
              Remove
            </button>
          )}
        </div>
      ))}
      {order.items.length < 3 && (
        <button
          type="button"
          className={quiet}
          onClick={() => {
            const unused = products.find((p) => !order.items.some((item) => item.sku === p.sku));
            if (unused) change({ items: [...order.items, { sku: unused.sku, quantity: 1 }] });
          }}
        >
          + Add another product
        </button>
      )}

      <div className="flex flex-wrap gap-3">
        <label className="font-semibold">
          Delivery
          <select
            className={`${field} mt-1 block font-normal`}
            value={order.delivery}
            onChange={(event) => change({ delivery: event.target.value as NewOrder["delivery"] })}
          >
            {DELIVERY.map((value) => (
              <option key={value} value={value}>
                {humanize(value)}
              </option>
            ))}
          </select>
        </label>
        {order.delivery === "DELIVERED" && (
          <label className="font-semibold">
            Days since delivery
            <input
              type="number"
              min={0}
              max={60}
              required
              className={`${field} mt-1 block w-24 font-normal`}
              value={order.delivered_days_ago}
              onChange={(event) => change({ delivered_days_ago: Number(event.target.value) })}
            />
          </label>
        )}
        <label className="font-semibold">
          Paid by
          <select
            className={`${field} mt-1 block font-normal`}
            value={order.payment_method}
            onChange={(event) => change({ payment_method: event.target.value })}
          >
            {PAYMENT.map((value) => (
              <option key={value} value={value}>
                {humanize(value)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label className="block font-semibold">
        Delivery note <span className="font-normal text-muted">(optional)</span>
        <textarea
          className={`${field} mt-1 block w-full font-normal`}
          rows={2}
          maxLength={500}
          value={order.note}
          onChange={(event) => change({ note: event.target.value })}
        />
      </label>

      {(problem || error) && (
        <p role="alert" className="rounded-xl bg-danger-soft p-3 text-danger">
          {problem ?? error}
        </p>
      )}
      {!preview && (
        <button className={secondary} disabled={busy || !!problem}>
          {busy ? "Pricing…" : "Preview order"}
        </button>
      )}
      {preview && (
        <div className="space-y-2 rounded-xl border border-brand-line bg-brand-soft p-3">
          <p className="font-semibold">
            Nothing is saved yet. Placed {formatDate(preview.shown.placed_on)}
            {preview.shown.delivered_on && `, delivered ${formatDate(preview.shown.delivered_on)}`}.
          </p>
          <ul>
            {preview.shown.lines.map((line) => (
              <li key={line.name} className="flex justify-between gap-3">
                <span>
                  {line.quantity} × {line.name}
                </span>
                <span className="tabular-nums">{rupees(line.amount)}</span>
              </li>
            ))}
            <li className="flex justify-between gap-3">
              <span>Shipping (line amounts include GST)</span>
              <span className="tabular-nums">{rupees(preview.shown.shipping)}</span>
            </li>
            <li className="flex justify-between gap-3 border-t border-brand-line pt-1 font-bold">
              <span>Total</span>
              <span className="tabular-nums">{rupees(preview.shown.total)}</span>
            </li>
          </ul>
          <button
            type="button"
            className={button}
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const done = await api<{ order_number: string; created: boolean }>(
                  "/api/test-orders",
                  "POST",
                  { ...order, request_key: preview.key },
                );
                onCreated(done.order_number, done.created);
              })
            }
          >
            {busy ? "Saving…" : "Confirm and save order"}
          </button>
        </div>
      )}
    </form>
  );
}
