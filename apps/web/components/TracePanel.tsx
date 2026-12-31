"use client";

import { useEffect, useState } from "react";

import { api, type Trace } from "@/lib/api";

import { Badge, Panel } from "./ui";

function stepLabel(step: unknown): string {
  const { step: name, tool } = (step ?? {}) as { step?: string; tool?: string };
  return [name ?? "step", tool].filter(Boolean).join(": ").replaceAll("_", " ");
}

export function TracePanel({ caseId, tick }: { caseId: string; tick: number }) {
  const [trace, setTrace] = useState<Trace | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api<Trace>(`/api/cases/${caseId}/trace`)
      .then((found) => {
        if (cancelled) return;
        setTrace(found);
        setError(null);
      })
      .catch((failure: Error) => {
        if (!cancelled) setError(failure.message);
      });
    return () => {
      cancelled = true;
    };
  }, [caseId, tick]);

  return (
    <Panel title={trace ? `Execution trace · ${trace.number}` : "Execution trace"}>
      {error && (
        <p role="alert" className="text-sm text-rose-900">
          {error}
        </p>
      )}
      {trace?.turns.map((turn) => (
        <details key={turn.turn} className="mb-2 text-sm" open={turn.turn === trace.turns.length}>
          <summary>
            Turn {turn.turn} <Badge value={turn.status} /> {turn.model} · {turn.model_calls} model
            calls · {turn.tokens} tokens · {turn.latency_ms ?? 0} ms
          </summary>
          <ul className="mt-1 space-y-1">
            {turn.steps.map((step, index) => (
              <li key={index}>
                <details>
                  <summary className="text-slate-600">{stepLabel(step)}</summary>
                  <pre className="overflow-x-auto rounded bg-slate-100 p-2 text-xs">
                    {JSON.stringify(step, null, 2)}
                  </pre>
                </details>
              </li>
            ))}
            {turn.tools.map((tool, index) => (
              <li key={index}>
                <details>
                  <summary>
                    <code>{tool.name}</code> <Badge value={tool.status} /> {tool.latency_ms ?? 0} ms
                  </summary>
                  <pre className="overflow-x-auto rounded bg-slate-100 p-2 text-xs">
                    {JSON.stringify({ arguments: tool.arguments, result: tool.result }, null, 2)}
                  </pre>
                </details>
              </li>
            ))}
          </ul>
        </details>
      ))}
      {trace && trace.money.length > 0 && (
        <>
          <h3 className="mt-3 mb-1 text-sm font-semibold">Money movement</h3>
          <ol className="space-y-1 text-sm">
            {trace.money.map((event, index) => (
              <li key={index}>
                {event.refund} · {event.event.replaceAll("_", " ")}{" "}
                {event.to && <Badge value={event.to} />}
                {event.attempt ? ` attempt ${event.attempt}` : ""}
                {event.status_code ? ` · HTTP ${event.status_code}` : ""}
                {event.error ? ` · ${event.error}` : ""}
              </li>
            ))}
          </ol>
        </>
      )}
    </Panel>
  );
}
