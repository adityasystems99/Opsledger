"use client";

import { useEffect, useRef, useState } from "react";

import { api, rupees, type ChatReply, type ConversationTurn } from "@/lib/api";

import { Breakdown } from "./Breakdown";
import { Evidence } from "./Evidence";
import { Icon, Logo } from "./icons";
import { Badge, EmptyState, ErrorBanner, Panel, Skeleton, button, field, quiet } from "./ui";

type Line = { author: "you" | "agent"; text: string; reply?: ChatReply };

/** The transcript is the server's, so it survives a reload and a change of customer. */
function linesOf(turns: ConversationTurn[]): Line[] {
  return turns.flatMap((turn): Line[] => [
    { author: "you", text: turn.message },
    ...(turn.reply ? [{ author: "agent" as const, text: turn.reply.reply, reply: turn.reply }] : []),
  ]);
}

export function Chat({
  script,
  who,
  beforeSend,
  onReply,
  onReview,
  onRestore,
}: {
  script: string[];
  who: string;
  beforeSend: () => Promise<void>;
  onReply: (reply: ChatReply) => void;
  onReview: (quoteId: string) => void;
  onRestore: (last: ChatReply) => void;
}) {
  const [lines, setLines] = useState<Line[] | null>(null); // null while loading
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const restored = useRef(onRestore);
  const list = useRef<HTMLOListElement>(null);
  const [text, setText] = useState(script[0] ?? "");
  const [queue, setQueue] = useState(script.slice(1));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api<{ turns: ConversationTurn[] }>("/api/conversation")
      .then(({ turns }) => {
        if (cancelled) return;
        setLines(linesOf(turns));
        setLoadError(null);
        const last = turns.findLast((turn) => turn.reply)?.reply;
        if (last) restored.current(last);
      })
      .catch((failure: Error) => {
        if (!cancelled) setLoadError(failure.message);
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" });
  }, [lines]);

  async function send(event: React.FormEvent) {
    event.preventDefault();
    const message = text.trim();
    if (!message || busy || lines === null) return;
    setBusy(true);
    setError(null);
    setLines((current) => [...(current ?? []), { author: "you", text: message }]);
    try {
      await beforeSend();
      const reply = await api<ChatReply>("/api/chat", "POST", { message });
      setLines((current) => [...(current ?? []), { author: "agent", text: reply.reply, reply }]);
      setText(queue[0] ?? "");
      setQueue(queue.slice(1));
      onReply(reply);
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel title="Complaint resolution" description={`Speaking as ${who}`}>
      <ol ref={list} className="mb-3 max-h-[34rem] min-h-40 space-y-3 overflow-y-auto" aria-live="polite">
        {lines === null && !loadError && (
          <li role="status">
            <span className="sr-only">Loading your conversation…</span>
            <Skeleton className="h-24" />
          </li>
        )}
        {loadError && (
          <li>
            <ErrorBanner message={loadError} onRetry={() => setAttempt((n) => n + 1)} />
          </li>
        )}
        {lines?.length === 0 && (
          <li>
            <EmptyState icon="chat" title="No messages yet">
              Describe a problem with an order in your own words, or start a guided scenario above.
            </EmptyState>
          </li>
        )}
        {lines?.map((line, index) =>
          line.author === "you" ? (
            <li
              key={index}
              className="rise ml-10 rounded-2xl rounded-br-md bg-ink p-3 text-sm text-white"
            >
              <p className="whitespace-pre-wrap">{line.text}</p>
            </li>
          ) : (
            <li key={index} className="rise mr-4 flex gap-2.5">
              <Logo className="mt-1 h-7 w-7" />
              <div className="min-w-0 flex-1 rounded-2xl rounded-tl-md border border-line bg-canvas p-3 text-sm">
                <p className="whitespace-pre-wrap">{line.text}</p>
                {line.reply?.quote && (
                  <div className="mt-3">
                    <Breakdown quote={line.reply.quote} />
                  </div>
                )}
                {line.reply && line.reply.citations.length > 0 && (
                  <Evidence ids={line.reply.citations} />
                )}
                {line.reply && (
                  <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
                    <Badge value={line.reply.case_state} />
                    {line.reply.decision && <Badge value={line.reply.decision} />}
                    {line.reply.amount && (
                      <strong className="text-sm tabular-nums">{rupees(line.reply.amount)}</strong>
                    )}
                    {line.reply.quote_id && (
                      <button
                        type="button"
                        className={quiet}
                        onClick={() => onReview(line.reply!.quote_id!)}
                      >
                        Switch to reviewer to approve
                        <Icon name="arrow" />
                      </button>
                    )}
                  </div>
                )}
              </div>
            </li>
          ),
        )}
        {busy && (
          <li role="status" className="mr-4 flex items-center gap-2.5 text-sm text-muted">
            <Logo className="h-7 w-7" />
            <span aria-hidden="true" className="flex gap-1">
              {[0, 150, 300].map((delay) => (
                <span
                  key={delay}
                  className="h-1.5 w-1.5 animate-bounce rounded-full bg-brand"
                  style={{ animationDelay: `${delay}ms` }}
                />
              ))}
            </span>
            Checking the order and policies…
          </li>
        )}
      </ol>
      {error && (
        <p role="alert" className="mb-2 rounded-xl bg-danger-soft p-3 text-sm text-danger">
          {error}
        </p>
      )}
      <form onSubmit={send} className="flex gap-2">
        <input
          aria-label="Your message"
          placeholder="Describe a problem with an order…"
          className={`${field} min-w-0 flex-1`}
          maxLength={1000}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <button className={button} disabled={busy || lines === null || !text.trim()}>
          Send
        </button>
      </form>
    </Panel>
  );
}
