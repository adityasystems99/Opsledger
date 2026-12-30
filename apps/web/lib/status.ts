export type SystemStatus =
  | { kind: "ready" }
  | { kind: "waking" }
  | { kind: "database_down" }
  | { kind: "api_down" };

/** How long a sleeping free-tier server is given to wake before we call it down. */
export const WAKE_BUDGET_MS = 90_000;

type Fetcher = (url: string) => Promise<Response>;

export async function probeStatus(fetcher: Fetcher, elapsedMs: number): Promise<SystemStatus> {
  const unreachable: SystemStatus =
    elapsedMs < WAKE_BUDGET_MS ? { kind: "waking" } : { kind: "api_down" };

  try {
    const live = await fetcher("/healthz");
    if (!live.ok) return unreachable;

    const ready = await fetcher("/readyz");
    if (ready.ok) return { kind: "ready" };
    return ready.status === 503 ? { kind: "database_down" } : unreachable;
  } catch {
    return unreachable;
  }
}
