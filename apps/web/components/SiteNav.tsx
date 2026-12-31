"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useRef } from "react";

import { LINKS } from "@/lib/nav";

import { Logo } from "./icons";
import { cx } from "./ui";
import { useNavSurface } from "./useNavSurface";

export function SiteNav() {
  const path = usePathname();
  const header = useRef<HTMLElement>(null);
  const surface = useNavSurface(header, path);
  return (
    <header
      ref={header}
      data-nav={surface}
      className="sticky top-0 z-40 border-b border-(--nav-line) bg-(--nav-bg) text-(--nav-fg) backdrop-blur-md transition-colors duration-300"
    >
      <nav
        aria-label="Main"
        className="mx-auto flex min-h-16 max-w-7xl flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-2"
      >
        <Link href="/" className="flex items-center gap-2.5 font-display text-lg font-extrabold tracking-tight">
          <Logo />
          OpsLedger
        </Link>
        <ul className="flex flex-wrap gap-0.5 text-xs font-semibold sm:gap-1 sm:text-sm">
          {LINKS.map(([href, label]) => (
            <li key={href}>
              <Link
                href={href}
                aria-current={path === href ? "page" : undefined}
                className={cx(
                  "block whitespace-nowrap rounded-lg px-2 py-2 transition-colors sm:px-3",
                  path === href
                    ? "bg-(--nav-active-bg) text-(--nav-active-fg)"
                    : "text-(--nav-link) hover:text-(--nav-fg)",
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
