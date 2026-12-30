/** The label that follows the pointer on a chart: the value first, then when or what. */
export function ChartTooltip({ value, detail }: { value: string; detail: React.ReactNode }) {
  return (
    <div className="rounded-xs border border-line bg-raised px-2 py-1 shadow-lg shadow-black/40">
      <div className="figures font-semibold">{value}</div>
      <div className="figures text-xs text-muted">{detail}</div>
    </div>
  );
}
