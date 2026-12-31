import type { Case } from "@/lib/api";
import { humanize } from "@/lib/format";

import { Icon } from "./icons";
import { Code, cx } from "./ui";

const STEPS = ["Complaint", "Policy check", "Quote", "Approval", "Execution", "Settled"];

// Where each server state sits on the path, and how it ended if it left the path.
const AT: Record<string, { step: number; stopped?: string }> = {
  INTAKE: { step: 0 },
  POLICY_RESOLVED: { step: 1 },
  QUOTE_LOCKED: { step: 2 },
  AWAITING_HUMAN_APPROVAL: { step: 3 },
  EXECUTING: { step: 4 },
  PENDING_RECONCILIATION: { step: 4 },
  COMPLETED: { step: 6 },
  REJECTED: { step: 3, stopped: "Rejected by the reviewer" },
  CLOSED_INELIGIBLE: { step: 1, stopped: "Closed: not eligible under policy" },
  // A case can be escalated before or after approval, so no step is claimed for it.
  ESCALATED: { step: -1, stopped: "Escalated to a person" },
};

export function CaseProgress({ item, decision }: { item: Case; decision?: string | null }) {
  // The server leaves a refused case at "policy resolved"; the reply says it was refused.
  const refused = decision === "INELIGIBLE" && item.state === "POLICY_RESOLVED";
  const at = refused
    ? { step: 1, stopped: "Not eligible under policy" }
    : (AT[item.state] ?? { step: 0 });
  return (
    <section
      aria-label="Case progress"
      className="rounded-card border border-line bg-surface p-4 shadow-card"
    >
      <p className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <Code>{item.number}</Code>
        <span className={cx("font-semibold", at.stopped ? "text-danger" : "text-muted")}>
          {at.stopped ?? humanize(item.state)}
        </span>
      </p>
      {at.step < 0 ? (
        <p className="mt-2 text-xs text-muted">The execution trace shows how far it got.</p>
      ) : (
      <ol className="mt-3 grid grid-cols-3 gap-x-1 gap-y-2 sm:grid-cols-6">
        {STEPS.map((name, index) => {
          const done = index < at.step;
          const current = index === at.step;
          const stopped = current && Boolean(at.stopped);
          return (
            <li key={name} aria-current={current ? "step" : undefined} className="min-w-0">
              <span
                aria-hidden="true"
                className={cx(
                  "block h-1.5 rounded-full",
                  done && "bg-brand",
                  current && !stopped && "bg-warning",
                  stopped && "bg-danger",
                  !done && !current && "bg-sunken",
                )}
              />
              <span
                className={cx(
                  "mt-1.5 flex items-center gap-0.5 text-[0.6875rem] font-semibold leading-tight",
                  done || current ? "text-ink" : "text-muted",
                )}
              >
                {done && <Icon name="check" className="h-3 w-3 text-brand" />}
                <span>{name}</span>
              </span>
            </li>
          );
        })}
      </ol>
      )}
    </section>
  );
}
