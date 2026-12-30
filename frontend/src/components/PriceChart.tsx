import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AXIS, baselineOffset, niceTicks } from "@/lib/chart";
import { formatPercent, formatPrice, formatTime, toneOf } from "@/lib/format";
import type { PricePoint, PriceUpdate } from "@/lib/types";
import { dailyChangePercent } from "@/lib/valuation";
import { ChartTooltip } from "./ChartTooltip";
import { Crosshair } from "./Crosshair";
import { FlashPrice } from "./FlashPrice";
import { EmptyNote } from "./Panel";

const UP = "var(--color-up)";
const DOWN = "var(--color-down)";

interface PriceChartProps {
  ticker: string | null;
  update: PriceUpdate | undefined;
  points: PricePoint[];
}

export function PriceChart({ ticker, update, points }: PriceChartProps) {
  if (!ticker) return <EmptyNote>Add a ticker to your watchlist to see its chart.</EmptyNote>;
  const change = update && dailyChangePercent(update);
  return (
    <>
      <div className="flex flex-wrap items-baseline gap-x-4 px-3 pt-2">
        <h2 className="text-4xl font-bold text-focus [font-stretch:72%]">{ticker}</h2>
        {update && change !== undefined && (
          <>
            <FlashPrice key={ticker} price={update.price} className="text-3xl font-medium" />
            <span className={`figures text-lg ${toneOf(Number(change.toFixed(2)))}`}>
              {formatPercent(change)} today
            </span>
            <span className="figures ml-auto text-muted">
              Day&rsquo;s baseline {formatPrice(update.reference_price)}
            </span>
          </>
        )}
      </div>
      {update && points.length > 1 ? (
        <Plot ticker={ticker} points={points} baseline={update.reference_price} />
      ) : (
        <EmptyNote>
          {update ? "The chart starts with the next price." : `Waiting for a price for ${ticker}.`}
        </EmptyNote>
      )}
    </>
  );
}

function Plot(props: { ticker: string; points: PricePoint[]; baseline: number }) {
  const { ticker, points, baseline } = props;
  const prices = points.map((p) => p.price);
  const high = Math.max(...prices);
  const low = Math.min(...prices);
  const padding = Math.max((high - low) * 0.12, high * 0.0002, 0.02);
  const domain: [number, number] = [low - padding, high + padding];

  // A gradient is measured against the line's own height, so it can't colour a line that
  // stays on one side of the baseline (or is flat). Those get a plain colour.
  const offset = baselineOffset(points, baseline);
  const crosses = offset > 0 && offset < 1;
  const color = crosses ? "url(#baseline-split)" : offset === 1 ? UP : DOWN;

  return (
    <div
      role="img"
      aria-label={`${ticker} price since the page loaded, from ${formatPrice(low)} to ${formatPrice(high)}`}
      className="min-h-0 flex-1"
    >
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={points} margin={{ top: 8, right: 4, bottom: 0, left: 12 }}>
          <defs>
            <linearGradient id="baseline-split" x1="0" y1="0" x2="0" y2="1">
              <stop offset={offset} stopColor={UP} />
              <stop offset={offset} stopColor={DOWN} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} stroke="var(--color-line)" strokeOpacity={0.6} />
          <XAxis
            dataKey="time"
            type="number"
            domain={["dataMin", "dataMax"]}
            tickFormatter={(time: number) => formatTime(new Date(time * 1000), true)}
            tick={AXIS}
            tickLine={false}
            axisLine={{ stroke: "var(--color-line)" }}
            minTickGap={60}
          />
          <YAxis
            orientation="right"
            domain={domain}
            ticks={niceTicks(...domain)}
            allowDataOverflow
            tickFormatter={formatPrice}
            tick={AXIS}
            tickLine={false}
            axisLine={false}
            width={64}
          />
          <ReferenceLine y={baseline} stroke="var(--color-muted)" strokeDasharray="4 4" />
          <Tooltip
            isAnimationActive={false}
            cursor={false}
            content={({ active, payload }) => {
              const point = payload?.[0]?.payload as PricePoint | undefined;
              return active && point ? (
                <ChartTooltip
                  value={formatPrice(point.price)}
                  detail={formatTime(new Date(point.time * 1000), true)}
                />
              ) : null;
            }}
          />
          <Area
            dataKey="price"
            baseValue={Math.min(Math.max(baseline, domain[0]), domain[1])}
            stroke={color}
            strokeWidth={2}
            fill={color}
            fillOpacity={0.14}
            activeDot={<Crosshair color="var(--color-ink)" />}
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
