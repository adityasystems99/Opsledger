import { describe, expect, it, vi } from "vitest";

import { createGlass } from "./glass";

function fakeCanvas(linked: boolean) {
  const gl = {
    createProgram: () => ({}),
    createBuffer: () => ({}),
    createShader: () => ({}),
    getProgramParameter: () => linked,
    shaderSource: vi.fn(),
    compileShader: vi.fn(),
    attachShader: vi.fn(),
    linkProgram: vi.fn(),
    useProgram: vi.fn(),
    bindBuffer: vi.fn(),
    bufferData: vi.fn(),
    getAttribLocation: () => 0,
    getUniformLocation: () => ({}),
    enableVertexAttribArray: vi.fn(),
    vertexAttribPointer: vi.fn(),
    deleteShader: vi.fn(),
    deleteBuffer: vi.fn(),
    deleteProgram: vi.fn(),
  };
  return { gl, canvas: { getContext: () => gl } as unknown as HTMLCanvasElement };
}

function expectReleased(gl: ReturnType<typeof fakeCanvas>["gl"]) {
  expect(gl.deleteShader).toHaveBeenCalledTimes(2);
  expect(gl.deleteBuffer).toHaveBeenCalledOnce();
  expect(gl.deleteProgram).toHaveBeenCalledOnce();
}

describe("createGlass", () => {
  it("falls back when there is no WebGL", () => {
    expect(createGlass({ getContext: () => null } as unknown as HTMLCanvasElement)).toBeNull();
  });

  it("falls back and releases what it made when the shader does not link", () => {
    const { gl, canvas } = fakeCanvas(false);
    expect(createGlass(canvas)).toBeNull();
    expectReleased(gl);
  });

  it("releases its resources on dispose", () => {
    const { gl, canvas } = fakeCanvas(true);
    createGlass(canvas)?.dispose();
    expectReleased(gl);
  });
});
