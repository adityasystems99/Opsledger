"use client";

import { useEffect, useState } from "react";

import { api, type Trace } from "@/lib/api";
import { humanize } from "@/lib/format";

import { Badge, Code, Panel, Skeleton, cx } from "./ui";

type Step = {
  step?: string;
  tool?: string;
  ms?: number;
  retrieval_ms?: number;
  answer_ms?: number;
  retrieved?: string[];
  bm25_scores?: Record<string, number | null>;
  cited?: string[];
  passed?: boolean;
  supported?: boolean;
  problems?: string[];
};

function stepLabel(step: Step): string {
  const label = humanize(step.step ?? "step");
  const time = step.ms ?? (step.retrieval_ms ?? 0) + (step.answer_ms ?? 0);
  const verdict = step.passed ?? step.supported;
  return [
    step.tool ? `${label}: ${step.tool}` : label,
    verdict === undefined ? "" : verdict ? "passed" : "failed",
    step.ms !== undefined || step.retrieval_ms !== undefined ? `${time} ms` : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

function Retrieved({ step }: { step: Step }) {
  if (!step.retrieved) return null;
  return (
    <ul className="mt-1 flex flex-wrap gap-1 text-xs" aria-label="Retrieved clauses with BM25 scores">
      {step.retrieved.map((id) => (
        <li
          key={id}
          className={cx(
            "rounded-md border px-1.5 py-0.5",
            step.cited?.includes(id) ? "border-success bg-success-soft text-success" : "border-line",
          )}
        >
          <Code>{id}</Code> {step.bm25_scores?.[id] ?? ""}
        </li>
      ))}
    </ul>
  );
}

const raw = "mt-1 overflow-x-auto rounded-lg bg-charcoal p-3 text-xs text-white/85";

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
    <Panel
      title={trace ? `Execution trace · ${trace.number}` : "Execution trace"}
      description="What the agent did, which tools ran, and where money moved."
    >
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
      {!trace && !error && <Skeleton className="h-24" />}
      {trace?.turns.map((turn) => (
        <details
          key={turn.turn}
          className="mb-2 rounded-xl border border-line bg-canvas p-3 text-sm"
          open={turn.turn === trace.turns.length}
        >
          <summary className="cursor-pointer">
            <span className="mr-2 font-semibold">Turn {turn.turn}</span>
            <Badge value={turn.status} />
            <span className="mt-1 block text-xs text-muted">
              {turn.model} · {turn.model_calls} model calls · {turn.prompt_tokens} in +{" "}
              {turn.completion_tokens} out tokens · {turn.latency_ms ?? 0} ms ·{" "}
              {turn.cost_usd === null ? "no listed price" : `$${turn.cost_usd}`}
            </span>
          </summary>
          <ul className="mt-2 space-y-1.5 border-l border-line pl-3">
            {(turn.steps as Step[]).map((step, index) => (
              <li key={`step-${index}`}>
                <details>
                  <summary className="cursor-pointer text-muted">{stepLabel(step)}</summary>
                  <pre className={raw}>{JSON.stringify(step, null, 2)}</pre>
                </details>
                <Retrieved step={step} />
              </li>
            ))}
            {turn.tools.map((tool, index) => (
              <li key={`tool-${index}`}>
                <details>
                  <summary className="cursor-pointer">
                    <Code>{tool.name}</Code> <Badge value={tool.status} />{" "}
                    <span className="text-xs text-muted">{tool.latency_ms ?? 0} ms</span>
                  </summary>
                  <pre className={raw}>
                    {JSON.stringify({ arguments: tool.arguments, result: tool.result }, null, 2)}
                  </pre>
                </details>
              </li>
            ))}
          </ul>
        </details>
      ))}
      {trace && trace.approvals.length > 0 && (
        <>
          <h3 className="mb-2 mt-4 text-sm font-bold">Approval</h3>
          <ol className="space-y-1 text-sm">
            {trace.approvals.map((event, index) => (
              <li key={index} className="flex flex-wrap items-center gap-2">
                <Code>{event.refund}</Code>
                <Badge value={event.event} />
                <span className="text-xs text-muted">
                  {event.actor}
                  {event.reason ? ` · ${event.reason}` : ""}
                </span>
              </li>
            ))}
          </ol>
        </>
      )}
      {trace && (
        <p className="mt-4 flex flex-wrap items-center gap-2 text-sm font-bold">
          Outcome <Badge value={trace.state} />
        </p>
      )}
      {trace && trace.money.length > 0 && (
        <>
          <h3 className="mb-2 mt-4 text-sm font-bold">Money movement</h3>
          <ol className="space-y-3 border-l-2 border-line pl-4 text-sm">
            {trace.money.map((event, index) => (
              <li key={index} className="relative">
                <span
                  aria-hidden="true"
                  className={cx(
                    "absolute -left-[1.36rem] top-1.5 h-2.5 w-2.5 rounded-full ring-4 ring-surface",
                    event.error ? "bg-danger" : "bg-ink",
                  )}
                />
                <p className="flex flex-wrap items-center gap-2">
                  <Code>{event.refund}</Code>
                  <span className="font-semibold">{humanize(event.event)}</span>
                  {event.to && <Badge value={event.to} />}
                </p>
                <p className="text-xs text-muted">
                  {[
                    event.attempt ? `attempt ${event.attempt}` : "",
                    event.status_code ? `HTTP ${event.status_code}` : "",
                    event.error ?? "",
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              </li>
            ))}
          </ol>
        </>
      )}
    </Panel>
  );
}
