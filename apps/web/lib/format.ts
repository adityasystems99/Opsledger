// How server values are shown. The server sends codes such as AWAITING_HUMAN_APPROVAL.

export type Tone = "success" | "warning" | "danger" | "info" | "neutral";

// Order matters: exact cases first, so INELIGIBLE is not read as ELIGIBLE.
const RULES: [RegExp, Tone][] = [
  [/^(INELIGIBLE|CLOSED_INELIGIBLE|CANCELLED|NOT_REQUIRED|WITHDRAWN|NORMAL|LOW)$/, "neutral"],
  [/^(INTAKE|POLICY_RESOLVED|QUOTE_LOCKED|CREATED|SUBMITTED|CONFIRMED|SHIPPED|REQUESTED|ASSESSED)$/, "info"],
  [/FAIL|REJECT|ESCALAT|MISMATCH|NOT_SUPPORTED|VOID|CRITICAL|URGENT|^HIGH|CHAOS|EXPIRED|LOST/, "danger"],
  [/PENDING|AWAITING|NEEDS|UNKNOWN|IN_PROGRESS|PROCESSING|EXECUTING|PARTIAL|DELAYED|REVIEW|MEDIUM/, "warning"],
  [/EXECUTED|SUCCEEDED|COMPLETED|RESOLVED|MATCHED|DELIVERED|SUPPORTED|ELIGIBLE|APPROVED|CONSUMED|^OK$/, "success"],
];

export function tone(value: string): Tone {
  return RULES.find(([pattern]) => pattern.test(value))?.[1] ?? "neutral";
}

const ACRONYMS = new Set(["HTTP", "UPI", "ID", "OK"]);

export function humanize(value: string): string {
  return value
    .split(/[_\s]+/)
    .filter(Boolean)
    .map((word, index) => {
      if (ACRONYMS.has(word)) return word;
      const lower = word.toLowerCase();
      return index === 0 ? lower.charAt(0).toUpperCase() + lower.slice(1) : lower;
    })
    .join(" ");
}

const DAY = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

/** A calendar date; read in UTC so that "2026-12-30" never shows as the day before. */
export function formatDate(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : DAY.format(date);
}

const MOMENT = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  hour: "numeric",
  minute: "2-digit",
});

/** A moment in the reader's own time zone. */
export function formatDateTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : MOMENT.format(date);
}

type Payment = { status: string; transaction_state: string | null; reconciliation: string | null };

const IN_FLIGHT = new Set(["PENDING_RECONCILIATION", "EXECUTING"]);
const UNCONFIRMED = new Set(["CREATED", "SUBMITTED", "UNKNOWN"]);

/** Refunds whose money outcome is not yet known, including any handed to a person. */
export function outcomes(refunds: Payment[]): { open: number; hint: string } {
  const open = refunds.filter(
    (row) => IN_FLIGHT.has(row.status) || UNCONFIRMED.has(row.transaction_state ?? ""),
  );
  const manual = open.filter((row) => row.reconciliation === "MANUAL_REVIEW").length;
  const hint = manual
    ? `${manual} waiting for manual review`
    : open.length
      ? "outcome being confirmed"
      : "every outcome is confirmed";
  return { open: open.length, hint };
}
