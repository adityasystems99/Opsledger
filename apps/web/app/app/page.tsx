import type { Metadata } from "next";

import { App } from "@/components/App";

export const metadata: Metadata = { title: "Live platform · OpsLedger" };

export default function Page() {
  return <App />;
}
