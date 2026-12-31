"use client";

import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useEffect, useRef } from "react";

import { CURTAIN_QUERY } from "@/lib/motion";
import type { Surface } from "@/lib/surface";

/** A coloured section that opens over the colour of the one before it as it scrolls in.
 * Nothing is pinned, and the layout height never changes. */
export function CurtainSection({
  surface,
  from,
  children,
}: {
  surface: Surface;
  from: Surface;
  children: React.ReactNode;
}) {
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    gsap.registerPlugin(ScrollTrigger);
    const media = gsap.matchMedia();
    media.add(CURTAIN_QUERY, () => {
      const panel = root.current?.firstElementChild;
      const content = panel?.firstElementChild;
      if (!panel || !content) return;
      gsap
        .timeline({
          defaults: { ease: "none" },
          scrollTrigger: {
            trigger: root.current,
            start: "clamp(top bottom)",
            end: "clamp(top 30%)",
            scrub: true,
          },
        })
        .fromTo(
          panel,
          { clipPath: "inset(140px 6% 0px 6% round 40px)" },
          { clipPath: "inset(0px 0% 0px 0% round 0px)" },
          0,
        )
        .fromTo(content, { y: 56 }, { y: 0, force3D: true }, 0);
    });
    return () => media.revert();
  }, []);

  return (
    <div
      ref={root}
      data-surface={surface}
      className="overflow-clip"
      style={{ backgroundColor: `var(--surface-${from})` }}
    >
      <div className="curtain-panel">
        <div>{children}</div>
      </div>
    </div>
  );
}
