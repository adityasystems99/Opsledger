"use client";

import { useEffect, useRef, useState } from "react";

import { api, rupees, type ChatReply } from "@/lib/api";

import { Breakdown } from "./Breakdown";
import { Evidence } from "./Evidence";
import { Badge, Panel, button, field } from "./ui";

type Line = { author: "you" | "agent"; text: string; reply?: ChatReply };

// The transcript survives moving between pages; the server keeps the conversation itself.
function saved(key: string): Line[] {
  try {
    return JSON.parse(window.sessionStorage.getItem(key) ?? "[]") as Line[];
  } catch {
    return [];
  }
}

export function Chat({
  storageKey,
  script,
  beforeSend,
  onReply,
  onReview,
}: {
  storageKey: string;
  script: string[];
  beforeSend: () => Promise<void>;
  onReply: (reply: ChatReply) => void;
  onReview: (quoteId: string) => void;
}) {
  const [lines, setLines] = useState<Line[]>(() => saved(storageKey));
  const list = useRef<HTMLOListElement>(null);
  const [text, setText] = useState(script[0] ?? "");
  const [queue, setQueue] = useState(script.slice(1));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    window.sessionStorage.setItem(storageKey, JSON.stringify(lines));
    list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" });
  }, [lines, storageKey]);

  async function send(event: React.FormEvent) {
    event.preventDefault();
    const message = text.trim();
    if (!message || busy) return;
    setBusy(true);
    setError(null);
    setLines((current) => [...current, { author: "you", text: message }]);
    try {
      await beforeSend();
      const reply = await api<ChatReply>("/api/chat", "POST", { message });
      setLines((current) => [...current, { author: "agent", text: reply.reply, reply }]);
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
    <Panel title="Complaint resolution">
      <ol ref={list} className="mb-3 max-h-[32rem] space-y-2 overflow-y-auto" aria-live="polite">
        {lines.length === 0 && (
          <li className="rounded-xl border border-dashed border-line p-6 text-center text-sm text-ink/60">
            Describe a problem with an order, or pick a test scenario above.
          </li>
        )}
        {lines.map((line, index) => (
          <li
            key={index}
            className={`rise rounded-xl p-3 text-sm ${line.author === "you" ? "ml-8 bg-ink text-paper" : "mr-4 border border-line bg-ivory"}`}
          >
            <p className="whitespace-pre-wrap">{line.text}</p>
            {line.reply?.quote && (
              <div className="mt-2">
                <Breakdown quote={line.reply.quote} />
              </div>
            )}
            {line.reply && line.reply.citations.length > 0 && (
              <Evidence ids={line.reply.citations} />
            )}
            {line.reply && (
              <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                <Badge value={line.reply.case_state} />
                {line.reply.decision && <Badge value={line.reply.decision} />}
                {line.reply.amount && <strong>{rupees(line.reply.amount)}</strong>}
                {line.reply.quote_id && (
                  <button
                    type="button"
                    className="underline"
                    onClick={() => onReview(line.reply!.quote_id!)}
                  >
                    Switch to reviewer to approve
                  </button>
                )}
              </div>
            )}
          </li>
        ))}
        {busy && (
          <li role="status" className="mr-4 flex items-center gap-2 rounded-xl border border-line bg-ivory p-3 text-sm text-ink/60">
            <span aria-hidden="true" className="h-2 w-2 animate-ping rounded-full bg-rust" />
            Checking the order and policies…
          </li>
        )}
      </ol>
      {error && (
        <p role="alert" className="mb-2 rounded-md bg-rose-100 p-2 text-sm text-rose-900">
          {error}
        </p>
      )}
      <form onSubmit={send} className="flex gap-2">
        <input
          aria-label="Your message"
          className={`${field} flex-1`}
          maxLength={1000}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <button className={button} disabled={busy || !text.trim()}>
          Send
        </button>
      </form>
    </Panel>
  );
}
