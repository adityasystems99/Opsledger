"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  ["/", "Overview"],
  ["/app", "Live Platform"],
  ["/ledger", "Ledger"],
] as const;

export function SiteNav() {
  const path = usePathname();
  return (
    <header className="sticky top-0 z-40 border-b border-line bg-ivory/90 backdrop-blur">
      <nav
        aria-label="Main"
        className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-4 py-3"
      >
        <Link href="/" className="font-serif text-lg font-semibold">
          OpsLedger
        </Link>
        <ul className="flex gap-1 text-sm">
          {LINKS.map(([href, label]) => (
            <li key={href}>
              <Link
                href={href}
                aria-current={path === href ? "page" : undefined}
                className={`rounded-full px-3 py-1.5 transition-colors ${path === href ? "bg-ink text-paper" : "hover:bg-line/60"}`}
              >
                {label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
    </header>
  );
}
