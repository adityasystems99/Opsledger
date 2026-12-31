"use client";

import { useEffect, useState, type RefObject } from "react";

import { surfaceAt, type Surface } from "@/lib/surface";

/** The colour of the section passing under the header, or undefined on plain pages. */
export function useNavSurface(header: RefObject<HTMLElement | null>, path: string) {
  const [surface, setSurface] = useState<Surface>();

  useEffect(() => {
    let frame = 0;
    const read = () => {
      frame = 0;
      const boxes = Array.from(document.querySelectorAll<HTMLElement>("main [data-surface]"), (element) => {
        const { top, bottom } = element.getBoundingClientRect();
        return { top, bottom, surface: element.dataset.surface as Surface };
      });
      // Just below the header, which is also where the pinned rail sits.
      setSurface(surfaceAt(boxes, (header.current?.offsetHeight ?? 0) + 2));
    };
    const request = () => {
      if (!frame) frame = requestAnimationFrame(read);
    };
    window.addEventListener("scroll", request, { passive: true });
    window.addEventListener("resize", request);
    request();
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", request);
      window.removeEventListener("resize", request);
    };
  }, [header, path]);

  return surface;
}
