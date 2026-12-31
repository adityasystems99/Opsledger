import { describe, expect, it } from "vitest";

import { errorMessage, rupees } from "./api";

describe("errorMessage", () => {
  it("reads both error shapes the API sends", () => {
    expect(errorMessage(403, { detail: "only a reviewer can do this" })).toContain("reviewer");
    expect(errorMessage(409, { detail: { code: "EXPIRED", message: "expired" } })).toBe("expired");
    expect(errorMessage(422, { detail: [{}] })).toContain("not accepted");
    expect(errorMessage(502, null)).toContain("502");
  });
});

describe("rupees", () => {
  it("formats the API's decimal strings in Indian grouping", () => {
    expect(rupees("150000.50")).toContain("1,50,000.50");
  });
});
