import { memo } from "react";
import { Line, LineChart, YAxis } from "recharts";
import type { PricePoint } from "@/lib/types";

const MAX_DRAWN = 60; // About one per pixel of width

/** At most `max` evenly spaced points, always including the newest. */
export function thin(points: PricePoint[], max = MAX_DRAWN): PricePoint[] {
  if (points.length <= max) return points;
  const step = (points.length - 1) / (max - 1);
  return Array.from({ length: max }, (_, i) => points[Math.round(i * step)]);
}

export const Sparkline = memo(function Sparkline({
  points,
  color,
}: {
  points: PricePoint[];
  color: string;
}) {
  return (
    <div aria-hidden className="h-6 w-18">
      {points.length > 1 && (
        <LineChart width={72} height={24} data={thin(points)} margin={{ top: 3, bottom: 3 }}>
          <YAxis hide domain={["dataMin", "dataMax"]} />
          <Line
            dataKey="price"
            stroke={color}
            strokeWidth={1.5}
            dot={false}
            activeDot={false}
            isAnimationActive={false}
          />
        </LineChart>
      )}
    </div>
  );
});
