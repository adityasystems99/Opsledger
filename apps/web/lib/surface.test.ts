import { describe, expect, it } from "vitest";

import { surfaceAt, type SurfaceBox } from "./surface";

const boxes: SurfaceBox[] = [
  { top: -500, bottom: 66, surface: "charcoal" },
  { top: 66, bottom: 900, surface: "grey" },
];

describe("surfaceAt", () => {
  it("follows the section under the header", () => {
    expect(surfaceAt(boxes, 65)).toBe("charcoal");
    expect(surfaceAt(boxes, 66)).toBe("grey");
  });

  it("leaves the header plain where there is no coloured section", () => {
    expect(surfaceAt([], 65)).toBeUndefined();
    expect(surfaceAt(boxes, 1200)).toBeUndefined();
  });
});
