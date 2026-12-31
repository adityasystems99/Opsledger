import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const root = join(import.meta.dirname, "..");
const css = readFileSync(join(root, "app/globals.css"), "utf8");
const token = (name: string) => {
  const found = css.match(new RegExp(`--color-${name}: (#[0-9a-f]{6});`));
  if (!found) throw new Error(`no token --color-${name}`);
  return found[1];
};

const luminance = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const value = parseInt(hex.slice(at, at + 2), 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a: string, b: string) => {
  const [high, low] = [luminance(token(a)), luminance(token(b))].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
};

describe("theme", () => {
  // Text and background pairs the components use. 4.5 is the WCAG AA bar for body text.
  it.each([
    ["ink", "surface"],
    ["ink", "canvas"],
    ["muted", "surface"],
    ["muted", "canvas"],
    ["brand", "surface"],
    ["brand", "brand-soft"],
    ["surface", "brand"],
    ["surface", "brand-strong"],
    ["surface", "charcoal"],
    ["brand-line", "charcoal"],
    ["success", "success-soft"],
    ["warning-strong", "warning-soft"],
    ["danger", "danger-soft"],
  ])("%s on %s is readable", (text, background) => {
    expect(contrast(text, background)).toBeGreaterThanOrEqual(4.5);
  });

  it("keeps raw colours out of pages and components", () => {
    const offenders = ["app", "components"].flatMap((folder) =>
      readdirSync(join(root, folder), { recursive: true, encoding: "utf8" })
        .filter((file) => file.endsWith(".tsx"))
        .filter((file) => /#[0-9a-f]{3,8}\b|rgba?\(/i.test(readFileSync(join(root, folder, file), "utf8")))
        .map((file) => `${folder}/${file}`),
    );
    expect(offenders).toEqual([]);
  });
});
