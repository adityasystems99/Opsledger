import type { Metadata } from "next";

import { Ledger } from "@/components/Ledger";

export const metadata: Metadata = { title: "Ledger · OpsLedger" };

export default function Page() {
  return <Ledger />;
}
