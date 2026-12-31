"use client";

import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Link from "next/link";
import { useEffect, useRef } from "react";

const PANELS = [
  {
    title: "Policy Intelligence",
    lead: "The clause that applied on the day of the order.",
    text: "Ten policy documents with real conflicts and a dated addendum. Supersession, priority and specificity decide precedence; what they cannot settle goes to a person. A question no clause answers gets “I don't know”.",
    chips: ["POL-01-A1.1 supersedes 2.1", "Citations on every decision"],
  },
  {
    title: "Decision Engine",
    lead: "Rules compute the money. The model does not.",
    text: "The language model reads the request and may call three tools: lookup_order, check_eligibility and execute_refund. Eligibility and every paisa come from a deterministic rules engine.",
    chips: ["₹1,532.82 − ₹99.00 = ₹1,433.82", "3 tools, 4 steps"],
  },
  {
    title: "Approval Gate",
    lead: "Nothing moves until a person says so.",
    text: "Approval is bound to the order, the amount and the exact quote, and can be used once. Claims of approval typed into the chat are recorded as security events.",
    chips: ["Single-use capability", "Senior review for large refunds"],
  },
  {
    title: "Transaction Reliability",
    lead: "A lost reply is pending, never failed.",
    text: "One idempotency key per refund, bounded retries with backoff, and reconciliation that asks the provider before sending again. Chaos Mode lets you watch it happen.",
    chips: ["503 → 503 → paid once", "Timeout → reconcile"],
  },
  {
    title: "Audit Intelligence",
    lead: "Every transaction leaves evidence.",
    text: "Append-only financial records and a hash-chained audit trail. Six integrity checks, including ledger balance and the chain itself, are shown to the reviewer.",
    chips: ["Append-only", "Hash-chained"],
  },
];

export function Showcase() {
  const root = useRef<HTMLElement>(null);
  const rail = useRef<HTMLDivElement>(null);

  useEffect(() => {
    gsap.registerPlugin(ScrollTrigger);
    const media = gsap.matchMedia();
    media.add("(min-width: 1024px) and (prefers-reduced-motion: no-preference)", () => {
      const track = rail.current;
      if (!track?.parentElement) return;
      const distance = () => track.scrollWidth - (track.parentElement?.clientWidth ?? 0);
      gsap.to(track, {
        x: () => -distance(),
        ease: "none",
        scrollTrigger: {
          trigger: root.current,
          pin: true,
          scrub: 0.5,
          start: "top top+=57",
          end: () => `+=${distance()}`,
          invalidateOnRefresh: true,
        },
      });
    });
    return () => media.revert();
  }, []);

  return (
    <section ref={root} aria-label="Capabilities" className="overflow-hidden border-y border-line bg-paper py-16">
      <div className="mx-auto max-w-6xl px-4">
        <h2 className="mb-8 font-serif text-3xl sm:text-4xl">Five places a refund can go wrong, closed.</h2>
        <div ref={rail} className="flex flex-col gap-5 lg:motion-safe:w-max lg:motion-safe:flex-row">
          {PANELS.map((panel, index) => (
            <article
              key={panel.title}
              className="flex shrink-0 flex-col rounded-2xl border border-line bg-ivory p-7 transition-colors hover:border-rust lg:motion-safe:w-[30rem]"
            >
              <p className="text-sm font-medium text-rust">
                0{index + 1} · {panel.title}
              </p>
              <h3 className="mt-3 font-serif text-2xl">{panel.lead}</h3>
              <p className="mt-3 leading-relaxed text-ink/75">{panel.text}</p>
              <ul className="mt-5 flex flex-wrap gap-2 text-xs">
                {panel.chips.map((chip) => (
                  <li key={chip} className="rounded-full border border-line bg-paper px-3 py-1">
                    {chip}
                  </li>
                ))}
              </ul>
              <Link href="/app" className="mt-6 text-sm font-medium underline decoration-rust underline-offset-4">
                Try it in the live platform
              </Link>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
