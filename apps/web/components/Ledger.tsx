"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError, rupees, type Config, type Dashboard } from "@/lib/api";
import { outcomes } from "@/lib/format";
import { startPolling } from "@/lib/poll";

import { OrderDetail } from "./OrderDetail";
import { IntegrityBanner, Records } from "./Records";
import { TracePanel } from "./TracePanel";
import { Icon } from "./icons";
import { EmptyState, ErrorBanner, Skeleton, Stats, button, quiet, secondary } from "./ui";

export function Ledger() {
  const [data, setData] = useState<Dashboard | null>(null);
  const [status, setStatus] = useState<"loading" | "none" | "ready">("loading");
  const [error, setError] = useState<string | null>(null);
  const [caseId, setCaseId] = useState<string | null>(null);
  const [openOrder, setOpenOrder] = useState<string | null>(null);
  const [traceRequest, setTraceRequest] = useState(0);
  const [tick, setTick] = useState(0);
  const [busy, setBusy] = useState(false);
  const traceBox = useRef<HTMLDivElement>(null);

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
    const stop = startPolling(() => void load(), 5_000);
    return () => {
      clearTimeout(first);
      stop();
    };
  }, [load]);

  // The trace opens above the tables, so bring it into view when it is asked for.
  useEffect(() => {
    if (!traceRequest) return;
    traceBox.current?.scrollIntoView({ block: "start" });
    traceBox.current?.focus({ preventScroll: true });
  }, [traceRequest]);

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

  const refunds = data?.refunds ?? [];
  const executed = refunds.filter((row) => Number(row.executed) > 0).length;
  const paid = refunds.reduce((sum, row) => sum + Number(row.executed), 0);
  const unsettled = outcomes(refunds);

  return (
    <main className="mx-auto max-w-7xl space-y-4 px-4 py-6 md:py-8">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.18em] text-brand">System of record</p>
          <h1 className="font-display text-3xl font-extrabold tracking-tight sm:text-4xl">Ledger</h1>
          <p className="text-sm text-muted">
            The records behind your demo workspace, read from the database.
          </p>
        </div>
        {status === "ready" && (
          <button type="button" className={secondary} disabled={busy} onClick={() => void load()}>
            <Icon name="refresh" />
            Refresh
          </button>
        )}
      </header>

      {error && <ErrorBanner message={error} onRetry={() => void load()} />}
      {status === "loading" && !error && (
        <div role="status" className="space-y-3">
          <span className="sr-only">Loading records…</span>
          <Skeleton className="h-28" />
          <Skeleton className="h-72" />
        </div>
      )}
      {status === "none" && (
        <div className="rounded-card border border-line bg-surface p-6 shadow-card">
          <EmptyState icon="book" title="No workspace yet">
            You have no demo session, so there is nothing to show.
          </EmptyState>
          <div className="mt-4 flex flex-wrap justify-center gap-3">
            <button type="button" className={button} disabled={busy} onClick={() => void act("/api/session")}>
              {busy ? "Preparing your data…" : "Start a private demo"}
            </button>
            <Link href="/app" className={quiet}>
              Or go to the live platform
            </Link>
          </div>
        </div>
      )}

      {status === "ready" && data && (
        <>
          <Stats
            items={[
              { label: "Orders", value: String(data.orders.length), hint: "in this view", icon: "inbox", tone: "info" },
              { label: "Refund requests", value: String(refunds.length), hint: `${executed} executed`, icon: "chat", tone: "info" },
              { label: "Paid out", value: rupees(paid), hint: "through the simulated provider", icon: "rupee", tone: "success" },
              {
                label: "Awaiting reconciliation",
                value: String(unsettled.open),
                hint: unsettled.hint,
                icon: "clock",
                tone: unsettled.open ? "warning" : "neutral",
              },
            ]}
          />
          {data.role === "CUSTOMER" ? (
            <div className="flex flex-wrap items-center gap-3 rounded-card border border-line bg-canvas p-4 text-sm">
              <Icon name="lock" className="h-5 w-5 text-brand" />
              <span className="flex-1">
                You are a customer, so only your own orders and refunds are listed.
              </span>
              <button
                type="button"
                className={secondary}
                disabled={busy}
                onClick={() => void act("/api/persona", { role: "REVIEWER" })}
              >
                View as reviewer: all records and the audit trail
              </button>
            </div>
          ) : (
            <IntegrityBanner integrity={data.integrity ?? {}} />
          )}
          {caseId && (
            <div ref={traceBox} tabIndex={-1} className="scroll-mt-20">
              <TracePanel key={caseId} caseId={caseId} tick={tick} />
            </div>
          )}
          <Records
            key={data.role}
            data={data}
            onOpenOrder={setOpenOrder}
            onTrace={(id) => {
              setCaseId(id);
              setTraceRequest((current) => current + 1);
            }}
          />
          {openOrder && (
            <OrderDetail
              orderNumber={openOrder}
              role={data.role}
              onClose={() => setOpenOrder(null)}
            />
          )}
        </>
      )}
    </main>
  );
}
