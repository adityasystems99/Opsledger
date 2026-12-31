// Recorded evaluation results, written by `python -m evals.publish` in apps/api.

export type EvalRun = {
  key: string;
  label: string;
  model: string;
  commit: string;
  uncommitted: boolean;
  started_at: string;
};

export type EvalResult = { status: string; passed: number; total: number; note: string };

export type EvalCase = {
  id: string;
  title: string;
  group: string;
  group_title: string;
  results: Record<string, EvalResult>;
};

export type EvalData = { runs: EvalRun[]; cases: EvalCase[] };

export function byGroup(cases: EvalCase[]): { group: string; title: string; cases: EvalCase[] }[] {
  const groups = new Map<string, { group: string; title: string; cases: EvalCase[] }>();
  for (const item of cases) {
    const found = groups.get(item.group) ?? { group: item.group, title: item.group_title, cases: [] };
    found.cases.push(item);
    groups.set(item.group, found);
  }
  return [...groups.values()].sort((a, b) => a.group.localeCompare(b.group));
}

/** Passed out of the cases that run actually covered; a case it skipped is not counted. */
export function score(cases: EvalCase[], run: string): { passed: number; ran: number } {
  const results = cases.flatMap((item) => (item.results[run] ? [item.results[run]] : []));
  return { passed: results.filter((r) => r.status === "PASSED").length, ran: results.length };
}
