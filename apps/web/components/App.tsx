"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError, type Config, type Dashboard } from "@/lib/api";

import { Approvals } from "./Approvals";
import { Chat } from "./Chat";
import { Claims } from "./Claims";
import { Records } from "./Records";
import { SystemStatus } from "./SystemStatus";
import { TracePanel } from "./TracePanel";
import { button, field, secondary } from "./ui";

const REFRESH_MS = 4_000;

export function App() {
  const [config, setConfig] = useState<Config | null>(null);
  const [data, setData] = useState<Dashboard | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [script, setScript] = useState<{ id: number; turns: string[] }>({ id: 0, turns: [] });
  const [caseId, setCaseId] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  // Null until the API has said whether this browser has a session. It may still be waking up,
  // so every refresh asks again until it answers.
  const signedIn = useRef<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [reviewing, setReviewing] = useState<string | null>(null);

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
    const timer = setInterval(refresh, REFRESH_MS);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [refresh]);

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
    // A scenario or another customer starts a new conversation. A change of role does not.
    const fresh = ref !== customer || turns.length > 0;
    if (fresh) setCaseId(null); // the open trace belongs to the previous conversation
    await api("/api/persona", "POST", { role, customer: ref, senior, fresh });
    // Read the new identity before changing the script, so the chat remounts once.
    const next = await api<Dashboard>("/api/dashboard");
    setReviewing(null);
    if (fresh) {
      window.sessionStorage.removeItem(`opsledger.chat.${ref}`);
      setScript((current) => ({ id: current.id + 1, turns }));
    }
    setData(next);
  }

  const start = () =>
    run(async () => {
      await api("/api/session", "POST");
      signedIn.current = true;
      window.sessionStorage.clear();
      setReviewing(null);
      setCaseId(null);
      setScript((current) => ({ id: current.id + 1, turns: [] }));
    });

  const header = (
    <header className="space-y-1">
      <h1 className="font-serif text-4xl">Live platform</h1>
      <p className="text-sm text-ink/65">
        Complaint resolution where the model understands and explains, rules decide the money,
        and a person approves it. All data is synthetic.
      </p>
      {config && !config.live_model && (
        <p className="rounded-md bg-amber-100 p-2 text-sm text-amber-900">
          No language-model key is configured: replies come from the built-in rule-based
          interpreter ({config.model}). Eligibility, approval and execution work the same way.
        </p>
      )}
    </header>
  );

  if (!data && !loaded) {
    return (
      <main className="mx-auto max-w-xl space-y-4 p-8">
        {header}
        <p role="status">Loading your demo…</p>
      </main>
    );
  }

  if (!data) {
    return (
      <main className="mx-auto max-w-xl space-y-4 p-8">
        {header}
        <SystemStatus />
        <button className={button} disabled={busy} onClick={start}>
          {busy ? "Preparing your data…" : "Start a private demo"}
        </button>
        {notice && <p role="alert">{notice}</p>}
      </main>
    );
  }

  const reviewer = data.role === "REVIEWER";
  return (
    <main className="mx-auto max-w-6xl space-y-4 p-4 md:p-8">
      {header}
      <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-line bg-paper p-3 text-sm">
        <label>
          Acting as{" "}
          <select
            className={field}
            value={reviewer ? (data.senior ? "senior" : "reviewer") : customer}
            onChange={(event) => {
              const value = event.target.value;
              const staff = value === "reviewer" || value === "senior";
              void run(() =>
                become(staff ? "REVIEWER" : "CUSTOMER", staff ? customer : value, value === "senior"),
              );
            }}
          >
            <option value="reviewer">Reviewer</option>
            <option value="senior">Senior reviewer</option>
            {config?.customers.map((item) => (
              <option key={item.ref} value={item.ref}>
                Customer {item.ref}: {item.name} ({item.tier})
              </option>
            ))}
          </select>
        </label>
        <label>
          Test scenario{" "}
          <select
            className={field}
            value=""
            onChange={(event) => {
              const preset = config?.presets[Number(event.target.value)];
              if (!preset) return;
              void run(async () => {
                if (preset.title.startsWith("Chaos")) {
                  await api("/api/chaos", "PUT", { enabled: true });
                }
                await become("CUSTOMER", preset.customer, false, preset.turns);
              });
            }}
          >
            <option value="">Choose…</option>
            {config?.presets.map((preset, index) => (
              <option key={preset.title} value={index}>
                {preset.title}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1">
          <input
            type="checkbox"
            checked={data.chaos_enabled}
            onChange={(event) =>
              void run(() => api("/api/chaos", "PUT", { enabled: event.target.checked }))
            }
          />
          Chaos Mode (scripted provider failures)
        </label>
        {reviewer && (
          <button
            className={secondary}
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const done = await api<{ settled: number }>("/api/reconcile", "POST");
                setNotice(`Reconciliation settled ${done.settled} pending refund(s).`);
              })
            }
          >
            Reconcile now
          </button>
        )}
        <button className={secondary} disabled={busy} onClick={start}>
          Reset demo data
        </button>
        <span className="text-ink/55">Business date {data.business_date}</span>
      </div>
      {(notice ?? problem) && (
        <p role="status" className="rounded-md bg-sky-100 p-2 text-sm text-sky-900">
          {notice ?? problem}
        </p>
      )}

      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
        <div className="space-y-4">
          {reviewer && (
            <Approvals
              items={data.approvals ?? []}
              openId={reviewing}
              onOpen={setReviewing}
              onChange={(message) => {
                setNotice(message);
                void refresh();
              }}
            />
          )}
          <Chat
            key={`${script.id}:${customer}`}
            storageKey={`opsledger.chat.${customer}`}
            script={script.turns}
            beforeSend={async () => {
              if (reviewer) {
                await become("CUSTOMER", customer);
                await refresh();
              }
            }}
            onReply={(reply) => {
              setCaseId(reply.case_id);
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
          {caseId && <TracePanel caseId={caseId} tick={tick} />}
        </div>
        <Records data={data} onTrace={setCaseId} />
      </div>
    </main>
  );
}
