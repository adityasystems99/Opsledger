// Every refresh reaches the database, and a free database that is never idle never sleeps.

const IDLE_MS = 10 * 60_000;
const SIGNS_OF_LIFE = ["pointerdown", "pointermove", "keydown", "scroll"] as const;

export function isWatched(visibility: string, idleMs: number): boolean {
  return visibility === "visible" && idleMs < IDLE_MS;
}

/** Runs `task` every `ms` while someone is looking. Returns the function that stops it. */
export function startPolling(task: () => void, ms: number): () => void {
  let lastSeen = Date.now();
  const touch = () => {
    lastSeen = Date.now();
  };
  const options = { capture: true, passive: true };
  SIGNS_OF_LIFE.forEach((name) => window.addEventListener(name, touch, options));
  const timer = setInterval(() => {
    if (isWatched(document.visibilityState, Date.now() - lastSeen)) task();
  }, ms);
  return () => {
    clearInterval(timer);
    SIGNS_OF_LIFE.forEach((name) => window.removeEventListener(name, touch, options));
  };
}
