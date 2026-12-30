const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const decimals = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const shares = new Intl.NumberFormat("en-US", { maximumFractionDigits: 4 });

export const formatMoney = (value: number) => dollars.format(value);
export const formatPrice = (value: number) => decimals.format(value);
export const formatQuantity = (value: number) => shares.format(value);

/** Puts a sign on a value, using the sign of the rounded text so "-0.00" never appears. */
function signed(value: number, format: (magnitude: number) => string): string {
  const text = format(Math.abs(value));
  if (!/[1-9]/.test(text)) return text;
  return (value > 0 ? "+" : "\u2212") + text;
}

export const formatSignedMoney = (value: number) => signed(value, formatMoney);
export const formatPercent = (value: number) => signed(value, (v) => `${formatPrice(v)}%`);

export const formatTime = (date: Date, seconds = false) =>
  date.toLocaleTimeString("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    second: seconds ? "2-digit" : undefined,
    hourCycle: "h23",
  });

/** The time, with the date too if it isn't today. */
export function formatMoment(date: Date): string {
  const time = formatTime(date);
  if (date.toDateString() === new Date().toDateString()) return time;
  return `${date.toLocaleDateString("en-US", { month: "short", day: "numeric" })}, ${time}`;
}

/** Text colour class for a gain or a loss. */
export const toneOf = (value: number) =>
  value > 0 ? "text-up" : value < 0 ? "text-down" : "text-muted";
