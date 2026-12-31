"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError, rupees, type Config, type Dashboard } from "@/lib/api";

import { Records } from "./Records";
import { TracePanel } from "./TracePanel";
import { button, secondary } from "./ui";

export function Ledger() {
  const [data, setData] = useState<Dashboard | null>(null);
  const [status, setStatus] = useState<"loading" | "none" | "ready">("loading");
  const [error, setError] = useState<string | null>(null);
  const [caseId, setCaseId] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [busy, setBusy] = useState(false);

  const signedIn = useRef<boolean | null>(null); // null until the API has answered

  const load = useCallback(async () => {
    try {
      if (signedIn.current === null) {
        const { session } = await api<Config>("/api/config");
        signedIn.current ??= session;
      }
      if (signedIn.current) {
        setData(await api<Dashboard>("/api/dashboard"));
        setTick((current) => current + 1);
      }
      setStatus(signedIn.current ? "ready" : "none");
      setError(null);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) {
        signedIn.current = false;
        setStatus("none");
      } else setError((failure as Error).message);
    }
  }, []);

  useEffect(() => {
    const first = setTimeout(load, 0);
    const timer = setInterval(load, 5_000);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [load]);

  async function act(path: string, body?: unknown) {
    setBusy(true);
    try {
      await api(path, "POST", body);
      signedIn.current = true;
      await load();
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const pending = data?.refunds.filter((r) => r.status === "PENDING_RECONCILIATION").length ?? 0;
  const paid = data?.refunds.reduce((sum, r) => sum + Number(r.executed), 0) ?? 0;

  return (
    <main className="mx-auto max-w-6xl space-y-4 p-4 md:p-8">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-serif text-4xl">Ledger</h1>
          <p className="text-sm text-ink/65">
            The records behind your demo workspace, read from the database.
          </p>
        </div>
        {status === "ready" && (
          <button className={secondary} disabled={busy} onClick={() => void load()}>
            Refresh
          </button>
        )}
      </header>

      {error && (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg bg-rose-100 p-3 text-sm text-rose-900">
          {error}
          <button className={secondary} onClick={() => void load()}>
            Retry
          </button>
        </div>
      )}
      {status === "loading" && !error && <p role="status">Loading records…</p>}
      {status === "none" && (
        <div className="rounded-xl border border-line bg-paper p-6">
          <p className="mb-3">You have no demo session yet, so there is nothing to show.</p>
          <button className={button} disabled={busy} onClick={() => void act("/api/session")}>
            {busy ? "Preparing your data…" : "Start a private demo"}
          </button>{" "}
          <Link href="/app" className="ml-2 text-sm underline">
            Or go to the live platform
          </Link>
        </div>
      )}

      {status === "ready" && data && (
        <>
          <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {[
              ["Orders shown", String(data.orders.length)],
              ["Refund requests", String(data.refunds.length)],
              ["Paid out", rupees(paid)],
              ["Awaiting reconciliation", String(pending)],
            ].map(([label, value]) => (
              <div key={label} className="rounded-xl border border-line bg-paper p-4">
                <dt className="text-xs uppercase tracking-wide text-ink/55">{label}</dt>
                <dd className="font-serif text-2xl">{value}</dd>
              </div>
            ))}
          </dl>
          {data.role === "CUSTOMER" && (
            <p className="flex flex-wrap items-center gap-3 rounded-lg bg-sky-100 p-3 text-sm text-sky-900">
              You are a customer, so only your own orders and refunds are listed.
              <button
                className={secondary}
                disabled={busy}
                onClick={() => void act("/api/persona", { role: "REVIEWER" })}
              >
                View as reviewer: all records and the audit trail
              </button>
            </p>
          )}
          {caseId && <TracePanel caseId={caseId} tick={tick} />}
          <Records data={data} onTrace={setCaseId} />
        </>
      )}
    </main>
  );
}
