"use client";

import { useCallback, useEffect, useState } from "react";

import { api, ApiError, type Config, type Dashboard } from "@/lib/api";

import { NewOrderForm } from "./NewOrderForm";
import { RefundJourney } from "./RefundJourney";
import { SystemStatus } from "./SystemStatus";
import { Badge, EmptyState, ErrorBanner, Panel, Skeleton, button, cx, field, secondary } from "./ui";

// The two seeded chaos orders, who owns them and what goes wrong with each.
const CHAOS = [
  ["ORD-CHAOS-503", "C09", "CHANGE_OF_MIND", "Provider returns 503 twice, then succeeds"],
  ["ORD-CHAOS-TIMEOUT", "C11", "CANCELLATION", "The refund reply is lost after cancelling"],
] as const;

export function TestOrder() {
  const [config, setConfig] = useState<Config | null>(null);
  const [data, setData] = useState<Dashboard | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const found = await api<Config>("/api/config");
      setConfig(found);
      if (found.session) setData(await api<Dashboard>("/api/dashboard"));
      else setData(null);
      setError(null);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) setData(null);
      else setError((failure as Error).message);
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    const first = setTimeout(() => {
      // The chosen order is kept in the address, so a reload does not lose it.
      setSelected(new URLSearchParams(window.location.search).get("order"));
      void refresh();
    }, 0);
    return () => clearTimeout(first);
  }, [refresh]);

  function choose(number: string | null) {
    setSelected(number);
    const query = number ? `?order=${encodeURIComponent(number)}` : "";
    window.history.replaceState(null, "", `${window.location.pathname}${query}`);
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      await refresh();
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const customer = data?.customer ?? "C30";
  const become = (ref: string) =>
    api("/api/persona", "POST", { role: "CUSTOMER", customer: ref });
  const chaos = CHAOS.find(([number]) => number === selected);
  const mine = data?.orders.filter((order) => order.test_order) ?? [];

  return (
    <main>
      <header className="on-charcoal border-b-4 border-brand bg-charcoal text-white">
        <div className="mx-auto max-w-3xl px-4 py-8">
          <p className="text-xs font-bold uppercase tracking-[0.18em] text-brand-line">
            Guided workflow
          </p>
          <h1 className="mt-1 font-display text-3xl font-extrabold tracking-tight">Test order</h1>
          <p className="mt-2 text-sm text-white/75">
            Create an order, preview the decision, confirm, approve and settle it. Everything is
            synthetic and stays in your private workspace; the payment provider is simulated.
          </p>
        </div>
      </header>

      <div className="mx-auto max-w-3xl space-y-4 px-4 py-5">
        {error && <ErrorBanner message={error} onRetry={() => void refresh()} />}
        {!loaded && (
          <div role="status">
            <span className="sr-only">Loading…</span>
            <Skeleton className="h-48" />
          </div>
        )}
        {loaded && !data && (
          <Panel title="Open your private workspace" description="It takes a few seconds.">
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                className={button}
                disabled={busy}
                onClick={() => void run(async () => void (await api("/api/session", "POST")))}
              >
                {busy ? "Preparing your data…" : "Start a private demo"}
              </button>
              <SystemStatus />
            </div>
          </Panel>
        )}
        {data && data.role !== "CUSTOMER" && (
          <Panel title="You are acting as a reviewer" description="Test orders are raised by a customer.">
            <button
              type="button"
              className={button}
              disabled={busy}
              onClick={() => void run(async () => void (await become(customer)))}
            >
              Continue as customer {customer}
            </button>
          </Panel>
        )}
        {data && config && data.role === "CUSTOMER" && (
          <>
            <Panel title="1. Choose or create" description="Test orders are numbered ORD-T- or ORD-CHAOS-.">
              <label className="mb-3 block text-sm font-semibold">
                Sample customer
                <select
                  className={`${field} mt-1 block w-full font-normal`}
                  value={customer}
                  disabled={busy}
                  onChange={(event) =>
                    void run(async () => {
                      choose(null);
                      await become(event.target.value);
                    })
                  }
                >
                  {config.customers.map((person) => (
                    <option key={person.ref} value={person.ref}>
                      {person.ref}: {person.name}
                    </option>
                  ))}
                </select>
              </label>
              {mine.length === 0 ? (
                <EmptyState icon="inbox" title="No test orders for this customer yet">
                  Create one below, or use a chaos order.
                </EmptyState>
              ) : (
                <ul className="flex flex-wrap gap-2" aria-label="Your test orders">
                  {mine.map((order) => (
                    <li key={order.order_number}>
                      <button
                        type="button"
                        aria-pressed={selected === order.order_number}
                        className={cx(secondary, selected === order.order_number && "!border-brand !text-brand")}
                        onClick={() => choose(order.order_number)}
                      >
                        {order.order_number}
                        {order.refund_status !== "NONE" && <Badge value={order.refund_status} />}
                      </button>
                    </li>
                  ))}
                </ul>
              )}

              <div className="mt-4 flex flex-wrap gap-2" role="group" aria-label="Chaos test orders">
                {CHAOS.map(([number, owner, , label]) => (
                  <button
                    key={number}
                    type="button"
                    className={secondary}
                    disabled={busy}
                    onClick={() =>
                      void run(async () => {
                        await api("/api/chaos", "PUT", { enabled: true });
                        await become(owner);
                        choose(number);
                      })
                    }
                  >
                    {label}
                  </button>
                ))}
              </div>

              <details className="mt-4 rounded-xl border border-line bg-canvas p-3" open={mine.length === 0}>
                <summary className="cursor-pointer text-sm font-semibold">Create a new test order</summary>
                <div className="mt-3">
                  <NewOrderForm
                    key={customer}
                    products={config.products}
                    onCreated={(number) => {
                      choose(number);
                      void refresh();
                    }}
                  />
                </div>
              </details>
            </Panel>

            {selected ? (
              <RefundJourney
                // By order only: the customer name arrives a moment later, and must not reset it.
                key={selected}
                orderNumber={selected}
                customer={customer}
                firstReason={chaos?.[2]}
                onChanged={() => void refresh()}
              />
            ) : (
              <Panel title="2–5. Check, request, approve, result">
                <p className="text-sm text-muted">Choose or create a test order to continue.</p>
              </Panel>
            )}
          </>
        )}
      </div>
    </main>
  );
}
