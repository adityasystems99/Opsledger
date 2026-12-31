import type { Metadata } from "next";

import { TestOrder } from "@/components/TestOrder";

export const metadata: Metadata = { title: "Test order · OpsLedger" };

export default function Page() {
  return <TestOrder />;
}
