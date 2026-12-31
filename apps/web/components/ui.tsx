export function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-line bg-paper p-4 shadow-sm">
      <h2 className="mb-3 font-serif text-lg font-semibold">{title}</h2>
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
  const tone = TONES.find(([pattern]) => pattern.test(value))?.[1] ?? "bg-line/60";
  return (
    <span className={`inline-block rounded px-2 py-0.5 text-xs font-medium ${tone}`}>
      {value.replaceAll("_", " ")}
    </span>
  );
}

export const button =
  "rounded-full bg-ink px-4 py-1.5 text-sm font-medium text-paper transition-colors hover:bg-rust disabled:opacity-40 disabled:hover:bg-ink";
export const secondary =
  "rounded-full border border-line bg-paper px-4 py-1.5 text-sm transition-colors hover:border-rust disabled:opacity-40";
export const field = "max-w-full rounded-lg border border-line bg-paper px-2 py-1.5 text-sm";

/** Policy files are hard-wrapped; join the lines and keep the paragraphs. */
export const unwrap = (text: string) => text.replace(/(?<!\n)\n(?!\n)/g, " ");
