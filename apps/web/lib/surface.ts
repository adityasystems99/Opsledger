export type Surface = "sand" | "olive" | "terracotta";

export type SurfaceBox = { top: number; bottom: number; surface: Surface };

/** The colour of the section under `line`, a distance from the top of the viewport. */
export function surfaceAt(boxes: readonly SurfaceBox[], line: number): Surface | undefined {
  return boxes.find((box) => box.top <= line && box.bottom > line)?.surface;
}
