export function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="mb-3 font-semibold">{title}</h2>
      {children}
    </section>
  );
}

const TONES: [RegExp, string][] = [
  [/EXECUTED|SUCCEEDED|COMPLETED|RESOLVED|^OK$/, "bg-emerald-100 text-emerald-900"],
  [/PENDING|AWAITING|NEEDS|UNKNOWN|IN_PROGRESS|PROCESSING/, "bg-amber-100 text-amber-900"],
  [/FAIL|REJECT|ESCALAT|HIGH|CRITICAL|VOID/, "bg-rose-100 text-rose-900"],
];

export function Badge({ value }: { value: string }) {
  const tone = TONES.find(([pattern]) => pattern.test(value))?.[1] ?? "bg-slate-100";
  return (
    <span className={`inline-block rounded px-2 py-0.5 text-xs font-medium ${tone}`}>
      {value.replaceAll("_", " ")}
    </span>
  );
}

export const button =
  "rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-40";
export const secondary =
  "rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm disabled:opacity-40";
export const field = "rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm";
