"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { LINKS } from "@/lib/nav";

import { Logo } from "./icons";
import { cx } from "./ui";

export function SiteNav() {
  const path = usePathname();
  return (
    <header className="sticky top-0 z-40 border-b border-line bg-surface/85 backdrop-blur-md">
      <nav
        aria-label="Main"
        className="mx-auto flex min-h-16 max-w-7xl flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-2"
      >
        <Link href="/" className="flex items-center gap-2.5 font-display text-lg font-extrabold tracking-tight">
          <Logo />
          OpsLedger
        </Link>
        <ul className="flex gap-1 text-sm font-semibold">
          {LINKS.map(([href, label]) => (
            <li key={href}>
              <Link
                href={href}
                aria-current={path === href ? "page" : undefined}
                className={cx(
                  "block rounded-lg px-3 py-2 transition-colors",
                  path === href ? "bg-brand-soft text-brand" : "text-muted hover:text-ink",
                )}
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
