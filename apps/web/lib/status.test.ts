import { describe, expect, it } from "vitest";

import { probeStatus, WAKE_BUDGET_MS } from "./status";

const answering = (codes: Record<string, number>) => async (url: string) =>
  new Response("{}", { status: codes[url] });

const refusing = async (): Promise<Response> => {
  throw new TypeError("network error");
};

describe("probeStatus", () => {
  it("is ready when the API and database both answer", async () => {
    const fetcher = answering({ "/healthz": 200, "/readyz": 200 });
    await expect(probeStatus(fetcher, 0)).resolves.toEqual({ kind: "ready" });
  });

  it("separates a database outage from an API outage", async () => {
    const fetcher = answering({ "/healthz": 200, "/readyz": 503 });
    await expect(probeStatus(fetcher, 0)).resolves.toEqual({ kind: "database_down" });
  });

  it("treats early failures as the server waking up", async () => {
    await expect(probeStatus(refusing, 0)).resolves.toEqual({ kind: "waking" });
    await expect(probeStatus(answering({ "/healthz": 502 }), 0)).resolves.toEqual({
      kind: "waking",
    });
  });

  it("reports the API as down once the wake budget is spent", async () => {
    await expect(probeStatus(refusing, WAKE_BUDGET_MS)).resolves.toEqual({ kind: "api_down" });
  });
});
