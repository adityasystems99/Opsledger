import type { Config } from "@/lib/api";

import { Icon, type IconName } from "./icons";
import { Panel, TONE_CLASS, cx } from "./ui";

type Kind = { label: string; icon: IconName; tone: keyof typeof TONE_CLASS };

// The server names the scenarios; the title says which family each one belongs to.
function kindOf(title: string): Kind {
  if (title.startsWith("Chaos")) return { label: "Failure", icon: "bolt", tone: "warning" };
  if (/injection|fake/i.test(title)) return { label: "Security", icon: "shield", tone: "danger" };
  return { label: "Policy", icon: "scale", tone: "info" };
}

export function Scenarios({
  config,
  disabled,
  onPick,
}: {
  config: Config;
  disabled: boolean;
  onPick: (preset: Config["presets"][number]) => void;
}) {
  return (
    <Panel
      title="Guided scenarios"
      description="One click signs in the right sample customer and prepares their first message."
    >
      <ul className="-mx-1 flex snap-x gap-3 overflow-x-auto px-1 pb-1 sm:grid sm:grid-cols-2 sm:overflow-visible lg:grid-cols-5">
        {config.presets.map((preset) => {
          const kind = kindOf(preset.title);
          const customer = config.customers.find((item) => item.ref === preset.customer);
          return (
            <li key={preset.title} className="w-60 shrink-0 snap-start sm:w-auto">
              <button
                type="button"
                data-scenario={preset.title}
                disabled={disabled}
                onClick={() => onPick(preset)}
                className="flex h-full w-full flex-col gap-2 rounded-xl border border-line bg-surface p-3 text-left transition hover:-translate-y-0.5 hover:border-brand hover:shadow-pop disabled:opacity-50"
              >
                <span
                  className={cx(
                    "inline-flex w-fit items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold",
                    TONE_CLASS[kind.tone],
                  )}
                >
                  <Icon name={kind.icon} className="h-3.5 w-3.5" />
                  {kind.label}
                </span>
                <span className="text-sm font-semibold leading-snug">{preset.title}</span>
                <span className="mt-auto text-xs text-muted">
                  {customer ? `${customer.name} · ${preset.customer}` : preset.customer}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}
