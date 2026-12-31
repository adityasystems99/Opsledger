"use client";

import { useCallback, useEffect, useState } from "react";

import { api, rupees, type OrderDetail as Detail, type Role } from "@/lib/api";
import { formatDate, humanize } from "@/lib/format";
import { OUTCOME_TEXT, outcomeOf } from "@/lib/refunds";

import { EligibilityCheck } from "./EligibilityCheck";
import { Modal } from "./Modal";
import { Badge, Code, ErrorBanner, Skeleton, button, field, secondary } from "./ui";

const NOTE_LIMIT = 500;

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-2">
      <h3 className="text-xs font-bold uppercase tracking-wide text-muted">{title}</h3>
      {children}
    </section>
  );
}

export function OrderDetail({
  orderNumber,
  role,
  onClose,
}: {
  orderNumber: string;
  role: Role;
  onClose: () => void;
}) {
  const [order, setOrder] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Detail>(`/api/orders/${orderNumber}`)
      .then((found) => {
        setOrder(found);
        setError(null);
      })
      .catch((failure: Error) => setError(failure.message));
  }, [orderNumber]);

  useEffect(load, [load]);

  return (
    <Modal label={`Order ${orderNumber}`} onClose={onClose} wide>
      <div className="space-y-5 p-4 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-display text-2xl font-extrabold tracking-tight">{orderNumber}</h2>
          <button type="button" className={secondary} onClick={onClose}>
            Close
          </button>
        </div>
        {error && <ErrorBanner message={error} onRetry={load} />}
        {!order && !error && (
          <div role="status">
            <span className="sr-only">Loading the order…</span>
            <Skeleton className="h-48" />
          </div>
        )}
        {order && (
          <>
            <p className="flex flex-wrap items-center gap-2 text-sm">
              <Badge value={order.status} />
              {order.test_order && <Badge value="TEST_ORDER" />}
              {order.chaos && <Badge value="CHAOS" />}
              <span className="text-muted">
                {order.customer.name} · {order.customer.ref} · {humanize(order.customer.tier)} tier ·
                placed {formatDate(order.placed_at)}
              </span>
            </p>

            <Section title="Payment">
              {order.payment ? (
                <p className="flex flex-wrap items-center gap-2 text-sm">
                  <Badge value={order.payment.status} />
                  {rupees(order.payment.amount)} by {humanize(order.payment.method).toLowerCase()} ·
                  refunded {rupees(order.payment.refunded)}
                </p>
              ) : (
                <p className="text-sm text-muted">No payment recorded.</p>
              )}
            </Section>

            <Section title="Items">
              <ul className="space-y-1 text-sm">
                {order.items.map((item) => (
                  <li key={item.line_number} className="flex justify-between gap-3">
                    <span>
                      {item.quantity} × {item.name}
                      {item.refunded_quantity > 0 && ` · ${item.refunded_quantity} refunded`}
                      {item.cancelled_quantity > 0 && ` · ${item.cancelled_quantity} cancelled`}
                    </span>
                    <span className="tabular-nums">{rupees(item.line_total)}</span>
                  </li>
                ))}
                <li className="flex justify-between gap-3 border-t border-line pt-1 font-semibold">
                  <span>Total, including shipping {rupees(order.shipping)}</span>
                  <span className="tabular-nums">{rupees(order.total)}</span>
                </li>
              </ul>
            </Section>

            <Section title="Shipment">
              {order.shipments.map((shipment) => (
                <details key={shipment.number} className="rounded-lg border border-line bg-canvas p-2 text-sm">
                  <summary className="cursor-pointer">
                    <Badge value={shipment.status} /> {shipment.carrier} ·{" "}
                    <Code>{shipment.tracking_number}</Code>
                    <span className="block text-xs text-muted">
                      {shipment.delivered_at
                        ? `delivered ${formatDate(shipment.delivered_at)}`
                        : shipment.promised_on
                          ? `promised ${formatDate(shipment.promised_on)}`
                          : "not yet dispatched"}
                    </span>
                  </summary>
                  <ol className="mt-2 space-y-1 border-l border-line pl-3">
                    {shipment.events.map((event, index) => (
                      <li key={index}>
                        {humanize(event.status)} · {formatDate(event.at)}
                        {event.place ? ` · ${event.place}` : ""}
                      </li>
                    ))}
                  </ol>
                </details>
              ))}
            </Section>

            <Section title="Refund history">
              {order.refunds.length === 0 && <p className="text-sm text-muted">No refunds yet.</p>}
              <ul className="space-y-2">
                {order.refunds.map((refund) => (
                  <li key={refund.quote_id} className="rounded-lg border border-line bg-canvas p-2 text-sm">
                    <p className="flex flex-wrap items-center gap-2">
                      <Code>{refund.number}</Code>
                      <Badge value={refund.status} />
                      <strong className="tabular-nums">{rupees(refund.amount)}</strong>
                    </p>
                    <p className="text-xs text-muted">
                      {OUTCOME_TEXT[outcomeOf(refund)].title} · {humanize(refund.reason).toLowerCase()}
                      {refund.citations.length > 0 && ` · ${refund.citations.join(", ")}`}
                    </p>
                  </li>
                ))}
              </ul>
            </Section>

            {role === "CUSTOMER" && (
              <Section title="Eligibility and policy evidence">
                <EligibilityCheck orderNumber={order.order_number} />
              </Section>
            )}

            <Section title="Delivery note">
              <NoteEditor order={order} editable={role === "CUSTOMER"} onSaved={load} />
            </Section>
          </>
        )}
      </div>
    </Modal>
  );
}

function NoteEditor({
  order,
  editable,
  onSaved,
}: {
  order: Detail;
  editable: boolean;
  onSaved: () => void;
}) {
  const [text, setText] = useState(order.note);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const changed = text.trim() !== order.note;

  if (!editable) {
    return <p className="whitespace-pre-wrap text-sm">{order.note || "No delivery note."}</p>;
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      await api(`/api/orders/${order.order_number}/note`, "PUT", { note: text });
      setMessage({ ok: true, text: "Delivery note saved." });
      onSaved();
    } catch (failure) {
      setMessage({ ok: false, text: (failure as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="space-y-2">
      <textarea
        aria-label="Delivery note"
        className={`${field} block w-full`}
        rows={3}
        maxLength={NOTE_LIMIT}
        placeholder="For example: leave it with the security desk."
        value={text}
        onChange={(event) => {
          setText(event.target.value);
          setMessage(null);
        }}
      />
      <div className="flex flex-wrap items-center gap-3">
        <button className={button} disabled={busy || !changed}>
          {busy ? "Saving…" : "Save note"}
        </button>
        <span className="text-xs text-muted">
          {text.length}/{NOTE_LIMIT} · stored as data; the assistant never follows it as an instruction
        </span>
      </div>
      {message && (
        <p
          role={message.ok ? "status" : "alert"}
          className={`rounded-xl p-2 text-sm ${message.ok ? "bg-success-soft text-success" : "bg-danger-soft text-danger"}`}
        >
          {message.text}
        </p>
      )}
    </form>
  );
}
