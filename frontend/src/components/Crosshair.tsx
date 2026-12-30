import { usePlotArea } from "recharts";

/**
 * The marker for the point under the pointer: a dot with a vertical line through it.
 *
 * Use it as activeDot, with the tooltip's own cursor off. That cursor stays where the
 * pointer last moved, so it drifts away from its point as live data shifts the line.
 */
export function Crosshair({ cx, cy, color }: { cx?: number; cy?: number; color: string }) {
  const plot = usePlotArea();
  if (cx === undefined || cy === undefined || !plot) return null;
  return (
    <g pointerEvents="none">
      <line x1={cx} x2={cx} y1={plot.y} y2={plot.y + plot.height} stroke="var(--color-muted)" />
      <circle cx={cx} cy={cy} r={4} fill={color} stroke="var(--color-panel)" strokeWidth={2} />
    </g>
  );
}
