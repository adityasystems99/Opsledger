// The pointer-reactive object's motion, kept pure so it can be tested without a browser.

export type Pose = {
  rx: number; // degrees
  ry: number; // degrees
  scale: number;
  x: number; // px the object leans towards the pointer
  y: number;
  gx: number; // where the reflection sits, in % of the face
  gy: number;
  near: number; // 0 far away, 1 on the object
};

export const REST: Pose = { rx: 0, ry: 0, scale: 1, x: 0, y: 0, gx: 0, gy: 0, near: 0 };

export const MAX_TILT = 13;
export const MAX_SCALE = 1.06;
const MAX_PULL = 14;

/** Full interaction needs a real pointer; touch screens of this size get the gentler one. */
export const TILT_QUERY = "(min-width: 768px) and (prefers-reduced-motion: no-preference)";
export const FINE_POINTER_QUERY = "(hover: hover) and (pointer: fine)";

const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));

/** Where the object should be for a pointer `dx`, `dy` px from the centre of a `size` px object. */
export function poseFor(dx: number, dy: number, size: number, strength = 1): Pose {
  if (size <= 0) return REST;
  const beyond = Math.max(0, Math.hypot(dx, dy) - size / 2);
  const linear = clamp(1 - beyond / (size * 1.4), 0, 1);
  const near = linear * linear * (3 - 2 * linear) * strength; // eased at both ends
  const nx = clamp(dx / (size * 0.6), -1, 1);
  const ny = clamp(dy / (size * 0.6), -1, 1);
  return {
    rx: -ny * MAX_TILT * near,
    ry: nx * MAX_TILT * near,
    scale: 1 + (MAX_SCALE - 1) * near,
    x: nx * MAX_PULL * near,
    y: ny * MAX_PULL * near,
    gx: nx * 30 * near,
    gy: ny * 30 * near,
    near,
  };
}

const SETTLED: Pose = { rx: 0.02, ry: 0.02, scale: 0.0002, x: 0.05, y: 0.05, gx: 0.05, gy: 0.05, near: 0.002 };

/** Moves towards the target by the share that `elapsed` ms earns, whatever the frame rate. */
export function ease(current: Pose, target: Pose, elapsed: number): { pose: Pose; settled: boolean } {
  const share = 1 - Math.exp(-Math.max(0, elapsed) / 75);
  const pose = { ...current };
  let settled = true;
  for (const key of Object.keys(pose) as (keyof Pose)[]) {
    pose[key] += (target[key] - pose[key]) * share;
    if (Math.abs(target[key] - pose[key]) > SETTLED[key]) settled = false;
  }
  return { pose: settled ? { ...target } : pose, settled };
}
