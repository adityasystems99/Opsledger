"use client";

import { useState } from "react";

import { api, type Claim, type Role } from "@/lib/api";
import { humanize } from "@/lib/format";

import { Code, Panel, button, field } from "./ui";

export function Claims({
  role,
  claims,
  onChange,
}: {
  role: Role;
  claims: Claim[];
  onChange: (message: string) => void;
}) {
  if (claims.length === 0) return null;
  return (
    <Panel
      title="Damage claims waiting for evidence"
      description={
        role === "REVIEWER"
          ? "Record how many units the evidence supports."
          : "Describe your photo. This demo takes a description, not a file upload."
      }
    >
      <ul className="space-y-3">
        {claims.map((claim) => (
          <ClaimRow key={claim.claim_id} role={role} claim={claim} onChange={onChange} />
        ))}
      </ul>
    </Panel>
  );
}

function ClaimRow({
  role,
  claim,
  onChange,
}: {
  role: Role;
  claim: Claim;
  onChange: (message: string) => void;
}) {
  const [text, setText] = useState("");
  const [quantity, setQuantity] = useState(claim.claimed_quantity);
  const reviewer = role === "REVIEWER";

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    try {
      if (reviewer) {
        await api(`/api/claims/${claim.claim_id}/assess`, "POST", {
          supported_quantity: quantity,
          notes: text,
        });
        onChange(`Assessment recorded for ${claim.order_number}.`);
      } else {
        await api(`/api/claims/${claim.claim_id}/evidence`, "POST", { description: text });
        onChange(`Photo description attached to ${claim.order_number}.`);
      }
      setText("");
    } catch (failure) {
      onChange((failure as Error).message);
    }
  }

  return (
    <li className="rounded-xl border border-line bg-canvas p-3 text-sm">
      <p>
        <Code>{claim.order_number}</Code> · {claim.claimed_quantity} × {claim.item} claimed damaged
      </p>
      <p className="text-muted">&ldquo;{claim.description}&rdquo;</p>
      {claim.evidence.map((item, index) => (
        <p key={index} className="mt-1 text-xs">
          <strong>{humanize(item.type)}:</strong> {item.description}
        </p>
      ))}
      <form onSubmit={submit} className="mt-2 flex flex-wrap gap-2">
        {reviewer && (
          <input
            aria-label="Units the evidence supports"
            type="number"
            min={0}
            max={claim.claimed_quantity}
            className={`${field} w-20`}
            value={quantity}
            onChange={(event) => setQuantity(Number(event.target.value))}
          />
        )}
        <input
          aria-label={reviewer ? "Assessment notes" : "Describe your photo"}
          placeholder={reviewer ? "What the evidence shows" : "Describe your photo (demo)"}
          className={`${field} min-w-48 flex-1`}
          maxLength={300}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <button className={button} disabled={!text.trim()}>
          {reviewer ? "Record assessment" : "Attach evidence"}
        </button>
      </form>
    </li>
  );
}
