import Link from "next/link";

import { Flow } from "@/components/landing/Flow";
import { GlassOverlay } from "@/components/landing/GlassOverlay";
import { Showcase } from "@/components/landing/Showcase";

const primary =
  "rounded-full bg-ink px-6 py-3 text-sm font-semibold tracking-wide text-paper transition-transform hover:-translate-y-0.5";
const outline =
  "rounded-full border border-ink/30 px-6 py-3 text-sm font-semibold tracking-wide transition-colors hover:border-rust hover:text-rust";

const PRINCIPLES = [
  ["The model proposes, the server decides", "Identity, amounts and approval never come from generated text."],
  ["Say what is unknown", "Unsupported questions escalate; unconfirmed refunds read as pending."],
  ["Evidence before assertion", "Each decision stores its clauses, its amounts and who approved it."],
  ["Failure is a normal input", "Retries are bounded, keys are stable, and reconciliation is built in."],
];

const SAFEGUARDS = [
  ["Injection", "Order notes, carrier notes and account notes are scanned and never returned to the model."],
  ["Authorization", "Customers see only their own orders; only a reviewer role can approve."],
  ["Database", "The runtime role cannot update or delete ledger, approval or audit history."],
  ["Demo limits", "Rate limits, body limits and workspace caps protect the public demo."],
];

export default function Home() {
  return (
    <main>
      <GlassOverlay />
      <section className="bg-[radial-gradient(60rem_30rem_at_85%_0%,rgba(169,74,37,0.10),transparent)]">
        <div className="mx-auto grid max-w-6xl items-center gap-10 px-4 py-20 lg:grid-cols-[1.3fr_1fr] lg:py-28">
          <div className="rise">
            <p className="text-sm font-semibold uppercase tracking-[0.2em] text-rust">
              Complaint resolution · Transaction safety
            </p>
            <h1 className="mt-4 font-serif text-5xl leading-[1.05] sm:text-7xl">
              Every transaction leaves evidence.
            </h1>
            <p className="mt-6 max-w-xl text-lg leading-relaxed text-ink/75">
              OpsLedger connects policy intelligence, complaint resolution and financial transaction
              safety into one verifiable workflow.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/app" className={primary}>
                OPEN LIVE PLATFORM
              </Link>
              <a href="#architecture" className={outline}>
                EXPLORE ARCHITECTURE
              </a>
            </div>
            <p className="mt-6 text-sm text-ink/60">All data is synthetic. No real money moves.</p>
          </div>
          <figure className="rise rounded-2xl border border-line bg-paper p-6 shadow-sm">
            <figcaption className="text-sm font-semibold">One refund, as recorded</figcaption>
            <ol className="mt-4 space-y-0 border-l border-rust/50 pl-5 text-sm">
              {[
                ["Quoted", "₹1,433.82 · kettle less pickup fee"],
                ["Cited", "POL-01-A1.1, POL-01-4.1"],
                ["Approved", "by a reviewer, with a reason"],
                ["Executed", "once, under refund:<request id>"],
                ["Chained", "audit entry linked to the one before"],
              ].map(([name, detail]) => (
                <li key={name} className="relative pb-4 last:pb-0">
                  <span className="absolute -left-[1.55rem] top-1.5 h-2 w-2 rounded-full bg-rust" />
                  <strong className="font-serif text-base">{name}</strong>
                  <span className="block text-ink/65">{detail}</span>
                </li>
              ))}
            </ol>
            <p className="mt-4 text-xs text-ink/50">Illustration using the demo&apos;s kettle return.</p>
          </figure>
        </div>
      </section>

      <section id="architecture" className="mx-auto max-w-6xl scroll-mt-20 px-4 py-16">
        <h2 className="font-serif text-3xl sm:text-4xl">From complaint to verified resolution</h2>
        <p className="mb-8 mt-2 text-ink/70">Select a step to see what happens there.</p>
        <Flow />
      </section>

      <Showcase />

      <section className="mx-auto max-w-6xl px-4 py-16">
        <h2 className="mb-8 font-serif text-3xl sm:text-4xl">Engineering principles</h2>
        <dl className="grid gap-x-10 gap-y-6 sm:grid-cols-2">
          {PRINCIPLES.map(([title, text]) => (
            <div key={title} className="border-t border-line pt-4">
              <dt className="font-serif text-xl">{title}</dt>
              <dd className="mt-1 text-ink/70">{text}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="bg-ink text-paper">
        <div className="mx-auto max-w-6xl px-4 py-16">
          <h2 className="font-serif text-3xl sm:text-4xl">Security and reliability</h2>
          <ul className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {SAFEGUARDS.map(([title, text]) => (
              <li key={title} className="rounded-xl border border-paper/15 p-5">
                <h3 className="font-semibold text-[#e59a78]">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-paper/75">{text}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-20 text-center">
        <h2 className="font-serif text-4xl">See it refuse, retry and reconcile.</h2>
        <p className="mx-auto mt-3 max-w-xl text-ink/70">
          Ready-made scenarios cover policy conflicts, injection attempts and provider failures.
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Link href="/app" className={primary}>
            OPEN LIVE PLATFORM
          </Link>
          <Link href="/ledger" className={outline}>
            INSPECT THE LEDGER
          </Link>
        </div>
      </section>
    </main>
  );
}
