import { SystemStatus } from "@/components/SystemStatus";

export default function Home() {
  return (
    <main className="mx-auto max-w-xl space-y-4 p-8">
      <h1 className="text-2xl font-semibold">OpsLedger</h1>
      <p>Early build. Complaint handling, approvals and refunds are not implemented yet.</p>
      <SystemStatus />
    </main>
  );
}
