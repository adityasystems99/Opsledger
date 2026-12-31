"use client";

import { useState } from "react";

import { api, type Clause } from "@/lib/api";

import { Icon } from "./icons";
import { unwrap } from "./ui";

export function Evidence({ ids }: { ids: string[] }) {
  const [clauses, setClauses] = useState<Clause[] | null>(null);
  const [failed, setFailed] = useState(false);

  function load() {
    if (clauses) return;
    api<Clause[]>(`/api/clauses?ids=${encodeURIComponent(ids.join(","))}`)
      .then((found) => {
        setClauses(found);
        setFailed(false);
      })
      .catch(() => setFailed(true));
  }

  return (
    <details className="mt-3 text-sm" onToggle={(event) => event.currentTarget.open && load()}>
      <summary className="cursor-pointer text-xs font-semibold text-brand">
        <Icon name="book" className="mr-1 inline h-3.5 w-3.5 align-[-2px]" />
        Policy evidence: {ids.join(", ")}
      </summary>
      {failed && <p role="alert">Could not load the clause text. Close and open to retry.</p>}
      {!clauses && !failed && <p className="mt-2 text-muted">Loading clauses…</p>}
      <ul className="mt-2 space-y-2">
        {clauses?.map((clause) => (
          <li key={clause.id} className="rounded-lg border-l-[3px] border-brand bg-surface p-3">
            <strong className="text-xs">
              {clause.id} · {clause.heading}
            </strong>
            <p className="mt-1 whitespace-pre-line text-muted">{unwrap(clause.content)}</p>
          </li>
        ))}
      </ul>
    </details>
  );
}
