type Rgb = [number, number, number];

function parse(hex: string): Rgb | null {
  let h = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(hex.trim())?.[1];
  if (!h) return null;
  if (h.length === 3) h = [...h].map((c) => c + c).join("");
  return [0, 2, 4].map((i) => parseInt(h!.slice(i, i + 2), 16)) as Rgb;
}

function luminance(rgb: Rgb): number {
  const [r, g, b] = rgb.map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [x, y] = [luminance(parse(a)!), luminance(parse(b)!)].sort((m, n) => n - m);
  return (x + 0.05) / (y + 0.05);
}

const FALLBACK = "#5b2483";

/** The site's colour, darkened only as far as white text on it needs (WCAG AA, 4.5:1). */
export function readable(color: string): string {
  let rgb = parse(color) ?? parse(FALLBACK)!;
  const hex = () => "#" + rgb.map((v) => v.toString(16).padStart(2, "0")).join("");
  while (contrast(hex(), "#ffffff") < 4.6) rgb = rgb.map((v) => Math.floor(v * 0.95)) as Rgb;
  return hex();
}
