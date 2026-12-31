"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import Link from "next/link";

import { api, ApiError, rupees, type ChatReply, type Config, type Dashboard } from "@/lib/api";
import { formatDate, formatDateTime, humanize, outcomes } from "@/lib/format";
import { startPolling } from "@/lib/poll";

import { Approvals } from "./Approvals";
import { Chat } from "./Chat";
import { Claims } from "./Claims";
import { MetricsPanel } from "./MetricsPanel";
import { ConfirmDialog } from "./Modal";
import { OrderDetail } from "./OrderDetail";
import { CaseProgress } from "./Progress";
import { IntegrityBanner, Records } from "./Records";
import { Scenarios } from "./Scenarios";
import { SystemStatus } from "./SystemStatus";
import { TracePanel } from "./TracePanel";
import { Icon, Logo, type IconName } from "./icons";
import { ErrorBanner, Skeleton, Stats, button, cx, field, secondary } from "./ui";

const REFRESH_MS = 4_000;
const NOTICE_MS = 8_000;
const CLOSED = new Set(["COMPLETED", "REJECTED", "CLOSED_INELIGIBLE"]);

const ROLES = [
  ["customer", "Customer"],
  ["reviewer", "Reviewer"],
  ["senior", "Senior reviewer"],
] as const;

const PROMISES: [IconName, string][] = [
  ["lock", "A private copy of the sample orders, refunds and policies"],
  ["user", "Act as the customer, the reviewer or a senior reviewer"],
  ["bolt", "Trigger provider failures and injection attempts safely"],
];

function Header({ config }: { config: Config | null }) {
  const pills = [
    "Synthetic data",
    "Simulated payment provider",
    config && (config.live_model ? `AI model: ${config.model}` : "Rule-based replies"),
    config?.backup_model && `Backup model: ${config.backup_model}`,
  ];
  return (
    <header className="on-charcoal border-b-4 border-brand bg-charcoal text-white">
      <div className="mx-auto max-w-7xl px-4 py-8">
        <p className="text-xs font-bold uppercase tracking-[0.18em] text-brand-line">Resolution workspace</p>
        <h1 className="mt-1 font-display text-3xl font-extrabold tracking-tight sm:text-4xl">
          Live platform
        </h1>
        <p className="mt-2 max-w-2xl text-sm text-white/75">
          The model understands and explains, rules decide the money, and a person approves it.
        </p>
        <ul className="mt-4 flex flex-wrap gap-2 text-xs font-semibold">
          {pills.filter(Boolean).map((pill) => (
            <li key={pill as string} className="rounded-full border border-white/20 bg-white/10 px-3 py-1">
              {pill}
            </li>
          ))}
        </ul>
        {config && !config.live_model && (
          <p className="mt-3 max-w-2xl rounded-xl bg-warning-soft p-3 text-sm text-warning-strong">
            No language-model key is configured: replies come from the built-in rule-based
            interpreter ({config.model}). Eligibility, approval and execution work the same way.
          </p>
        )}
      </div>
    </header>
  );
}

