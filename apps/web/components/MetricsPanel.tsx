"use client";

import { useEffect, useState } from "react";

import { api, type Metrics } from "@/lib/api";

import { Panel, Skeleton } from "./ui";

const ms = (value: number | null) => (value === null ? "—" : `${value.toLocaleString("en-IN")} ms`);
const usd = (value: string | null) => (value === null ? "—" : `$${value}`);

/** Latency, tokens and cost, computed by the API from the stored traces. */
export function MetricsPanel({ tick }: { tick: number }) {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api<Metrics>("/api/metrics")
      .then((found) => {
        if (cancelled) return;
        setMetrics(found);
        setError(null);
      })
      .catch((failure: Error) => {
        if (!cancelled) setError(failure.message);
      });
    return () => {
      cancelled = true;
    };
  }, [tick]);

  return (
    <Panel title="Latency and cost" description="Measured from the stored traces of this workspace.">
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
      {!metrics && !error && <Skeleton className="h-20" />}
      {metrics && metrics.turns === 0 && (
        <p className="text-sm text-muted">Nothing measured yet. Send a message in the chat.</p>
      )}
      {metrics && metrics.turns > 0 && (
        <>
          <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
            {[
              ["p50 per turn", ms(metrics.p50_ms)],
              ["p95 per turn", ms(metrics.p95_ms)],
              ["Tickets · turns", `${metrics.tickets} · ${metrics.turns}`],
              ["Tokens per ticket", metrics.tokens_per_ticket?.toLocaleString("en-IN") ?? "—"],
              ["USD per ticket", usd(metrics.cost_usd_per_ticket)],
              ["USD total", usd(metrics.cost_usd)],
            ].map(([label, value]) => (
              <div key={label} className="rounded-lg border border-line bg-canvas p-2">
                <dt className="text-xs text-muted">{label}</dt>
                <dd className="font-display text-lg font-extrabold tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-2 text-xs text-muted">
            Models:{" "}
            {Object.entries(metrics.models)
              .map(([name, turns]) => `${name} (${turns})`)
              .join(", ")}
            . Cost is an estimate at list prices read on {metrics.prices.as_of} from{" "}
            <a className="underline" href={metrics.prices.source} rel="noreferrer" target="_blank">
              Groq
            </a>
            ; the rule-based interpreter and order forms call no model.
            {metrics.unpriced_turns > 0 && ` ${metrics.unpriced_turns} turn(s) have no listed price.`}
          </p>
        </>
      )}
    </Panel>
  );
}
