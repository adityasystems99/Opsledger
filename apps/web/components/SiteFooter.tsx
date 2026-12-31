import Link from "next/link";

import { LINKS } from "@/lib/nav";

import { Logo } from "./icons";

export function SiteFooter() {
  return (
    <footer className="on-charcoal border-t border-white/10 bg-charcoal">
      <div className="mx-auto flex max-w-7xl flex-col gap-4 px-4 py-8 text-sm text-white/70 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-3">
          <Logo className="h-7 w-7" />
          <p>
            <span className="font-semibold text-white">OpsLedger</span>
            <br />
            Sandbox product: synthetic data and a simulated payment provider.
          </p>
        </div>
        <ul className="flex gap-4 font-semibold">
          {LINKS.map(([href, label]) => (
            <li key={href}>
              <Link href={href} className="hover:text-brand-line">
                {label}
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </footer>
  );
}
