"use client";

import { useEffect, useState } from "react";

import { probeStatus, type SystemStatus as Status } from "@/lib/status";

const RETRY_MS = 3_000;

const LABELS: Record<Status["kind"], string> = {
  ready: "API and database are ready",
  waking: "Server is waking up. This can take about a minute.",
  database_down: "API is running but the database is not reachable",
  api_down: "API is not reachable",
};

export function SystemStatus() {
  const [status, setStatus] = useState<Status | null>(null);

  useEffect(() => {
    const startedAt = Date.now();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let cancelled = false;

    async function poll() {
      const next = await probeStatus(
        (url) => fetch(url, { cache: "no-store" }),
        Date.now() - startedAt,
      );
      if (cancelled) return;
      setStatus(next);
      if (next.kind !== "ready") timer = setTimeout(poll, RETRY_MS);
    }

    void poll();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, []);

  return (
    <p role="status" data-kind={status?.kind ?? "checking"} className="rounded-md border p-4">
      {status ? LABELS[status.kind] : "Checking system status…"}
    </p>
  );
}
