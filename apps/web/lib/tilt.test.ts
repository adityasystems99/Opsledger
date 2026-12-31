import { describe, expect, it } from "vitest";

import { ease, MAX_SCALE, MAX_TILT, poseFor, REST, TILT_QUERY } from "./tilt";

describe("poseFor", () => {
  it("leans towards the pointer", () => {
    const pose = poseFor(100, -80, 400);
    expect(pose.ry).toBeGreaterThan(0);
    expect(pose.rx).toBeGreaterThan(0);
    expect(pose.x).toBeGreaterThan(0);
    expect(pose.y).toBeLessThan(0);
  });

  it("stays inside its limits", () => {
    for (const [dx, dy] of [[0, 0], [150, 150], [-9000, 9000], [400, 0]]) {
      const pose = poseFor(dx, dy, 400);
      expect(Math.abs(pose.rx)).toBeLessThanOrEqual(MAX_TILT);
      expect(Math.abs(pose.ry)).toBeLessThanOrEqual(MAX_TILT);
      expect(pose.scale).toBeGreaterThanOrEqual(1);
      expect(pose.scale).toBeLessThanOrEqual(MAX_SCALE);
    }
  });

  it("grows as the pointer comes closer and rests when it is far", () => {
    expect(poseFor(100, 0, 400).scale).toBeGreaterThan(poseFor(500, 0, 400).scale);
    expect(poseFor(2000, 0, 400)).toMatchObject({ scale: 1, near: 0 });
  });
});

describe("ease", () => {
  it("approaches without overshooting, then stops", () => {
    const target = poseFor(120, 60, 400);
    let pose = REST;
    let settled = false;
    let frames = 0;
    while (!settled && frames < 120) {
      const next = ease(pose, target, 16.7);
      expect(next.pose.ry).toBeGreaterThanOrEqual(pose.ry);
      expect(next.pose.ry).toBeLessThanOrEqual(target.ry);
      ({ pose, settled } = next);
      frames += 1;
    }
    expect(settled).toBe(true);
    expect(pose).toEqual(target);
  });

  it("moves the same distance in one long frame as in two short ones", () => {
    const target = poseFor(120, 60, 400);
    const once = ease(REST, target, 32).pose;
    const twice = ease(ease(REST, target, 16).pose, target, 16).pose;
    expect(once.ry).toBeCloseTo(twice.ry, 6);
  });

  it("is off below tablet width and for reduced motion", () => {
    expect(TILT_QUERY).toContain("(min-width: 768px)");
    expect(TILT_QUERY).toContain("(prefers-reduced-motion: no-preference)");
  });
});
