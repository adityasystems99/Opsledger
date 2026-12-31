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
              className={`h-full w-full rounded-xl border px-3 py-4 text-left text-sm transition-colors ${active === index ? "border-ink bg-ink text-paper" : "border-line bg-paper hover:border-rust"}`}
            >
              <span className={`block text-xs ${active === index ? "text-paper/70" : "text-rust"}`}>
                0{index + 1}
              </span>
              {name}
            </button>
          </li>
        ))}
      </ol>
      <p key={active} aria-live="polite" className="rise mt-4 min-h-16 rounded-xl border border-line bg-paper p-5">
        {STEPS[active]?.[1]}
      </p>
    </div>
  );
}