export function App() {
  const [config, setConfig] = useState<Config | null>(null);
  const [data, setData] = useState<Dashboard | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [script, setScript] = useState<{ id: number; turns: string[] }>({ id: 0, turns: [] });
  // The case being traced, and separately the case this conversation is about.
  const [caseId, setCaseId] = useState<string | null>(null);
  const [talk, setTalk] = useState<{ caseId: string; decision: string | null } | null>(null);
  const [tick, setTick] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  // Null until the API has said whether this browser has a session. It may still be waking up,
  // so every refresh asks again until it answers.
  const signedIn = useRef<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [reviewing, setReviewing] = useState<string | null>(null);
  const [openOrder, setOpenOrder] = useState<string | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);
  const [resetError, setResetError] = useState<string | null>(null);
  // Counters that ask for a panel to be scrolled into view after the next render.
  const [traceRequest, setTraceRequest] = useState(0);
  const [chatRequest, setChatRequest] = useState(0);
  const traceBox = useRef<HTMLDivElement>(null);
  const chatBox = useRef<HTMLDivElement>(null);

  const refresh = useCallback(async () => {
    try {
      if (signedIn.current === null) {
        const found = await api<Config>("/api/config");
        setConfig(found);
        signedIn.current ??= found.session;
      }
      if (signedIn.current) {
        setData(await api<Dashboard>("/api/dashboard"));
        setTick((current) => current + 1);
      }
      setProblem(null);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) {
        signedIn.current = false;
        setData(null);
      } else setProblem((failure as Error).message);
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    const first = setTimeout(refresh, 0);
    const stop = startPolling(() => void refresh(), REFRESH_MS);
    return () => {
      clearTimeout(first);
      stop();
    };
  }, [refresh]);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), NOTICE_MS);
    return () => clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (!traceRequest) return;
    traceBox.current?.scrollIntoView({ block: "start" });
    traceBox.current?.focus({ preventScroll: true });
  }, [traceRequest]);
  useEffect(() => {
    if (chatRequest) chatBox.current?.scrollIntoView({ block: "start" });
  }, [chatRequest]);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setNotice(null);
    try {
      await action();
      await refresh();
    } catch (failure) {
      setNotice((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const customer = data?.customer ?? "C30";

  async function become(role: string, ref: string, senior = false, turns: string[] = []) {
    // A scenario starts a new conversation. Changing role or customer picks up the old one.
    const fresh = turns.length > 0;
    if (fresh || ref !== customer) {
      setCaseId(null); // the open trace belongs to the previous conversation
      setTalk(null);
    }
    await api("/api/persona", "POST", { role, customer: ref, senior, fresh });
    // Read the new identity before changing the script, so the chat remounts once.
    const next = await api<Dashboard>("/api/dashboard");
    setReviewing(null);
    // A customer cannot open someone else's trace that a reviewer left on screen.
    if (!next.cases.some((item) => item.case_id === caseId)) setCaseId(null);
    if (fresh) setScript((current) => ({ id: current.id + 1, turns }));
    setData(next);
  }

  async function openWorkspace() {
    await api("/api/session", "POST");
    signedIn.current = true;
    setReviewing(null);
    setOpenOrder(null);
    setCaseId(null);
    setTalk(null);
    setScript((current) => ({ id: current.id + 1, turns: [] }));
  }
  const start = () => run(openWorkspace);

  async function reset() {
    setBusy(true);
    setResetError(null);
    try {
      await openWorkspace();
      await refresh();
      setConfirmReset(false);
      setNotice("A fresh demo workspace is ready.");
    } catch (failure) {
      setResetError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  // After a reload the server's conversation says which case was being talked about.
  const restore = useCallback((last: ChatReply) => {
    setCaseId((current) => current ?? last.case_id);
    setTalk((current) => current ?? { caseId: last.case_id, decision: last.decision });
  }, []);

  if (!data) {
    return (
      <main>
        <Header config={config} />
        <div className="mx-auto max-w-2xl px-4 py-10">
          {!loaded ? (
            <div role="status" className="space-y-3">
              <span className="sr-only">Loading your demo…</span>
              <Skeleton className="h-10 w-2/3" />
              <Skeleton className="h-48" />
            </div>
          ) : (
            <section className="rounded-card border border-line bg-surface p-6 shadow-card sm:p-8">
              <Logo className="h-11 w-11" />
              <h2 className="mt-4 font-display text-2xl font-extrabold tracking-tight">
                Open your private workspace
              </h2>
              <p className="mt-1 text-sm text-muted">
                Each visitor gets a separate workspace. Nothing is shared and no real money moves.
              </p>
              <ul className="my-5 space-y-3">
                {PROMISES.map(([icon, text]) => (
                  <li key={text} className="flex items-center gap-3 text-sm">
                    <span className="rounded-lg bg-brand-soft p-2 text-brand">
                      <Icon name={icon} />
                    </span>
                    {text}
                  </li>
                ))}
              </ul>
              <div className="flex flex-wrap items-center gap-3">
                <button type="button" className={button} disabled={busy} onClick={start}>
                  {busy ? "Preparing your data…" : "Start a private demo"}
                  <Icon name="arrow" />
                </button>
                <SystemStatus />
              </div>
              {notice && (
                <p role="alert" className="mt-4 rounded-xl bg-danger-soft p-3 text-sm text-danger">
                  {notice}
                </p>
              )}
            </section>
          )}
        </div>
      </main>
    );
  }

  const reviewer = data.role === "REVIEWER";
  const role = reviewer ? (data.senior ? "senior" : "reviewer") : "customer";
  const person = config?.customers.find((item) => item.ref === customer);
  const who = person ? `${person.name} (${customer})` : customer;
  const current = data.cases.find((item) => item.case_id === talk?.caseId);

  const executed = data.refunds.filter((row) => Number(row.executed) > 0).length;
  const paid = data.refunds.reduce((sum, row) => sum + Number(row.executed), 0);
  const unsettled = outcomes(data.refunds);
  const awaiting = data.refunds.filter((row) => row.status === "AWAITING_APPROVAL").length;
  const open = data.cases.filter((item) => !CLOSED.has(item.state)).length;
  const escalated = data.cases.filter((item) => item.state === "ESCALATED").length;
  const queue = data.approvals?.length ?? 0;

  return (
    <main>
      <Header config={config} />
      <div className="mx-auto max-w-7xl space-y-4 px-4 py-5">
        <Stats
          items={[
            reviewer
              ? { label: "Awaiting approval", value: String(queue), hint: "quotes in your queue", icon: "clock", tone: queue ? "warning" : "neutral" }
              : { label: "Your orders", value: String(data.orders.length), hint: who, icon: "inbox", tone: "info" },
            { label: reviewer ? "Paid out" : "Refunded to you", value: rupees(paid), hint: `${executed} refunds executed`, icon: "rupee", tone: "success" },
            reviewer
              ? { label: "Reconciling", value: String(unsettled.open), hint: unsettled.hint, icon: "refresh", tone: unsettled.open ? "warning" : "neutral" }
              : { label: "Refund requests", value: String(data.refunds.length), hint: `${awaiting} awaiting approval`, icon: "chat", tone: awaiting ? "warning" : "info" },
            { label: "Open cases", value: String(open), hint: `${escalated} escalated to a person`, icon: "scale", tone: escalated ? "danger" : "neutral" },
          ]}
        />

        <div className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-card border border-line bg-surface p-3 text-sm shadow-card">
          <div role="group" aria-label="Acting as" className="flex flex-wrap gap-1 rounded-xl bg-sunken p-1">
            {ROLES.map(([value, label]) => (
              <button
                key={value}
                type="button"
                aria-pressed={role === value}
                disabled={busy}
                onClick={() =>
                  void run(() =>
                    become(value === "customer" ? "CUSTOMER" : "REVIEWER", customer, value === "senior"),
                  )
                }
                className={cx(
                  "rounded-lg px-3 py-1.5 font-semibold transition-colors",
                  role === value ? "bg-surface text-brand shadow-sm" : "text-ink/70 hover:text-ink",
                )}
              >
                {label}
              </button>
            ))}
          </div>
          <label className="flex w-full min-w-0 items-center gap-2 sm:w-auto">
            <span className="font-semibold">Customer</span>
            <select
              className={`${field} min-w-0 flex-1`}
              value={customer}
              disabled={busy}
              onChange={(event) => void run(() => become("CUSTOMER", event.target.value))}
            >
              {config?.customers.map((item) => (
                <option key={item.ref} value={item.ref}>
                  {item.ref}: {item.name} ({humanize(item.tier)})
                </option>
              ))}
            </select>
          </label>
          <label className="flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              role="switch"
              className="peer sr-only"
              checked={data.chaos_enabled}
              onChange={(event) =>
                void run(() => api("/api/chaos", "PUT", { enabled: event.target.checked }))
              }
            />
            <span
              aria-hidden="true"
              className="relative h-5 w-9 rounded-full bg-muted transition-colors after:absolute after:left-0.5 after:top-0.5 after:h-4 after:w-4 after:rounded-full after:bg-white after:shadow after:transition-transform peer-checked:bg-warning peer-checked:after:translate-x-4 peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-brand"
            />
            <span className="font-semibold">Chaos mode</span>
            <span className="text-muted">scripted provider failures</span>
          </label>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <span className="text-muted">
              Demo date {formatDate(data.business_date)}
              {data.expires_at && ` · saved until ${formatDateTime(data.expires_at)}`}
            </span>
            {reviewer && (
              <button
                type="button"
                className={secondary}
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    const done = await api<{ settled: number }>("/api/reconcile", "POST");
                    setNotice(`Reconciliation settled ${done.settled} pending refund(s).`);
                  })
                }
              >
                <Icon name="refresh" />
                Reconcile now
              </button>
            )}
            <button
              type="button"
              className={secondary}
              disabled={busy}
              onClick={() => {
                setResetError(null);
                setConfirmReset(true);
              }}
            >
              Reset demo data
            </button>
          </div>
        </div>

        <nav aria-label="Main tasks" className="flex flex-wrap gap-2">
          <a href="#chat" className={secondary}>
            <Icon name="chat" /> Get help with an order
          </a>
          <Link href="/test-order" className={button}>
            <Icon name="arrow" /> Create a test order
          </Link>
          <a href="#records" className={secondary}>
            <Icon name="search" /> Find and filter orders
          </a>
          <Link href="/evals" className={secondary}>
            <Icon name="check" /> Evaluation results
          </Link>
        </nav>

        {config && (
          <Scenarios
            config={config}
            disabled={busy}
            onPick={(preset) =>
              void run(async () => {
                if (preset.title.startsWith("Chaos")) {
                  await api("/api/chaos", "PUT", { enabled: true });
                }
                await become("CUSTOMER", preset.customer, false, preset.turns);
                setChatRequest((count) => count + 1);
              })
            }
          />
        )}

        {problem && <ErrorBanner message={problem} onRetry={() => void refresh()} />}

        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
          <div ref={chatBox} id="chat" className="scroll-mt-20 space-y-4">
            {current && <CaseProgress item={current} decision={talk?.decision} />}
            <Chat
              key={`${script.id}:${customer}`}
              script={script.turns}
              who={who}
              onRestore={restore}
              beforeSend={async () => {
                if (reviewer) {
                  await become("CUSTOMER", customer);
                  await refresh();
                }
              }}
              onReply={(reply) => {
                setCaseId(reply.case_id);
                setTalk({ caseId: reply.case_id, decision: reply.decision });
                void refresh();
              }}
              onReview={(quoteId) =>
                void run(async () => {
                  await become("REVIEWER", customer);
                  setReviewing(quoteId);
                })
              }
            />
            <Claims
              role={data.role}
              claims={data.claims}
              onChange={(message) => {
                setNotice(message);
                void refresh();
              }}
            />
            {caseId && (
              <div ref={traceBox} tabIndex={-1} className="scroll-mt-20">
                <TracePanel key={caseId} caseId={caseId} tick={tick} />
              </div>
            )}
            <MetricsPanel tick={tick} />
          </div>
          {/* On one column a reviewer's queue comes before the chat. */}
          <div id="records" className={cx("scroll-mt-20 space-y-4", reviewer && "order-first lg:order-none")}>
            {reviewer && (
              <>
                <Approvals
                  items={data.approvals ?? []}
                  openId={reviewing}
                  onOpen={setReviewing}
                  onChange={(message) => {
                    setNotice(message);
                    void refresh();
                  }}
                />
                <IntegrityBanner integrity={data.integrity ?? {}} />
              </>
            )}
            <Records
              key={data.role}
              data={data}
              onOpenOrder={setOpenOrder}
              onTrace={(id) => {
                setCaseId(id);
                setTraceRequest((count) => count + 1);
              }}
            />
          </div>
        </div>
      </div>

      {openOrder && (
        <OrderDetail
          orderNumber={openOrder}
          role={data.role}
          onClose={() => {
            setOpenOrder(null);
            void refresh();
          }}
        />
      )}
      {confirmReset && (
        <ConfirmDialog
          title="Reset the demo data?"
          confirmLabel="Reset and start fresh"
          busy={busy}
          error={resetError}
          onConfirm={() => void reset()}
          onCancel={() => setConfirmReset(false)}
        >
          <p>You will get a new private workspace with the original sample data.</p>
          <p>
            Your test orders, delivery notes, conversations, approvals and refunds in this workspace
            will no longer be reachable. This cannot be undone.
          </p>
          <p>Only your own copy is affected. No one else&rsquo;s data changes.</p>
        </ConfirmDialog>
      )}

      {/* Always present, so that screen readers announce what appears inside it. */}
      <div role="status" className="fixed bottom-4 right-4 z-50 max-w-[calc(100vw-2rem)]">
        {notice && (
          <div className="rise flex items-center gap-3 rounded-xl on-charcoal bg-charcoal px-4 py-3 text-sm font-semibold text-white shadow-pop">
            <Icon name="info" className="h-4 w-4 text-brand-line" />
            <span>{notice}</span>
            <button type="button" aria-label="Dismiss" onClick={() => setNotice(null)}>
              <Icon name="close" />
            </button>
          </div>
        )}
      </div>
    </main>
  );
}
