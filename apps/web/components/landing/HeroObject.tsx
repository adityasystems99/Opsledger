"use client";

import { useRef } from "react";

import { Icon } from "../icons";
import { useTilt } from "./useTilt";

/** A floating glass tile that follows the pointer. Below tablet width, and for reduced motion,
 * it keeps its tilted pose and does not move. */
export function HeroObject({ title, steps, note }: { title: string; steps: string[][]; note: string }) {
  const ref = useRef<HTMLElement>(null);
  useTilt(ref);
  return (
    // The outer element never moves, so it is what gets measured.
    <figure ref={ref} className="tilt rise">
      <span aria-hidden="true" className="tilt-shadow" />
      <div className="tilt-float">
        <div className="tilt-body">
          <span aria-hidden="true" className="tilt-slab tilt-slab-back" />
          <span aria-hidden="true" className="tilt-slab tilt-slab-edge" />
          <span aria-hidden="true" className="tilt-slab tilt-face">
            <span className="tilt-glare" />
          </span>
          <div className="tilt-content">
            <figcaption className="flex items-center justify-between gap-2">
              <span className="font-display text-sm font-bold">{title}</span>
              <span className="rounded-full border border-white/20 bg-white/10 px-2.5 py-0.5 text-xs font-semibold text-brand-line">
                Illustration
              </span>
            </figcaption>
            <ol className="mt-4 space-y-2.5">
              {steps.map(([name, detail]) => (
                <li key={name} className="flex gap-3 text-sm">
                  <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brand text-white">
                    <Icon name="check" className="h-3.5 w-3.5" />
                  </span>
                  <span>
                    <strong className="font-display">{name}</strong>
                    <span className="block leading-snug text-white/75">{detail}</span>
                  </span>
                </li>
              ))}
            </ol>
            <p className="mt-4 border-t border-white/15 pt-2.5 text-xs text-white/70">{note}</p>
          </div>
        </div>
      </div>
    </figure>
  );
}
