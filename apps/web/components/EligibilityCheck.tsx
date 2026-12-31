"use client";

import { useState } from "react";

import { api, rupees, type Eligibility } from "@/lib/api";
import { humanize } from "@/lib/format";

import { Badge, Code, button, field, secondary, unwrap } from "./ui";

export const REASONS = [
  "CHANGE_OF_MIND",
  "DAMAGED",
  "DEFECTIVE",
  "WRONG_ITEM",
  "NOT_RECEIVED",
  "DELAYED_DELIVERY",
  "CANCELLATION",
] as const;

/** The facts the rules can ask for before they decide. */
export type Answers = { opened?: boolean; seal_intact?: boolean };
const QUESTIONS = [
  ["opened", "Has the item been opened?"],
  ["seal_intact", "Is the seal unbroken?"],
] as const;

/** What the rules would decide for the whole order, with the clauses behind it. It reads
    only: nothing is quoted or recorded. */
export function EligibilityCheck({
  orderNumber,
  firstReason = "CHANGE_OF_MIND",
  onDecision,
}: {
  orderNumber: string;
  firstReason?: string;
  onDecision?: (reason: string, result: Eligibility | null, answers: Answers) => void;
}) {
  const [reason, setReason] = useState<string>(firstReason);
  const [answers, setAnswers] = useState<Answers>({});
  const [result, setResult] = useState<Eligibility | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function check(known: Answers) {
    setAnswers(known);
    setBusy(true);
    setError(null);
    try {
      const found = await api<Eligibility>(
        `/api/orders/${orderNumber}/eligibility-preview`,
        "POST",
        { reason, ...known },
      );
      setResult(found);
      onDecision?.(reason, found, known);
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void check(answers);
        }}
        className="flex flex-wrap items-end gap-2"
      >
        <label className="text-sm font-semibold">
          Reason
          <select
            className={`${field} mt-1 block font-normal`}
            value={reason}
            onChange={(event) => {
              setReason(event.target.value);
              setAnswers({});
              setResult(null);
              onDecision?.(event.target.value, null, {});
            }}
          >
            {REASONS.map((value) => (
              <option key={value} value={value}>
                {humanize(value)}
              </option>
            ))}
          </select>
        </label>
        <button className={button} disabled={busy}>
          {busy ? "Checking…" : "Preview decision"}
        </button>
      </form>
      {error && (
        <p role="alert" className="rounded-xl bg-danger-soft p-3 text-sm text-danger">
          {error}
        </p>
      )}
      {result && (
        <div className="space-y-2 rounded-xl border border-line bg-canvas p-3 text-sm">
          <p className="flex flex-wrap items-center gap-2">
            <Badge value={result.decision} />
            <strong className="text-base tabular-nums">{rupees(result.amount)}</strong>
            <span className="text-muted">preview only, nothing is recorded</span>
          </p>
          {result.lines.length > 0 && (
            <ul className="text-muted">
              {result.lines.map((line) => (
                <li key={line.line_number} className="flex justify-between gap-3">
                  <span>
                    {line.quantity} × {line.name}
                  </span>
                  <span className="tabular-nums">{rupees(line.amount)}</span>
                </li>
              ))}
              {Number(result.pickup_fee) > 0 && (
                <li className="flex justify-between gap-3">
                  <span>Less pickup fee</span>
                  <span className="tabular-nums">−{rupees(result.pickup_fee)}</span>
                </li>
              )}
              {Number(result.restocking_fee) > 0 && (
                <li className="flex justify-between gap-3">
                  <span>Less restocking fee</span>
                  <span className="tabular-nums">−{rupees(result.restocking_fee)}</span>
                </li>
              )}
              {Number(result.shipping_refund) > 0 && (
                <li className="flex justify-between gap-3">
                  <span>Shipping refunded</span>
                  <span className="tabular-nums">{rupees(result.shipping_refund)}</span>
                </li>
              )}
            </ul>
          )}
          {[...result.reasons, ...result.conditions].map((text) => (
            <p key={text}>{text}</p>
          ))}
          {QUESTIONS.filter(([key]) => result.missing.includes(key)).map(([key, question]) => (
            <div key={key} role="group" aria-label={question} className="flex flex-wrap items-center gap-2">
              <span className="font-semibold">{question}</span>
              {[true, false].map((value) => (
                <button
                  key={String(value)}
                  type="button"
                  className={secondary}
                  disabled={busy}
                  onClick={() => void check({ ...answers, [key]: value })}
                >
                  {value ? "Yes" : "No"}
                </button>
              ))}
            </div>
          ))}
          {result.clauses.map((clause) => (
            <details key={clause.id} className="rounded-lg border border-line bg-surface p-2">
              <summary className="cursor-pointer font-semibold">
                <Code>{clause.id}</Code> {clause.heading}
              </summary>
              <p className="mt-1 whitespace-pre-line text-muted">{unwrap(clause.content)}</p>
            </details>
          ))}
        </div>
      )}
    </div>
  );
}
