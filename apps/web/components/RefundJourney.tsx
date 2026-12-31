"use client";

import { useCallback, useEffect, useState } from "react";

import {
  api,
  rupees,
  type Approval,
  type ChatReply,
  type Dashboard,
  type Eligibility,
  type OrderDetail as Detail,
} from "@/lib/api";
import { OUTCOME_TEXT, latestRefund, outcomeOf, type Outcome } from "@/lib/refunds";

import { Approvals } from "./Approvals";
import { EligibilityCheck, type Answers } from "./EligibilityCheck";
import { ConfirmDialog } from "./Modal";
import { OrderDetail } from "./OrderDetail";
import { TracePanel } from "./TracePanel";
import { Badge, Code, ErrorBanner, Panel, Skeleton, button, cx, secondary } from "./ui";

const TONE: Record<Outcome, string> = {
  waiting: "bg-warning-soft text-warning-strong",
  pending: "bg-warning-soft text-warning-strong",
  succeeded: "bg-success-soft text-success",
  failed: "bg-danger-soft text-danger",
  declined: "bg-sunken text-ink",
};

type Retry = { status: string; reason: string | null; provider_payments: number };

/** Check, request, approve and settle one test order's refund. Every state shown comes from
    the server, so a reload returns to the same step. */
export function RefundJourney({
  orderNumber,
  customer,
  firstReason,
  onChanged,
}: {
  orderNumber: string;
  customer: string;
  firstReason?: string;
  onChanged: () => void;
}) {
  const [order, setOrder] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [decision, setDecision] = useState<{
    reason: string;
    answers: Answers;
    result: Eligibility;
  } | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const [retry, setRetry] = useState<Retry | null>(null);
  const [review, setReview] = useState<Approval | null>(null);
  const [reviewOpen, setReviewOpen] = useState<string | null>(null);
  const [details, setDetails] = useState(false);
  const [tick, setTick] = useState(0);

  const load = useCallback(() => {
    api<Detail>(`/api/orders/${orderNumber}`)
      .then((found) => {
        setOrder(found);
        setError(null);
        setTick((n) => n + 1);
      })
      .catch((failure: Error) => setError(failure.message));
  }, [orderNumber]);

  useEffect(load, [load]);

  const persona = (role: "CUSTOMER" | "REVIEWER", senior = false) =>
    api("/api/persona", "POST", { role, customer, senior });

  async function run(action: () => Promise<void>, tellPage = true) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
      load();
      if (tellPage) onChanged();
    }
  }

  if (!order) {
    return error ? (
      <ErrorBanner message={error} onRetry={load} />
    ) : (
      <div role="status">
        <span className="sr-only">Loading the order…</span>
        <Skeleton className="h-40" />
      </div>
    );
  }

  const refund = latestRefund(order.refunds);
  const outcome = refund ? outcomeOf(refund) : null;
  const canAsk = !refund || outcome === "declined";
  const quotable = decision && ["ELIGIBLE", "PARTIAL"].includes(decision.result.decision);

  const openReview = (senior: boolean) =>
    void run(async () => {
      await persona("REVIEWER", senior);
      const data = await api<Dashboard>("/api/dashboard");
      const found = data.approvals?.find((item) => item.quote_id === refund?.quote_id);
      if (!found) {
        await persona("CUSTOMER");
        throw new Error("This quote is no longer waiting for a decision.");
      }
      setReview(found);
      setReviewOpen(found.quote_id);
      // The page is not told: it would see a reviewer and replace this panel, pop-up and all.
    }, false);

  const closeReview = () =>
    void run(async () => {
      setReview(null);
      setReviewOpen(null);
      await persona("CUSTOMER");
    });

  return (
    <div className="space-y-4">
      {error && <ErrorBanner message={error} onRetry={load} />}
      <Panel
        title={`2. Check the refund · ${order.order_number}`}
        description="A read-only preview from the rules engine, with the clauses it used."
        actions={
          <button type="button" className={secondary} onClick={() => setDetails(true)}>
            Order details
          </button>
        }
      >
        <p className="mb-3 flex flex-wrap items-center gap-2 text-sm">
          <Badge value={order.status} />
          {order.items.map((item) => `${item.quantity} × ${item.name}`).join(", ")} ·{" "}
          <strong>{rupees(order.total)}</strong>
        </p>
        <EligibilityCheck
          orderNumber={order.order_number}
          firstReason={firstReason}
          onDecision={(reason, result, answers) =>
            setDecision(result ? { reason, result, answers } : null)
          }
        />
      </Panel>

      <Panel title="3. Request it" description="Your confirmation creates a quote. No money moves.">
        {canAsk ? (
          <>
            <button
              type="button"
              className={button}
              disabled={busy || !quotable}
              onClick={() => setConfirming(true)}
            >
              Request this refund
            </button>
            {!quotable && (
              <p className="mt-2 text-sm text-muted">
                Preview a decision first. The button is enabled when the rules find something to
                refund.
              </p>
            )}
          </>
        ) : (
          <p className="text-sm text-muted">
            Requested: <Code>{refund!.number}</Code> for <strong>{rupees(refund!.amount)}</strong>.
          </p>
        )}
        {said && (
          <p role="status" className="mt-3 rounded-xl border border-line bg-canvas p-3 text-sm">
            {said}
          </p>
        )}
      </Panel>

      <Panel title="4. Approve" description="A person approves the exact quote before anything is paid.">
        {outcome === "waiting" && !review ? (
          <div className="flex flex-wrap gap-2">
            <button type="button" className={button} disabled={busy} onClick={() => openReview(false)}>
              Review as reviewer
            </button>
            <button type="button" className={secondary} disabled={busy} onClick={() => openReview(true)}>
              Review as senior reviewer
            </button>
          </div>
        ) : (
          !review && (
            <p className="text-sm text-muted">
              {refund ? "The decision has been made." : "Nothing is waiting for approval yet."}
            </p>
          )
        )}
        {review && (
          <Approvals
            items={[review]}
            openId={reviewOpen}
            onOpen={(id) => (id ? setReviewOpen(id) : closeReview())}
            onChange={setSaid}
          />
        )}
      </Panel>

      <Panel title="5. Result" description="Success, pending reconciliation and failure are different states.">
        {!refund || !outcome ? (
          <p className="text-sm text-muted">No refund has been requested for this order.</p>
        ) : (
          <div className="space-y-3 text-sm">
            <div role="status" className={cx("rounded-xl p-3", TONE[outcome])}>
              <p className="font-display text-lg font-extrabold">{OUTCOME_TEXT[outcome].title}</p>
              <p>{OUTCOME_TEXT[outcome].text}</p>
            </div>
            <p>
              {rupees(refund.amount)} · provider attempts {refund.attempts} ·{" "}
              <strong>payments made {refund.provider_payments}</strong>
              {refund.provider_reference && (
                <>
                  {" "}
                  · <Code>{refund.provider_reference}</Code>
                </>
              )}
            </p>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className={secondary}
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    setRetry(
                      await api<Retry>(
                        `/api/test-orders/${order.order_number}/refunds/${refund.quote_id}/retry`,
                        "POST",
                      ),
                    );
                  })
                }
              >
                Send again (safe retry)
              </button>
              {outcome === "pending" && (
                <button
                  type="button"
                  className={button}
                  disabled={busy}
                  onClick={() =>
                    void run(async () => {
                      await persona("REVIEWER");
                      try {
                        await api("/api/reconcile", "POST");
                      } finally {
                        await persona("CUSTOMER");
                      }
                    })
                  }
                >
                  Reconcile now (as reviewer)
                </button>
              )}
            </div>
            {retry && (
              <p role="status" className="rounded-xl border border-line bg-canvas p-3">
                Retry answered <Badge value={retry.status} />
                {retry.reason ? ` ${retry.reason}.` : ""} Payments made for this refund:{" "}
                <strong>{retry.provider_payments}</strong>.
              </p>
            )}
          </div>
        )}
      </Panel>

      {refund?.case_id && <TracePanel key={refund.case_id} caseId={refund.case_id} tick={tick} />}

      {confirming && decision && (
        <ConfirmDialog
          title="Request this refund?"
          confirmLabel="Confirm request"
          busy={busy}
          onCancel={() => setConfirming(false)}
          onConfirm={() =>
            void run(async () => {
              const reply = await api<ChatReply>(
                `/api/test-orders/${order.order_number}/refund-request`,
                "POST",
                { reason: decision.reason, ...decision.answers },
              );
              setSaid(reply.reply);
              setRetry(null);
              setConfirming(false);
            })
          }
        >
          <p>
            <strong>{rupees(decision.result.amount)}</strong> on {order.order_number} will be put in
            the reviewer&rsquo;s queue. Nothing is paid until it is approved.
          </p>
          <p>Policy: {decision.result.citations.join(", ")}</p>
        </ConfirmDialog>
      )}
      {details && (
        <OrderDetail
          orderNumber={order.order_number}
          role="CUSTOMER"
          onClose={() => {
            setDetails(false);
            load();
          }}
        />
      )}
    </div>
  );
}
