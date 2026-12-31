import { describe, expect, it } from "vitest";

import { CURTAIN_QUERY, MOTION_QUERY, RAIL_QUERY } from "./motion";

describe("scroll motion queries", () => {
  it("all stay off for people who ask for reduced motion", () => {
    for (const query of [MOTION_QUERY, CURTAIN_QUERY, RAIL_QUERY]) {
      expect(query).toContain("(prefers-reduced-motion: no-preference)");
    }
  });

  it("never wipe or pin below 768px", () => {
    expect(CURTAIN_QUERY).toContain("(min-width: 768px)");
    expect(RAIL_QUERY).toContain("(min-width: 1024px)");
  });
});
