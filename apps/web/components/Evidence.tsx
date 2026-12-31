"use client";

import { useState } from "react";

import { api, type Clause } from "@/lib/api";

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
    <details className="mt-2 text-sm" onToggle={(event) => event.currentTarget.open && load()}>
      <summary className="cursor-pointer text-xs font-medium underline decoration-rust underline-offset-4">
        Policy evidence: {ids.join(", ")}
      </summary>
      {failed && <p role="alert">Could not load the clause text. Close and open to retry.</p>}
      {!clauses && !failed && <p className="text-ink/60">Loading clauses…</p>}
      <ul className="mt-2 space-y-2">
        {clauses?.map((clause) => (
          <li key={clause.id} className="rounded-md border-l-2 border-rust bg-paper p-2">
            <strong>
              {clause.id} · {clause.heading}
            </strong>
            <p className="whitespace-pre-line text-ink/70">{unwrap(clause.content)}</p>
          </li>
        ))}
      </ul>
    </details>
  );
}
