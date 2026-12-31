"use client";

import { useState } from "react";

import { api, rupees, type ChatReply } from "@/lib/api";

import { Badge, Panel, button, field } from "./ui";

type Line = { author: "you" | "agent"; text: string; reply?: ChatReply };

export function Chat({
  script,
  beforeSend,
  onReply,
  onReview,
}: {
  script: string[];
  beforeSend: () => Promise<void>;
  onReply: (reply: ChatReply) => void;
  onReview: (quoteId: string) => void;
}) {
  const [lines, setLines] = useState<Line[]>([]);
  const [text, setText] = useState(script[0] ?? "");
  const [queue, setQueue] = useState(script.slice(1));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
      <ol className="mb-3 max-h-96 space-y-2 overflow-y-auto" aria-live="polite">
        {lines.length === 0 && (
          <li className="text-sm text-slate-500">
            Describe a problem with an order, or pick a test scenario above.
          </li>
        )}
        {lines.map((line, index) => (
          <li
            key={index}
            className={`rounded-md p-3 text-sm ${line.author === "you" ? "ml-8 bg-slate-900 text-white" : "mr-8 bg-slate-100"}`}
          >
            <p className="whitespace-pre-wrap">{line.text}</p>
            {line.reply && (
              <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                <Badge value={line.reply.case_state} />
                {line.reply.decision && <Badge value={line.reply.decision} />}
                {line.reply.amount && <strong>{rupees(line.reply.amount)}</strong>}
                {line.reply.citations.map((id) => (
                  <code key={id} className="rounded bg-white px-1">
                    {id}
                  </code>
                ))}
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
        {busy && <li className="text-sm text-slate-500">Checking the order and policies…</li>}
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
