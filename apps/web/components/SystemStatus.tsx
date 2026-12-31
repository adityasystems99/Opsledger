"use client";

import { useEffect, useState } from "react";

import { probeStatus, type SystemStatus as Status } from "@/lib/status";

import { cx } from "./ui";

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

  const ready = status?.kind === "ready";
  const failed = status?.kind === "database_down" || status?.kind === "api_down";
  return (
    <p
      role="status"
      data-kind={status?.kind ?? "checking"}
      className="inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1.5 text-sm"
    >
      <span
        aria-hidden="true"
        className={cx(
          "h-2 w-2 rounded-full",
          ready ? "bg-success" : failed ? "bg-danger" : "animate-pulse bg-warning",
        )}
      />
      {status ? LABELS[status.kind] : "Checking system status…"}
    </p>
  );
}
