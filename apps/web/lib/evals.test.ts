import { describe, expect, it } from "vitest";

import data from "./eval-results.json";
import { byGroup, score, type EvalData } from "./evals";

const { runs, cases } = data as EvalData;

describe("the published evaluation results", () => {
  it("has the 15 required cases, three in each of five groups", () => {
    expect(cases).toHaveLength(15);
    expect(byGroup(cases).map((group) => group.cases.length)).toEqual([3, 3, 3, 3, 3]);
  });

  it("covers every case in the offline run", () => {
    expect(score(cases, "offline").ran).toBe(15);
  });

  it("counts only the cases a run covered", () => {
    expect(runs.length).toBeGreaterThan(1);
    const partial = score(cases, "live-3");
    expect(partial.ran).toBeLessThan(15);
    expect(partial.passed).toBeLessThanOrEqual(partial.ran);
  });
});
