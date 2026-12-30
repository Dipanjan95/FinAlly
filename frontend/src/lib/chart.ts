import type { PricePoint } from "./types";

/** Tick label style, shared by every chart. */
export const AXIS = { fill: "var(--color-muted)", fontSize: 12, fontStretch: "84%" };

/**
 * How far down the line's own height the day's baseline sits: 0 is the top, 1 the bottom.
 * Everything above it is drawn green and everything below it red.
 */
export function baselineOffset(points: PricePoint[], baseline: number): number {
  const prices = points.map((p) => p.price);
  const high = Math.max(...prices);
  const low = Math.min(...prices);
  if (baseline <= low) return 1;
  if (baseline >= high) return 0;
  return (high - baseline) / (high - low);
}

/** Round, evenly spaced axis values between low and high. */
export function niceTicks(low: number, high: number, about = 5): number[] {
  const rough = (high - low) / about;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = power * ([1, 2, 5].find((multiple) => multiple * power >= rough) ?? 10);
  const ticks = [];
  for (let i = Math.ceil(low / step); i * step <= high; i++) ticks.push(i * step);
  return ticks;
}
