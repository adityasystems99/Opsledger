// What can truthfully be said about a refund. "Pending" is never shown as "failed": a lost
// reply from the provider means the outcome is not yet known.

import type { OrderRefund } from "./api";

export type Outcome = "waiting" | "succeeded" | "pending" | "failed" | "declined";

export const OUTCOME_TEXT: Record<Outcome, { title: string; text: string }> = {
  waiting: {
    title: "Waiting for approval",
    text: "A quote is in the reviewer's queue. No money has moved.",
  },
  succeeded: {
    title: "Refund succeeded",
    text: "The provider confirmed the payment and it is recorded in the ledger.",
  },
  pending: {
    title: "Pending reconciliation",
    text: "The request was sent but not yet confirmed. It has not failed and will not be sent twice.",
  },
  failed: {
    title: "Not completed: with a person",
    text: "The refund could not be completed automatically and has been handed to a person.",
  },
  declined: {
    title: "Not refunded",
    text: "The quote was rejected, withdrawn or had expired. No money moved.",
  },
};

export function outcomeOf(
  refund: Pick<OrderRefund, "status" | "transaction_state" | "approval_status">,
): Outcome {
  if (refund.transaction_state === "SUCCEEDED" || refund.status === "EXECUTED") return "succeeded";
  if (refund.status === "ESCALATED" || refund.transaction_state === "FAILED") return "failed";
  if (refund.status === "AWAITING_APPROVAL") return "waiting";
  if (["REJECTED", "CANCELLED", "INELIGIBLE"].includes(refund.status)) return "declined";
  return "pending";
}

/** The refund the screen should talk about: the newest one. */
export function latestRefund<T>(refunds: T[]): T | null {
  return refunds.length ? refunds[refunds.length - 1] : null;
}
