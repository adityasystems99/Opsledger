import { describe, expect, it } from "vitest";

import { latestRefund, outcomeOf } from "./refunds";

const refund = (status: string, transaction_state: string | null = null) => ({
  status,
  transaction_state,
  approval_status: null,
});

describe("refund outcomes", () => {
  it("tells success, waiting, pending, failure and refusal apart", () => {
    expect(outcomeOf(refund("EXECUTED", "SUCCEEDED"))).toBe("succeeded");
    expect(outcomeOf(refund("AWAITING_APPROVAL"))).toBe("waiting");
    expect(outcomeOf(refund("PENDING_RECONCILIATION", "UNKNOWN"))).toBe("pending");
    expect(outcomeOf(refund("ESCALATED", "UNKNOWN"))).toBe("failed");
    expect(outcomeOf(refund("REJECTED"))).toBe("declined");
    expect(outcomeOf(refund("CANCELLED"))).toBe("declined");
  });

  it("never calls an unanswered request failed", () => {
    expect(outcomeOf(refund("APPROVED", "SUBMITTED"))).toBe("pending");
  });

  it("speaks about the newest refund", () => {
    expect(latestRefund([1, 2, 3])).toBe(3);
    expect(latestRefund([])).toBeNull();
  });
});
