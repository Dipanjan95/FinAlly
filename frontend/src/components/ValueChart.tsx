import { memo } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AXIS, niceTicks } from "@/lib/chart";
import { formatMoment, formatMoney, formatTime } from "@/lib/format";
import type { Snapshot } from "@/lib/types";
import { ChartTooltip } from "./ChartTooltip";
import { Crosshair } from "./Crosshair";
import { EmptyNote, Panel } from "./Panel";

const formatAxisMoney = (value: number) =>
  `$${value.toLocaleString("en-US", { maximumFractionDigits: 0 })}`;

export const ValueChart = memo(function ValueChart({ history }: { history: Snapshot[] | null }) {
  const points = (history ?? []).map((snapshot) => ({
    time: Date.parse(snapshot.recorded_at),
    value: snapshot.total_value,
  }));
  const values = points.map((p) => p.value);
  const low = Math.min(...values);
  const high = Math.max(...values);
  // At least $20 tall, so a few cents of movement don't look like a crash
  const padding = Math.max((high - low) * 0.1, 10);
  const domain: [number, number] = [low - padding, high + padding];

  const showSeconds = points.length > 1 && points.at(-1)!.time - points[0].time < 10 * 60_000;

  return (
    <Panel
      title="Portfolio value"
      className="[grid-area:value]"
      aside={<span className="text-xs text-muted">Last 24 hours</span>}
    >
      {points.length < 2 ? (
        <EmptyNote>Your portfolio&rsquo;s value is recorded every 30 seconds.</EmptyNote>
      ) : (
        <div
          role="img"
          aria-label={`Portfolio value over the last 24 hours, from ${formatMoney(low)} to ${formatMoney(high)}`}
          className="min-h-0 flex-1"
        >
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={{ top: 6, right: 4, bottom: 0, left: 12 }}>
              <CartesianGrid vertical={false} stroke="var(--color-line)" strokeOpacity={0.6} />
              <XAxis
                dataKey="time"
                type="number"
                domain={["dataMin", "dataMax"]}
                tickFormatter={(time: number) => formatTime(new Date(time), showSeconds)}
                tick={AXIS}
                tickLine={false}
                axisLine={{ stroke: "var(--color-line)" }}
                minTickGap={50}
              />
              <YAxis
                orientation="right"
                domain={domain}
                ticks={niceTicks(...domain, 4)}
                tickFormatter={formatAxisMoney}
                tick={AXIS}
                tickLine={false}
                axisLine={false}
                width={60}
              />
              <Tooltip
                isAnimationActive={false}
                cursor={false}
                content={({ active, payload }) => {
                  const point = payload?.[0]?.payload as (typeof points)[number] | undefined;
                  return active && point ? (
                    <ChartTooltip
                      value={formatMoney(point.value)}
                      detail={formatMoment(new Date(point.time))}
                    />
                  ) : null;
                }}
              />
              <Line
                dataKey="value"
                stroke="var(--color-account)"
                strokeWidth={2}
                dot={false}
                activeDot={<Crosshair color="var(--color-account)" />}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </Panel>
  );
});
