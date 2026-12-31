"use client";

import { useEffect, useRef } from "react";

const VERTEX = "attribute vec2 p; void main() { gl_Position = vec4(p, 0.0, 1.0); }";
// A glass lens around the pointer and faint bands of refracted light that move with scroll.
const FRAGMENT = `
precision mediump float;
uniform vec2 size;
uniform vec2 point;
uniform float scroll;
void main() {
  vec2 uv = gl_FragCoord.xy / size.y;
  vec2 d = uv - point / size.y;
  float r = length(d);
  float rim = smoothstep(0.05, 0.0, abs(r - 0.15)) * 0.05;
  float warm = smoothstep(0.24, 0.0, r) * 0.06;
  float wave = sin((uv.x + uv.y * 0.6) * 9.0 + scroll * 0.004 + sin(uv.y * 5.0));
  float band = pow(0.5 + 0.5 * wave, 8.0) * 0.04;
  vec3 colour = vec3(0.39, 0.40, 0.95) * (warm + band) + vec3(0.72, 0.86, 1.0) * rim;
  gl_FragColor = vec4(colour, clamp(rim + warm + band, 0.0, 0.4));
}`;

function setup(canvas: HTMLCanvasElement) {
  const gl = canvas.getContext("webgl");
  if (!gl) return null;
  const program = gl.createProgram();
  for (const [type, source] of [
    [gl.VERTEX_SHADER, VERTEX],
    [gl.FRAGMENT_SHADER, FRAGMENT],
  ] as const) {
    const shader = gl.createShader(type);
    if (!shader) return null;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program, "p");
  gl.enableVertexAttribArray(position);
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
  const uniform = (name: string) => gl.getUniformLocation(program, name);
  return { gl, size: uniform("size"), point: uniform("point"), scroll: uniform("scroll") };
}

/** One shared canvas. It draws only when something changes: no animation loop. If WebGL is
 * missing or its context is lost, the CSS gradient behind the page is what remains. */
export function GlassOverlay() {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let scene = setup(canvas);
    let frame = 0;
    // Off screen until a mouse moves, so no lens sits over the page on load or on touch screens.
    const pointer = { x: -10_000, y: -10_000 };

    const draw = () => {
      frame = 0;
      if (!scene) return;
      const { gl } = scene;
      const ratio = Math.min(window.devicePixelRatio, 1.5);
      const width = Math.round(window.innerWidth * ratio);
      const height = Math.round(window.innerHeight * ratio);
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      gl.viewport(0, 0, width, height);
      gl.uniform2f(scene.size, width, height);
      gl.uniform2f(scene.point, pointer.x * ratio, height - pointer.y * ratio);
      gl.uniform1f(scene.scroll, still ? 0 : window.scrollY);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    };
    const request = () => {
      if (!frame) frame = requestAnimationFrame(draw);
    };
    const move = (event: PointerEvent) => {
      if (event.pointerType === "touch") return;
      pointer.x = event.clientX;
      pointer.y = event.clientY;
      request();
    };
    const lost = (event: Event) => {
      event.preventDefault();
      scene = null;
    };
    const restored = () => {
      scene = setup(canvas);
      request();
    };

    if (!still) {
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
    };
  }, []);

  return (
    <canvas ref={ref} aria-hidden="true" className="pointer-events-none fixed inset-0 z-30 h-full w-full" />
  );
}
