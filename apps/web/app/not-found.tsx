import Link from "next/link";

import { button } from "@/components/ui";

export default function NotFound() {
  return (
    <main className="mx-auto max-w-xl px-4 py-24 text-center">
      <p className="text-xs font-bold uppercase tracking-[0.18em] text-brand">Error 404</p>
      <h1 className="mt-2 font-display text-3xl font-extrabold tracking-tight">Page not found</h1>
      <p className="mt-2 text-muted">There is nothing at this address.</p>
      <Link href="/" className={`${button} mt-6`}>
        Back to the overview
      </Link>
    </main>
  );
}
