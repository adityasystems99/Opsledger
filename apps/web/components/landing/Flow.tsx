"use client";

import { useState } from "react";

const STEPS = [
  ["Complaint", "A customer describes a problem in their own words, over one message or several."],
  ["Understand", "The model extracts typed facts: order number, reason, items. It has no tools at this step."],
  ["Evidence", "The clauses in force on the order date are selected and cited."],
  ["Verify order", "lookup_order reads only the signed-in customer's own order."],
  ["Decide", "check_eligibility applies the rules and computes the refund, then records a quote."],
  ["Approve", "A reviewer sees the breakdown and the clause text, and approves or rejects with a reason."],
  ["Execute", "execute_refund runs only an approved quote, with one idempotency key."],
  ["Reconcile", "Unknown outcomes are queried with the provider until settled or handed to a person."],
] as const;

export function Flow() {
  const [active, setActive] = useState(0);
  return (
    <div>
      <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-8">
        {STEPS.map(([name], index) => (
          <li key={name}>
            <button
              type="button"
              aria-pressed={active === index}
              onClick={() => setActive(index)}
              className={`h-full w-full rounded-xl border p-3 text-left text-sm font-semibold transition ${active === index ? "border-brand bg-brand text-white shadow-pop" : "border-line bg-surface hover:border-brand"}`}
            >
              <span
                className={`mb-2 flex h-6 w-6 items-center justify-center rounded-full text-xs ${active === index ? "bg-white text-brand" : index < active ? "bg-brand-soft text-brand" : "bg-sunken text-ink/70"}`}
              >
                {index + 1}
              </span>
              {name}
            </button>
          </li>
        ))}
      </ol>
      <p
        key={active}
        aria-live="polite"
        className="rise mt-4 min-h-16 rounded-card border border-line bg-surface p-5 text-lg shadow-card"
      >
        {STEPS[active]?.[1]}
      </p>
    </div>
  );
}
