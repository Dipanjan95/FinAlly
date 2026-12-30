import { describe, expect, it } from "vitest";
import { position, priceEvent } from "@/test/fakes";
import { baselineOffset, niceTicks } from "./chart";
import { formatPercent, formatQuantity, formatSignedMoney } from "./format";
import { RequestIds } from "./requestId";
import { applyEvent, MAX_POINTS } from "./usePriceStream";
import { dailyChangePercent, valuePortfolio } from "./valuation";

describe("valuePortfolio", () => {
  const portfolio = {
    cash_balance: 1000,
    total_value: 0,
    unrealized_pnl: 0,
    positions: [position("AAPL", 10, 100), position("V", 2, 50)],
  };

  it("uses live prices, and the backend's price where there is none", () => {
    const value = valuePortfolio(portfolio, priceEvent({ AAPL: 90 }));
    expect(value.total).toBe(1000 + 900 + 100);
    expect(value.pnl).toBe(-100);
    expect(value.positions[0]).toMatchObject({ price: 90, pnl: -100, pnlPercent: -10, asOf: null });
    expect(value.positions[1]).toMatchObject({ price: 50, pnl: 0, asOf: expect.any(String) });
  });
});

it("measures daily change from the reference price", () => {
  expect(dailyChangePercent(priceEvent({ AAPL: [110, 100] }).AAPL)).toBeCloseTo(10);
});

describe("applyEvent", () => {
  const empty = { prices: {}, buffers: {} };

  it("adds a point only when the timestamp changes", () => {
    const event = priceEvent({ AAPL: 100 });
    const once = applyEvent(empty, event);
    expect(applyEvent(once, event).buffers.AAPL).toHaveLength(1);
    expect(applyEvent(once, priceEvent({ AAPL: 100 })).buffers.AAPL).toHaveLength(2);
  });

  it("replaces prices rather than merging them", () => {
    const feed = applyEvent(applyEvent(empty, priceEvent({ AAPL: 1, V: 2 })), priceEvent({ V: 3 }));
    expect(Object.keys(feed.prices)).toEqual(["V"]);
    expect(applyEvent(feed, {}).prices).toEqual({});
  });

  it("keeps the newest points when full", () => {
    let feed = applyEvent(empty, {});
    for (let i = 0; i < MAX_POINTS + 5; i++) feed = applyEvent(feed, priceEvent({ AAPL: i }));
    expect(feed.buffers.AAPL).toHaveLength(MAX_POINTS);
    expect(feed.buffers.AAPL.at(-1)!.price).toBe(MAX_POINTS + 4);
  });
});

it("reuses a request ID only for the same content, until it is settled", () => {
  const ids = new RequestIds();
  const first = ids.idFor("buy 1 AAPL");
  expect(ids.idFor("buy 1 AAPL")).toBe(first);
  expect(ids.idFor("sell 1 AAPL")).not.toBe(first);
  const second = ids.idFor("buy 1 AAPL");
  ids.settle();
  expect(ids.idFor("buy 1 AAPL")).not.toBe(second);
});

it("formats signs, and never shows a negative zero", () => {
  expect(formatPercent(1.234)).toBe("+1.23%");
  expect(formatPercent(-0.001)).toBe("0.00%");
  expect(formatSignedMoney(-1234.5)).toBe("\u2212$1,234.50");
  expect(formatQuantity(0.0001)).toBe("0.0001");
});

it("places the baseline within the line's height", () => {
  const points = [10, 20, 15].map((price, time) => ({ time, price }));
  expect(baselineOffset(points, 17.5)).toBe(0.25);
  expect(baselineOffset(points, 5)).toBe(1); // All above the baseline: green
  expect(baselineOffset(points, 25)).toBe(0); // All below it: red
});

it("picks round, even axis values", () => {
  expect(niceTicks(9816, 10759, 4)).toEqual([10000, 10500]);
  expect(niceTicks(0.5, 5.2)).toEqual([1, 2, 3, 4, 5]);
});
