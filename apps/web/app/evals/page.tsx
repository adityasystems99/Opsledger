import type { Metadata } from "next";

import { Badge, Code, Panel } from "@/components/ui";
import data from "@/lib/eval-results.json";
import { byGroup, score, type EvalData } from "@/lib/evals";
import { formatDate } from "@/lib/format";

export const metadata: Metadata = { title: "Evaluations · OpsLedger" };

const { runs, cases } = data as EvalData;

export default function Page() {
  return (
    <main>
      <header className="on-charcoal border-b-4 border-brand bg-charcoal text-white">
        <div className="mx-auto max-w-5xl px-4 py-8">
          <p className="text-xs font-bold uppercase tracking-[0.18em] text-brand-line">
            Recorded results
          </p>
          <h1 className="mt-1 font-display text-3xl font-extrabold tracking-tight">Evaluations</h1>
          <p className="mt-2 max-w-2xl text-sm text-white/75">
            The 15 required cases, three in each of five groups, under two configurations: the
            built-in rule-based interpreter and a live language model. Each run is shown as it was
            recorded, with the commit it ran on.
          </p>
        </div>
      </header>

      <div className="mx-auto max-w-5xl space-y-4 px-4 py-5">
        <Panel title="Configurations">
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {runs.map((run) => {
              const { passed, ran } = score(cases, run.key);
              return (
                <li key={run.key} className="rounded-xl border border-line bg-canvas p-3 text-sm">
                  <p className="font-semibold">{run.label}</p>
                  <p className="font-display text-2xl font-extrabold tabular-nums">
                    {passed} / {ran}
                  </p>
                  <p className="text-xs text-muted">
                    {run.model} · commit <Code>{run.commit}</Code>
                    {run.uncommitted && " plus uncommitted changes"} · {formatDate(run.started_at)}
                  </p>
                </li>
              );
            })}
          </ul>
          <p className="mt-3 text-sm text-muted">
            What this does not show: the live runs were made on earlier code and were not all 15 in
            one run (the provider&rsquo;s daily request limit), the runners were written after the
            features by the same author, and each case uses one scripted phrasing. The offline
            results show the money and safety rules; they say little about language understanding.
          </p>
        </Panel>

        {byGroup(cases).map((group) => (
          <Panel key={group.group} title={`${group.group}. ${group.title}`}>
            <div className="overflow-x-auto rounded-xl border border-line">
              <table className="w-full min-w-[34rem] text-left text-sm">
                <thead className="bg-canvas">
                  <tr>
                    <th scope="col" className="px-3 py-2">
                      Case
                    </th>
                    {runs.map((run) => (
                      <th key={run.key} scope="col" className="whitespace-nowrap px-3 py-2">
                        {run.label}
                        <span className="block text-xs font-normal text-muted">
                          {score(group.cases, run.key).passed}/{score(group.cases, run.key).ran}
                        </span>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {group.cases.map((item) => (
                    <tr key={item.id} className="border-t border-line align-top">
                      <th scope="row" className="px-3 py-2 font-normal">
                        <Code>{item.id}</Code> {item.title}
                      </th>
                      {runs.map((run) => {
                        const result = item.results[run.key];
                        return (
                          <td key={run.key} className="px-3 py-2">
                            {!result ? (
                              <span className="text-muted">not run</span>
                            ) : (
                              <>
                                <Badge value={result.status} />
                                <span className="mt-0.5 block text-xs text-muted">
                                  {result.passed}/{result.total} checks
                                </span>
                                {result.note && (
                                  <details className="mt-1 max-w-xs text-xs">
                                    <summary className="cursor-pointer font-semibold">Reason</summary>
                                    <p className="text-muted">{result.note}</p>
                                  </details>
                                )}
                              </>
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        ))}
        <p className="text-sm text-muted">
          Rerun the offline suite with <Code>uv run python -m evals.run</Code> in{" "}
          <Code>apps/api</Code>.
        </p>
      </div>
    </main>
  );
}
