import { humanize, tone, type Tone } from "@/lib/format";

import { Icon, type IconName } from "./icons";

export const cx = (...names: (string | false | null | undefined)[]) =>
  names.filter(Boolean).join(" ");

const control =
  "inline-flex items-center justify-center gap-2 rounded-xl text-sm font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-45";
export const button = `${control} bg-brand px-4 py-2 text-white shadow-sm hover:bg-brand-strong disabled:hover:bg-brand`;
export const secondary = `${control} border border-line bg-surface px-4 py-2 text-ink hover:border-brand hover:text-brand disabled:hover:border-line disabled:hover:text-ink`;
export const quiet = `${control} px-3 py-1.5 text-brand hover:bg-brand-soft`;
export const field =
  "max-w-full rounded-xl border border-line bg-surface px-3 py-2 text-sm text-ink placeholder:text-muted focus:border-brand";

export const TONE_CLASS: Record<Tone, string> = {
  success: "bg-success-soft text-success",
  warning: "bg-warning-soft text-warning-strong",
  danger: "bg-danger-soft text-danger",
  info: "bg-surface text-ink ring-1 ring-inset ring-line",
  neutral: "bg-sunken text-ink/75",
};

export function Panel({
  title,
  description,
  actions,
  className,
  children,
}: {
  title: string;
  description?: string;
  actions?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <section className={cx("rounded-card border border-line bg-surface p-4 shadow-card sm:p-5", className)}>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="font-display text-base font-bold tracking-tight">{title}</h2>
          {description && <p className="mt-0.5 text-sm text-muted">{description}</p>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  );
}

export function Badge({ value }: { value: string }) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold",
        TONE_CLASS[tone(value)],
      )}
    >
      <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-current" />
      {humanize(value)}
    </span>
  );
}

/** A record identifier: monospaced and never broken across lines. */
export function Code({ children }: { children: React.ReactNode }) {
  return <span className="whitespace-nowrap font-mono text-[0.8125rem] font-semibold">{children}</span>;
}

export function Stats({
  items,
}: {
  items: { label: string; value: string; hint: string; icon: IconName; tone: Tone }[];
}) {
  return (
    <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {items.map((item) => (
        <div key={item.label} className="rounded-card border border-line bg-surface p-4 shadow-card">
          <dt className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-muted">
            <span className={cx("rounded-lg p-1.5", TONE_CLASS[item.tone])}>
              <Icon name={item.icon} />
            </span>
            {item.label}
          </dt>
          <dd className="mt-2 font-display text-2xl font-extrabold tracking-tight tabular-nums">
            {item.value}
          </dd>
          <dd className="text-xs text-muted">{item.hint}</dd>
        </div>
      ))}
    </dl>
  );
}

export function EmptyState({
  icon,
  title,
  children,
}: {
  icon: IconName;
  title: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center gap-1 rounded-xl border border-dashed border-line px-4 py-8 text-center">
      <span className="mb-1 rounded-full bg-brand-soft p-2.5 text-brand">
        <Icon name={icon} className="h-5 w-5" />
      </span>
      <p className="text-sm font-semibold">{title}</p>
      {children && <p className="max-w-sm text-sm text-muted">{children}</p>}
    </div>
  );
}

export function ErrorBanner({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 rounded-card border border-brand-line bg-danger-soft p-4 text-sm text-danger"
    >
      <Icon name="alert" className="h-5 w-5" />
      <span className="flex-1">{message}</span>
      <button type="button" className={secondary} onClick={onRetry}>
        Retry
      </button>
    </div>
  );
}

export function Skeleton({ className }: { className: string }) {
  return <div aria-hidden="true" className={cx("animate-pulse rounded-card bg-line/70", className)} />;
}

/** Policy files are hard-wrapped; join the lines and keep the paragraphs. */
export const unwrap = (text: string) => text.replace(/(?<!\n)\n(?!\n)/g, " ");
