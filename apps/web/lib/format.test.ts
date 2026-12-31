import { describe, expect, it } from "vitest";

import { formatDate, humanize, outcomes, tone } from "./format";

describe("humanize", () => {
  it("turns a server code into a sentence and keeps acronyms", () => {
    expect(humanize("AWAITING_HUMAN_APPROVAL")).toBe("Awaiting human approval");
    expect(humanize("HTTP_503")).toBe("HTTP 503");
  });
});

describe("tone", () => {
  it("does not mistake a negative code for the positive one it contains", () => {
    expect(tone("INELIGIBLE")).toBe("neutral");
    expect(tone("NOT_SUPPORTED")).toBe("danger");
    expect(tone("POLICY_RESOLVED")).toBe("info");
  });

  it("reads an unconfirmed refund as waiting, not failed or done", () => {
    expect(tone("PENDING_RECONCILIATION")).toBe("warning");
    expect(tone("EXECUTED")).toBe("success");
  });
});

describe("formatDate", () => {
  it("keeps the calendar day", () => {
    expect(formatDate("2026-12-30")).toContain("30");
    expect(formatDate("not a date")).toBe("not a date");
  });
});

describe("outcomes", () => {
  const row = (status: string, transaction_state: string | null, reconciliation: string | null) => ({
    status,
    transaction_state,
    reconciliation,
  });

  it("does not call an escalated payment with an unknown result confirmed", () => {
    const rows = [row("ESCALATED", "UNKNOWN", "MANUAL_REVIEW"), row("EXECUTED", "SUCCEEDED", null)];
    expect(outcomes(rows)).toEqual({ open: 1, hint: "1 waiting for manual review" });
  });

  it("counts nothing when every payment has a known result", () => {
    const rows = [row("EXECUTED", "SUCCEEDED", "MATCHED"), row("AWAITING_APPROVAL", null, null)];
    expect(outcomes(rows)).toEqual({ open: 0, hint: "every outcome is confirmed" });
  });
});
