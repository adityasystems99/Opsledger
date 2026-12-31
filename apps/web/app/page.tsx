import Link from "next/link";

import { CurtainSection } from "@/components/landing/Curtain";
import { Flow } from "@/components/landing/Flow";
import { GlassOverlay } from "@/components/landing/GlassOverlay";
import { Showcase } from "@/components/landing/Showcase";
import { Icon, type IconName } from "@/components/icons";

const cta = "inline-flex items-center gap-2 rounded-xl px-5 py-3 text-sm font-bold transition";
const solid = `${cta} bg-white text-night hover:-translate-y-0.5 hover:shadow-pop`;
const outline = `${cta} border border-white/25 text-white hover:border-cyan hover:text-cyan`;

// Each figure is a property of this repository, not a usage or customer number.
const FACTS = [
  ["10", "policy documents, with real conflicts between them"],
  ["3", "agent tools: look up, check eligibility, refund"],
  ["6", "integrity checks, recomputed on every view"],
  ["15", "mandatory evaluation cases, run in CI"],
];

const RECORD = [
  ["Quoted", "₹1,433.82 · kettle less the pickup fee"],
  ["Cited", "POL-01-A1.1, POL-01-4.1"],
  ["Approved", "by a reviewer, with a reason"],
  ["Executed", "once, under one idempotency key"],
  ["Chained", "audit entry linked to the one before"],
];

const PRINCIPLES: [IconName, string, string][] = [
  ["lock", "The model proposes, the server decides", "Identity, amounts and approval never come from generated text."],
  ["alert", "Say what is unknown", "Unsupported questions escalate; unconfirmed refunds read as pending."],
  ["book", "Evidence before assertion", "Each decision stores its clauses, its amounts and who approved it."],
  ["refresh", "Failure is a normal input", "Retries are bounded, keys are stable, and reconciliation is built in."],
];

const SAFEGUARDS: [IconName, string, string][] = [
  ["shield", "Injection", "Order, carrier and account notes are scanned and never returned to the model."],
  ["user", "Authorization", "Customers see only their own orders; only a reviewer role can approve."],
  ["book", "Database", "The runtime role cannot update or delete ledger, approval or audit history."],
  ["clock", "Demo limits", "Rate limits, body limits and workspace caps protect the public demo."],
];

export default function Home() {
  return (
    <main>
      <GlassOverlay />
      <section data-surface="olive">
        <div className="mx-auto grid max-w-7xl items-center gap-12 px-4 pb-20 pt-16 lg:grid-cols-[1.25fr_1fr] lg:pt-24">
          <div className="rise">
            <p className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/10 px-3 py-1 text-xs font-bold uppercase tracking-[0.16em] text-cyan">
              <Icon name="shield" className="h-3.5 w-3.5" />
              Complaint resolution · Transaction safety
            </p>
            <h1 className="display-xl mt-6 font-display font-extrabold tracking-tight">
              Every transaction leaves <span className="text-(--accent)">evidence.</span>
            </h1>
            <p className="mt-6 max-w-xl text-lg leading-relaxed text-white/75">
              AI reads the complaint and explains the answer. Rules compute the money. A person
              approves it. OpsLedger keeps the proof of all three in one verifiable workflow.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/app" className={solid}>
                Open live platform
                <Icon name="arrow" />
              </Link>
              <a href="#architecture" className={outline}>
                Explore architecture
              </a>
            </div>
            <p className="mt-6 text-sm text-white/55">All data is synthetic. No real money moves.</p>
          </div>
          <figure className="paper rise rounded-card border border-white/15 bg-white p-6 text-ink shadow-2xl">
            <figcaption className="flex items-center justify-between gap-2">
              <span className="font-display text-sm font-bold">One refund, step by step</span>
              <span className="rounded-full bg-brand-soft px-2.5 py-0.5 text-xs font-semibold text-brand">
                Illustration
              </span>
            </figcaption>
            <ol className="mt-5 space-y-4">
              {RECORD.map(([name, detail]) => (
                <li key={name} className="flex gap-3 text-sm">
                  <span className="mt-0.5 flex h-6 w-6 items-center justify-center rounded-full bg-brand text-white">
                    <Icon name="check" className="h-3.5 w-3.5" />
                  </span>
                  <span>
                    <strong className="font-display">{name}</strong>
                    <span className="block text-muted">{detail}</span>
                  </span>
                </li>
              ))}
            </ol>
            <p className="mt-5 border-t border-line pt-3 text-xs text-muted">
              The kettle return scenario. Run it in the live platform to record your own.
            </p>
          </figure>
        </div>
      </section>

      <CurtainSection surface="sand" from="olive">
        <section aria-label="At a glance" className="mx-auto max-w-7xl px-4 pt-14">
          <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-card border border-line bg-line shadow-card lg:grid-cols-4">
            {FACTS.map(([figure, label]) => (
              <div key={label} className="flex flex-col-reverse justify-end bg-surface p-5">
                <dt className="text-sm text-muted">{label}</dt>
                <dd className="font-display text-4xl font-extrabold tracking-tight text-brand">{figure}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section id="architecture" className="mx-auto max-w-7xl scroll-mt-20 px-4 py-20">
          <p className="text-xs font-bold uppercase tracking-[0.18em] text-brand">How it works</p>
          <h2 className="display-lg mt-1 font-display font-extrabold tracking-tight">
            From complaint to verified resolution
          </h2>
          <p className="mb-8 mt-2 text-muted">Select a step to see what happens there.</p>
          <Flow />
        </section>
      </CurtainSection>

      <Showcase />

      <CurtainSection surface="sand" from="terracotta">
        <section className="mx-auto max-w-7xl px-4 py-20">
          <h2 className="display-lg mb-8 font-display font-extrabold tracking-tight">
            Engineering principles
          </h2>
          <dl className="grid gap-4 sm:grid-cols-2">
            {PRINCIPLES.map(([icon, title, text]) => (
              <div key={title} className="rounded-card border border-line bg-surface p-6 shadow-card">
                <dt className="flex items-center gap-3 font-display text-lg font-bold">
                  <span className="rounded-xl bg-brand-soft p-2.5 text-brand">
                    <Icon name={icon} className="h-5 w-5" />
                  </span>
                  {title}
                </dt>
                <dd className="mt-3 text-muted">{text}</dd>
              </div>
            ))}
          </dl>
        </section>
      </CurtainSection>

      <CurtainSection surface="olive" from="sand">
        <section>
          <div className="mx-auto max-w-7xl px-4 py-20">
            <h2 className="display-lg font-display font-extrabold tracking-tight">
              Security and reliability
            </h2>
            <ul className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {SAFEGUARDS.map(([icon, title, text]) => (
                <li key={title} className="rounded-card border border-white/15 bg-white/5 p-5">
                  <Icon name={icon} className="h-6 w-6 text-cyan" />
                  <h3 className="mt-3 font-display font-bold">{title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-white/70">{text}</p>
                </li>
              ))}
            </ul>
            <div className="mt-16 text-center">
              <h2 className="display-lg font-display font-extrabold tracking-tight">
                See it refuse, retry and reconcile.
              </h2>
              <p className="mx-auto mt-3 max-w-xl text-white/70">
                Ready-made scenarios cover policy conflicts, injection attempts and provider failures.
              </p>
              <div className="mt-8 flex flex-wrap justify-center gap-3">
                <Link href="/app" className={solid}>
                  Open live platform
                  <Icon name="arrow" />
                </Link>
                <Link href="/ledger" className={outline}>
                  Inspect the ledger
                </Link>
              </div>
            </div>
          </div>
        </section>
      </CurtainSection>
    </main>
  );
}
