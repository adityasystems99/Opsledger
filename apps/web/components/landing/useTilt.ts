"use client";

import { useEffect, type RefObject } from "react";

import { ease, FINE_POINTER_QUERY, poseFor, REST, TILT_QUERY, type Pose } from "@/lib/tilt";

/** Drives the object's CSS variables from the pointer. Nothing here re-renders React, and the
 * animation loop runs only while the object is still moving. */
export function useTilt(ref: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const motion = window.matchMedia(TILT_QUERY);
    const fine = window.matchMedia(FINE_POINTER_QUERY);
    let stop = () => {};

    const start = () => {
      stop();
      stop = () => {};
      if (!motion.matches) return;
      const mouse = fine.matches;
      let pose: Pose = REST;
      let target: Pose = REST;
      let frame = 0;
      let last = 0;
      let visible = true;
      // Centre and size in page coordinates, measured outside the pointer handlers.
      const box = { x: 0, y: 0, size: 0 };
      const pointer = { x: 0, y: 0, inside: false };

      const measure = () => {
        const rect = element.getBoundingClientRect();
        box.x = rect.left + rect.width / 2 + window.scrollX;
        box.y = rect.top + rect.height / 2 + window.scrollY;
        box.size = Math.max(rect.width, rect.height);
      };
      const write = () => {
        const style = element.style;
        style.setProperty("--rx", `${pose.rx.toFixed(2)}deg`);
        style.setProperty("--ry", `${pose.ry.toFixed(2)}deg`);
        style.setProperty("--s", pose.scale.toFixed(4));
        style.setProperty("--x", `${pose.x.toFixed(2)}px`);
        style.setProperty("--y", `${pose.y.toFixed(2)}px`);
        style.setProperty("--gx", `${pose.gx.toFixed(2)}%`);
        style.setProperty("--gy", `${pose.gy.toFixed(2)}%`);
        style.setProperty("--near", pose.near.toFixed(3));
      };
      const tick = (now: number) => {
        const next = ease(pose, target, last ? now - last : 16.7);
        pose = next.pose;
        write();
        last = next.settled ? 0 : now;
        frame = next.settled ? 0 : requestAnimationFrame(tick);
      };
      const run = () => {
        if (!frame) frame = requestAnimationFrame(tick);
      };
      const aim = () => {
        target =
          pointer.inside && visible
            ? poseFor(
                pointer.x + window.scrollX - box.x,
                pointer.y + window.scrollY - box.y,
                box.size,
                mouse ? 1 : 0.5,
              )
            : REST;
        run();
      };
      const move = (event: PointerEvent) => {
        // A mouse is followed across the page; a finger only while it is on the object.
        if (!mouse && !element.contains(event.target as Node)) return;
        pointer.x = event.clientX;
        pointer.y = event.clientY;
        pointer.inside = true;
        aim();
      };
      const release = () => {
        pointer.inside = false;
        aim();
      };
      const left = (event: PointerEvent) => {
        if (!event.relatedTarget) release();
      };
      const resized = () => {
        measure();
        aim();
      };
      const scrolled = () => {
        if (pointer.inside && visible) aim();
      };

      measure();
      const sizes = new ResizeObserver(resized);
      sizes.observe(element);
      sizes.observe(document.body);
      const seen = new IntersectionObserver(([entry]) => {
        visible = entry.isIntersecting;
        aim();
      });
      seen.observe(element);
      const passive = { passive: true };
      window.addEventListener("pointermove", move, passive);
      window.addEventListener("scroll", scrolled, passive);
      window.addEventListener("blur", release);
      if (mouse) {
        window.addEventListener("pointerout", left, passive);
      } else {
        window.addEventListener("pointerdown", move, passive);
        window.addEventListener("pointerup", release, passive);
        window.addEventListener("pointercancel", release, passive);
      }

      stop = () => {
        cancelAnimationFrame(frame);
        sizes.disconnect();
        seen.disconnect();
        window.removeEventListener("pointermove", move);
        window.removeEventListener("scroll", scrolled);
        window.removeEventListener("blur", release);
        window.removeEventListener("pointerout", left);
        window.removeEventListener("pointerdown", move);
        window.removeEventListener("pointerup", release);
        window.removeEventListener("pointercancel", release);
        element.removeAttribute("style");
      };
    };

    start();
    motion.addEventListener("change", start);
    fine.addEventListener("change", start);
    return () => {
      motion.removeEventListener("change", start);
      fine.removeEventListener("change", start);
      stop();
    };
  }, [ref]);
}
