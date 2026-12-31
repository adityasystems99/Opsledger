import { describe, expect, it } from "vitest";

import { isWatched } from "./poll";

describe("isWatched", () => {
  it("stops for a hidden tab and for one left alone", () => {
    expect(isWatched("visible", 5_000)).toBe(true);
    expect(isWatched("hidden", 5_000)).toBe(false);
    expect(isWatched("visible", 11 * 60_000)).toBe(false);
  });
});
