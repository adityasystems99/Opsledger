"use client";

import { useState } from "react";

import { api, rupees, type Approval } from "@/lib/api";

import { Badge, Panel, button, field, secondary } from "./ui";

type Outcome = { status: string; reason?: string | null };

export function Approvals({
  items,
  openId,
  onOpen,
  onChange,
}: {
  items: Approval[];
  openId: string | null;
  onOpen: (quoteId: string | null) => void;
  onChange: (message: string) => void;
}) {
  const open = items.find((item) => item.quote_id === openId) ?? null;
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function decide(approve: boolean) {
    if (!open) return;
    setBusy(true);
    setError(null);
    try {
      const outcome = await api<Outcome>(`/api/approvals/${open.quote_id}`, "POST", {
        approve,
        reason: reason.trim(),
      });
      onOpen(null);
      setReason("");
      const note = outcome.reason ? ` (${outcome.reason})` : "";
      onChange(`${open.number}: ${outcome.status.replaceAll("_", " ")}${note}`);
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title={`Approval queue (${items.length})`}>
      {items.length === 0 && <p className="text-sm text-slate-500">Nothing is waiting.</p>}
      <ul className="space-y-2">
        {items.map((item) => (
          <li key={item.quote_id} className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm">
              {item.number} · {item.quote.order_number} · <strong>{rupees(item.amount)}</strong>{" "}
              {item.security_flags.map((flag) => (
                <Badge key={flag} value={`HIGH ${flag}`} />
              ))}
            </span>
            <button
              className={button}
              onClick={() => {
                onOpen(item.quote_id);
                setReason("");
                setError(null);
              }}
            >
              Review
            </button>
          </li>
        ))}
      </ul>

      {open && (
        <div className="fixed inset-0 z-10 flex items-center justify-center bg-black/50 p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-label={`Review ${open.number}`}
            className="max-h-full w-full max-w-2xl space-y-3 overflow-y-auto rounded-lg bg-white p-5"
          >
            <h3 className="text-lg font-semibold">
              {open.number}: refund {rupees(open.amount)} on {open.quote.order_number}
            </h3>
            <p className="text-sm">
              <Badge value={open.quote.decision} /> {open.quote.reason.replaceAll("_", " ")} to{" "}
              {open.quote.refund_method.replaceAll("_", " ")}
              {open.quote.requires_cancellation && " · cancels the shipment first"}
            </p>
            <table className="w-full text-sm">
              <tbody>
                {open.quote.lines.map((line) => (
                  <tr key={line.line_number} className="border-b">
                    <td>
                      {line.quantity} x {line.name}
                    </td>
                    <td className="text-right">{rupees(line.amount)}</td>
                  </tr>
                ))}
                {(
                  [
                    ["Shipping refunded", open.quote.shipping_refund, ""],
                    ["Pickup fee", open.quote.pickup_fee, "-"],
                    ["Restocking fee", open.quote.restocking_fee, "-"],
                  ] as const
                )
                  .filter(([, amount]) => Number(amount) !== 0)
                  .map(([label, amount, sign]) => (
                    <tr key={label} className="border-b">
                      <td>{label}</td>
                      <td className="text-right">
                        {sign}
                        {rupees(amount)}
                      </td>
                    </tr>
                  ))}
                <tr className="font-semibold">
                  <td>Total (computed by the rules engine)</td>
                  <td className="text-right">{rupees(open.amount)}</td>
                </tr>
              </tbody>
            </table>
            {[...open.quote.reasons, ...open.quote.conditions].map((text) => (
              <p key={text} className="text-sm text-slate-600">
                {text}
              </p>
            ))}
            <div className="space-y-1">
              {open.clauses.map((clause) => (
                <details key={clause.id} className="text-sm">
                  <summary>
                    <code>{clause.id}</code> {clause.heading}
                  </summary>
                  <p className="mt-1 whitespace-pre-wrap text-slate-600">{clause.content}</p>
                </details>
              ))}
            </div>
            <label className="block text-sm">
              Reason for your decision (recorded in the audit trail)
              <input
                className={`${field} mt-1 w-full`}
                maxLength={500}
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
            </label>
            {error && (
              <p role="alert" className="rounded-md bg-rose-100 p-2 text-sm text-rose-900">
                {error}
              </p>
            )}
            <div className="flex justify-end gap-2">
              <button className={secondary} disabled={busy} onClick={() => onOpen(null)}>
                Close
              </button>
              <button
                className={secondary}
                disabled={busy || !reason.trim()}
                onClick={() => decide(false)}
              >
                Reject
              </button>
              <button
                className={button}
                disabled={busy || !reason.trim()}
                onClick={() => decide(true)}
              >
                {busy ? "Executing…" : "Approve and execute"}
              </button>
            </div>
          </div>
        </div>
      )}
    </Panel>
  );
}
