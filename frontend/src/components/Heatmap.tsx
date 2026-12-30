import { ResponsiveContainer, Tooltip, Treemap } from "recharts";
import { formatMoney, formatPercent, formatSignedMoney } from "@/lib/format";
import type { LivePosition } from "@/lib/valuation";
import { ChartTooltip } from "./ChartTooltip";
import { EmptyNote, Panel } from "./Panel";

const FULL_COLOR_AT = 5; // Percent gain or loss
const NEUTRAL = [58, 70, 85];
const GAIN = [23, 125, 115]; // Darker than the text colours, so white labels stay readable
const LOSS = [184, 58, 60];

/** Gray at no change, moving to green or red as the gain or loss grows. */
export function pnlColor(percent: number): string {
  const strength = Math.min(Math.abs(percent) / FULL_COLOR_AT, 1);
  const pole = percent > 0 ? GAIN : LOSS;
  const mixed = NEUTRAL.map((from, i) => Math.round(from + (pole[i] - from) * strength));
  return `rgb(${mixed.join(", ")})`;
}

interface HeatmapProps {
  positions: LivePosition[];
  selected: string | null;
  onSelect: (ticker: string) => void;
}

export function Heatmap({ positions, selected, onSelect }: HeatmapProps) {
  const total = positions.reduce((sum, p) => sum + p.value, 0);
  const data = positions.map(({ ticker, value, pnl, pnlPercent }) => ({
    name: ticker,
    value,
    pnl,
    pnlPercent,
  }));
  return (
    <Panel title="Positions by weight" className="[grid-area:heat]" aside={<Scale />}>
      {positions.length === 0 ? (
        <EmptyNote>Buy something and it appears here, sized by its share of your holdings.</EmptyNote>
      ) : (
        <div className="min-h-0 flex-1 px-2 pb-2">
          <ResponsiveContainer width="100%" height="100%">
            <Treemap
              data={data}
              dataKey="value"
              isAnimationActive={false}
              content={(node) => (
                <Tile
                  {...(node as unknown as TileProps)}
                  selected={node.name === selected}
                  onSelect={onSelect}
                />
              )}
            >
              <Tooltip
                isAnimationActive={false}
                content={({ active, payload }) => {
                  const p = payload?.[0]?.payload as (typeof data)[number] | undefined;
                  return active && p ? (
                    <ChartTooltip
                      value={`${p.name} ${formatMoney(p.value)}`}
                      detail={`${formatPercent((p.value / total) * 100).replace("+", "")} of holdings, ${formatSignedMoney(p.pnl)}`}
                    />
                  ) : null;
                }}
              />
            </Treemap>
          </ResponsiveContainer>
        </div>
      )}
    </Panel>
  );
}

interface TileProps {
  depth: number;
  x: number;
  y: number;
  width: number;
  height: number;
  name: string;
  pnlPercent: number;
  selected: boolean;
  onSelect: (ticker: string) => void;
}

function Tile(props: TileProps) {
  const { depth, x, y, width, height, name, pnlPercent, selected, onSelect } = props;
  if (depth !== 1) return <g />; // The rectangle around all of them
  const size = Math.min(22, width / 4, height / 2.6);
  return (
    <g data-ticker={name} onClick={() => onSelect(name)} className="cursor-pointer">
      <rect
        x={x + 1}
        y={y + 1}
        width={Math.max(width - 2, 0)}
        height={Math.max(height - 2, 0)}
        fill={pnlColor(pnlPercent)}
        stroke={selected ? "var(--color-focus)" : "none"}
        strokeWidth={2}
        className="hover:brightness-115"
      />
      {size >= 10 && (
        <text
          x={x + width / 2}
          y={y + height / 2}
          textAnchor="middle"
          fill="#fff"
          stroke="none"
          pointerEvents="none"
          className="figures"
        >
          <tspan x={x + width / 2} dy="-0.1em" fontSize={size} fontWeight={650}>
            {name}
          </tspan>
          <tspan x={x + width / 2} dy="1.25em" fontSize={Math.max(size * 0.7, 10)}>
            {formatPercent(pnlPercent)}
          </tspan>
        </text>
      )}
    </g>
  );
}

function Scale() {
  const stops = [-FULL_COLOR_AT, 0, FULL_COLOR_AT].map(pnlColor).join(", ");
  return (
    <div className="figures flex items-center gap-1.5 text-xs text-muted">
      {"\u22125%"}
      <span className="h-2 w-16" style={{ background: `linear-gradient(to right, ${stops})` }} />
      +5%
    </div>
  );
}
