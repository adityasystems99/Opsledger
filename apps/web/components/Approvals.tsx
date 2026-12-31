"use client";

import { useEffect, useRef, useState } from "react";

import { api, rupees, type Approval } from "@/lib/api";
import { humanize } from "@/lib/format";

import { Breakdown } from "./Breakdown";
import { Badge, Code, EmptyState, Panel, button, field, secondary, unwrap } from "./ui";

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
  const dialog = useRef<HTMLDialogElement>(null);
  const reasonInput = useRef<HTMLInputElement>(null);
  const opener = useRef<HTMLButtonElement | null>(null);

  // A modal dialog keeps the keyboard inside it and closes on Escape.
  const shown = open?.quote_id;
  useEffect(() => {
    if (!shown) {
      // Give the keyboard back to the button that opened the dialog, if it is still there.
      if (opener.current?.isConnected) opener.current.focus();
      opener.current = null;
      return;
    }
    if (!dialog.current || dialog.current.open) return;
    dialog.current.showModal();
    reasonInput.current?.focus();
  }, [shown]);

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
    <Panel
      title={`Approval queue (${items.length})`}
      description="Money moves only after a person approves the exact quote."
      className={items.length > 0 ? "ring-2 ring-brand/30" : undefined}
    >
      {items.length === 0 && (
        <EmptyState icon="inbox" title="Nothing is waiting">
          Quotes appear here when a customer asks for a refund they are eligible for.
        </EmptyState>
      )}
      <ul className="space-y-2">
        {items.map((item) => (
          <li
            key={item.quote_id}
            className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-canvas p-3"
          >
            <div className="min-w-0 flex-1">
              <p className="flex flex-wrap items-center gap-2 text-sm">
                <Code>{item.number}</Code>
                <span className="text-muted">on {item.quote.order_number}</span>
                {item.security_flags.map((flag) => (
                  <Badge key={flag} value={`HIGH ${flag}`} />
                ))}
              </p>
              <p className="font-display text-xl font-extrabold tabular-nums">{rupees(item.amount)}</p>
            </div>
            <button
              type="button"
              className={button}
              onClick={(event) => {
                opener.current = event.currentTarget;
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
        <dialog
          ref={dialog}
          role="dialog"
          aria-label={`Review ${open.number}`}
          onCancel={(event) => {
            event.preventDefault();
            if (!busy) onOpen(null);
          }}
          // A browser may close the dialog on a second Escape even so.
          onClose={() => {
            if (busy) dialog.current?.showModal();
            else onOpen(null);
          }}
          className="rise m-auto max-h-[calc(100dvh-2rem)] w-[min(42rem,calc(100vw-2rem))] overflow-y-auto rounded-card border border-line bg-surface p-0 text-ink shadow-pop"
        >
          <div className="space-y-4 p-5 sm:p-6">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-muted">
                {open.number} · {open.quote.order_number}
              </p>
              <h3 className="font-display text-2xl font-extrabold tracking-tight">
                Refund {rupees(open.amount)}
              </h3>
              <p className="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted">
                <Badge value={open.quote.decision} />
                {humanize(open.quote.reason)} · to {humanize(open.quote.refund_method).toLowerCase()}
                {open.quote.requires_cancellation && " · cancels the shipment first"}
              </p>
            </div>
            <Breakdown quote={open.quote} />
            {[...open.quote.reasons, ...open.quote.conditions].map((text) => (
              <p key={text} className="text-sm text-muted">
                {text}
              </p>
            ))}
            <div className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wide text-muted">Cited clauses</p>
              {open.clauses.map((clause) => (
                <details key={clause.id} className="rounded-lg border border-line bg-canvas p-2 text-sm">
                  <summary className="cursor-pointer font-semibold">
                    <Code>{clause.id}</Code> {clause.heading}
                  </summary>
                  <p className="mt-1 whitespace-pre-line text-muted">{unwrap(clause.content)}</p>
                </details>
              ))}
            </div>
            <label className="block text-sm font-semibold">
              Reason for your decision (recorded in the audit trail)
              <input
                ref={reasonInput}
                className={`${field} mt-1 w-full font-normal`}
                maxLength={500}
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
            </label>
            {error && (
              <p role="alert" className="rounded-xl bg-danger-soft p-3 text-sm text-danger">
                {error}
              </p>
            )}
            <div className="sticky bottom-0 -mx-5 -mb-5 flex flex-wrap justify-end gap-2 border-t border-line bg-surface px-5 py-3 sm:-mx-6 sm:-mb-6 sm:px-6">
              <button type="button" className={secondary} disabled={busy} onClick={() => onOpen(null)}>
                Close
              </button>
              <button
                type="button"
                className={secondary}
                disabled={busy || !reason.trim()}
                onClick={() => decide(false)}
              >
                Reject
              </button>
              <button
                type="button"
                className={button}
                disabled={busy || !reason.trim()}
                onClick={() => decide(true)}
              >
                {busy ? "Executing…" : "Approve and execute"}
              </button>
            </div>
          </div>
        </dialog>
      )}
    </Panel>
  );
}
