"use client";

import { useEffect, useRef } from "react";

import { createGlass } from "@/lib/glass";
import { MOTION_QUERY } from "@/lib/motion";

/** One shared canvas. It draws only when something changes: no animation loop. If WebGL is
 * missing or its context is lost, the static CSS shape beside it shows instead. */
export function GlassOverlay() {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const motion = window.matchMedia(MOTION_QUERY).matches;
    let scene: ReturnType<typeof createGlass> = null;
    let frame = 0;
    // Off screen until a mouse moves, so no lens sits over the page on load or on touch screens.
    const pointer = { x: -10_000, y: -10_000 };

    const start = () => {
      scene = createGlass(canvas);
      canvas.dataset.state = scene ? "on" : "off";
    };
    const draw = () => {
      frame = 0;
      if (!scene) return;
      const { gl } = scene;
      const ratio = Math.min(window.devicePixelRatio, 1);
      const width = Math.round(window.innerWidth * ratio);
      const height = Math.round(window.innerHeight * ratio);
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      gl.viewport(0, 0, width, height);
      gl.uniform2f(scene.size, width, height);
      gl.uniform2f(scene.point, pointer.x * ratio, height - pointer.y * ratio);
      gl.uniform1f(scene.scroll, motion ? window.scrollY : 0);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    };
    const request = () => {
      if (!frame) frame = requestAnimationFrame(draw);
    };
    const move = (event: PointerEvent) => {
      if (event.pointerType === "touch") return;
      // The hero object is the pointer's effect up there, so the lens stays out of the way.
      const away = (event.target as Element).closest("[data-hero]") !== null;
      pointer.x = away ? -10_000 : event.clientX;
      pointer.y = away ? -10_000 : event.clientY;
      request();
    };
    const lost = (event: Event) => {
      event.preventDefault();
      scene = null;
      canvas.dataset.state = "off";
    };
    const restored = () => {
      start();
      request();
    };

    start();
    if (motion) {
      window.addEventListener("pointermove", move, { passive: true });
      window.addEventListener("scroll", request, { passive: true });
    }
    window.addEventListener("resize", request);
    canvas.addEventListener("webglcontextlost", lost);
    canvas.addEventListener("webglcontextrestored", restored);
    request();
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("scroll", request);
      window.removeEventListener("resize", request);
      canvas.removeEventListener("webglcontextlost", lost);
      canvas.removeEventListener("webglcontextrestored", restored);
      scene?.dispose();
    };
  }, []);

  return (
    <>
      <canvas ref={ref} aria-hidden="true" className="pointer-events-none fixed inset-0 z-30 h-full w-full" />
      <div aria-hidden="true" className="glass-fallback" />
    </>
  );
}
