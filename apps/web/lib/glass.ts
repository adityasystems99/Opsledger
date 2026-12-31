const VERTEX = "attribute vec2 p; void main() { gl_Position = vec4(p, 0.0, 1.0); }";
// A squircle lens that bends the light around the pointer, and faint bands that move with scroll.
const FRAGMENT = `
precision mediump float;
uniform vec2 size;
uniform vec2 point;
uniform float scroll;
void main() {
  vec2 uv = gl_FragCoord.xy / size.y;
  vec2 d = uv - point / size.y;
  vec2 q = d * d;
  float r = sqrt(sqrt(dot(q, q)));
  float inside = smoothstep(0.16, 0.0, r);
  float rim = smoothstep(0.022, 0.0, abs(r - 0.15)) * 0.14;
  vec2 bent = uv - d * inside * 0.6;
  float wave = sin((bent.x + bent.y * 0.6) * 9.0 + scroll * 0.004 + sin(bent.y * 5.0));
  float band = pow(0.5 + 0.5 * wave, 8.0) * 0.015;
  float glow = inside * 0.05 + band;
  float alpha = clamp(rim + glow, 0.0, 0.4);
  // Brand red, premultiplied: it reads on white and on charcoal alike.
  gl_FragColor = vec4(vec3(0.706, 0.137, 0.094) * alpha, alpha);
}`;

/** Returns null when WebGL cannot be used, so the caller keeps the CSS fallback. */
export function createGlass(canvas: Pick<HTMLCanvasElement, "getContext">) {
  const gl = canvas.getContext("webgl") as WebGLRenderingContext | null;
  if (!gl) return null;
  const program = gl.createProgram();
  const buffer = gl.createBuffer();
  const shaders: WebGLShader[] = [];
  const dispose = () => {
    shaders.forEach((shader) => gl.deleteShader(shader));
    gl.deleteBuffer(buffer);
    gl.deleteProgram(program);
  };
  for (const [type, source] of [
    [gl.VERTEX_SHADER, VERTEX],
    [gl.FRAGMENT_SHADER, FRAGMENT],
  ] as const) {
    const shader = gl.createShader(type);
    if (!shader) {
      dispose();
      return null;
    }
    shaders.push(shader);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    dispose();
    return null;
  }
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program, "p");
  gl.enableVertexAttribArray(position);
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
  const uniform = (name: string) => gl.getUniformLocation(program, name);
  return {
    gl,
    size: uniform("size"),
    point: uniform("point"),
    scroll: uniform("scroll"),
    dispose,
  };
}
