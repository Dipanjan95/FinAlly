import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEventSource, fakeServer, json, noResponse, position, priceEvent, stream } from "@/test/fakes";
import { pnlColor } from "./Heatmap";
import { Workstation } from "./Workstation";

let server: ReturnType<typeof fakeServer>;

beforeEach(() => {
  server = fakeServer();
});

/** Render the app and wait for its data. */
async function open() {
  render(<Workstation />);
  await act(async () => {});
}

const panel = (name: string) => within(screen.getByRole("region", { name }));
const chat = () => within(screen.getByRole("complementary", { name: "Chat" }));
const advance = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

describe("prices", () => {
  it("shows watched tickers only, with price and daily change", async () => {
    await open();
    await stream.send(priceEvent({ AAPL: [110, 100], NVDA: 800 }));
    const watchlist = panel("Watchlist");
    expect(watchlist.getByRole("row", { name: /AAPL/ })).toHaveTextContent("110.00+10.00%");
    expect(watchlist.getByRole("row", { name: /^V/ })).toHaveTextContent("No price yet");
    expect(watchlist.queryByText("NVDA")).not.toBeInTheDocument();
  });

  it("flashes on a change, then fades", async () => {
    vi.useFakeTimers();
    await open();
    await stream.send(priceEvent({ V: 100 }));
    const price = () => panel("Watchlist").getByRole("row", { name: /^V/ }).querySelector(".flash");
    expect(price()).not.toHaveClass("flash-up");

    await stream.send(priceEvent({ V: 101 }));
    expect(price()).toHaveClass("flash-up");
    await advance(200);
    expect(price()).not.toHaveClass("flash-up");

    await stream.send(priceEvent({ V: 100.5 }));
    expect(price()).toHaveClass("flash-down");
    await advance(200);
    await stream.send(priceEvent({ V: 100.5 }));
    expect(price()).not.toHaveClass("flash-down");
  });

  it("shows the chosen ticker in the chart and trade bar", async () => {
    await open();
    await stream.send(priceEvent({ AAPL: 100, V: 280 }));
    expect(screen.getByRole("heading", { name: "AAPL" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "V" }));
    expect(screen.getByRole("heading", { name: "V" })).toBeInTheDocument();
    expect(screen.getByLabelText("Ticker")).toHaveValue("V");
  });
});

describe("connection", () => {
  it("shows the status, and reloads data after reconnecting", async () => {
    await open();
    expect(screen.getByText("Reconnecting")).toBeInTheDocument();
    await stream.open();
    expect(screen.getByText("Live")).toBeInTheDocument();
    await stream.fail(FakeEventSource.CONNECTING);
    expect(screen.getByText("Reconnecting")).toBeInTheDocument();
    const loads = server.count("GET /api/portfolio");
    await stream.open();
    expect(screen.getByText("Live")).toBeInTheDocument();
    expect(server.count("GET /api/portfolio")).toBe(loads + 1);
  });

  it("opens a new stream if the browser gives up", async () => {
    vi.useFakeTimers();
    await open();
    const first = FakeEventSource.latest;
    await stream.fail(FakeEventSource.CLOSED);
    expect(screen.getByText("Disconnected")).toBeInTheDocument();
    await advance(5000);
    expect(FakeEventSource.latest).not.toBe(first);
    await stream.open();
    expect(screen.getByText("Live")).toBeInTheDocument();
  });

  it("warns after 60 seconds without an event, until the next one", async () => {
    vi.useFakeTimers();
    await open();
    await stream.send(priceEvent({ AAPL: 100 }));
    await advance(59_000);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await advance(1_000);
    expect(screen.getByRole("alert")).toHaveTextContent("Prices are out of date");
    await stream.send(priceEvent({ AAPL: 100 }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("explains if no prices arrive within 20 seconds", async () => {
    vi.useFakeTimers();
    await open();
    await stream.send({});
    await advance(20_000);
    expect(screen.getByRole("alert")).toHaveTextContent("No prices have arrived");
    await stream.send(priceEvent({ AAPL: 100 }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("does not expect prices when there is nothing to track", async () => {
    vi.useFakeTimers();
    server.watchlist = [];
    await open();
    await stream.send({});
    await advance(20_000);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("portfolio", () => {
  beforeEach(() => {
    server.portfolio.cash_balance = 1000;
    server.portfolio.positions = [position("AAPL", 10, 100), position("TSLA", 1, 200)];
  });

  it("values the portfolio at live prices", async () => {
    await open();
    await stream.send(priceEvent({ AAPL: 110, TSLA: 190 }));
    const header = within(screen.getByRole("banner"));
    expect(header.getByText("$2,290.00")).toBeInTheDocument();
    expect(header.getByText("+$90.00")).toHaveClass("text-up");
    const row = panel("Positions").getByRole("row", { name: /TSLA/ });
    expect(row).toHaveTextContent("TSLA1200.00190.00\u2212$10.00\u22125.00%");
  });

  it("says how old a price is when it isn't live", async () => {
    await open();
    await stream.send(priceEvent({ AAPL: 110 }));
    expect(panel("Positions").getByRole("row", { name: /TSLA/ })).toHaveTextContent(/as of Dec 30/);
    expect(panel("Positions").getByRole("row", { name: /AAPL/ })).not.toHaveTextContent("as of");
  });

  it("colours the heatmap by profit and loss", async () => {
    await open();
    await stream.send(priceEvent({ AAPL: 110, TSLA: 200 }));
    const tile = (ticker: string) =>
      document.querySelector(`[data-ticker=${ticker}] rect`)!.getAttribute("fill");
    expect(tile("AAPL")).toBe(pnlColor(10));
    expect(tile("TSLA")).toBe(pnlColor(0));

    const [red, green] = pnlColor(5).match(/\d+/g)!.map(Number);
    expect(green).toBeGreaterThan(red);
    const [lossRed, lossGreen] = pnlColor(-5).match(/\d+/g)!.map(Number);
    expect(lossRed).toBeGreaterThan(lossGreen);
    expect(pnlColor(50)).toBe(pnlColor(5));
  });

  it("reloads the value history while idle", async () => {
    vi.useFakeTimers();
    await open();
    expect(panel("Portfolio value").getByText(/every 30 seconds/)).toBeInTheDocument();
    server.history = [1, 2].map((n) => ({
      recorded_at: `2025-12-30T13:2${n}:00.000000+00:00`,
      total_value: 10000 + n,
    }));
    await advance(30_000);
    expect(
      panel("Portfolio value").getByRole("img", { name: /from \$10,001.00 to \$10,002.00/ }),
    ).toBeInTheDocument();
    expect(server.count("GET /api/portfolio")).toBe(1); // History is the only polling
  });
});

describe("watchlist", () => {
  it("adds and removes tickers", async () => {
    await open();
    await userEvent.type(screen.getByLabelText("Ticker to add"), "pypl{Enter}");
    expect(await screen.findByRole("button", { name: "PYPL" })).toBeInTheDocument();
    expect(screen.getByLabelText("Ticker to add")).toHaveValue("");
    await userEvent.click(screen.getByLabelText("Remove PYPL from the watchlist"));
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "PYPL" })).not.toBeInTheDocument(),
    );
  });

  it("shows why a ticker can't be added, and keeps the text", async () => {
    await open();
    await userEvent.type(screen.getByLabelText("Ticker to add"), "12{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("not a valid ticker");
    expect(screen.getByLabelText("Ticker to add")).toHaveValue("12");
  });
});

describe("trading", () => {
  const ids = () => server.bodies("POST /api/portfolio/trade").map((body) => body.request_id);
  const trade = { ticker: "AAPL", side: "buy", quantity: 2.5, price: 100, executed_at: "" };

  it("buys, then shows the new position", async () => {
    server.onTrade = () => {
      server.portfolio = { ...server.portfolio, positions: [position("AAPL", 2.5, 100)] };
      return json({ trade, portfolio: server.portfolio });
    };
    await open();
    await userEvent.type(screen.getByLabelText("Quantity"), "2.5");
    await userEvent.click(screen.getByRole("button", { name: "Buy" }));
    expect(await screen.findByText("Bought 2.5 AAPL at $100.00")).toBeInTheDocument();
    expect(server.bodies("POST /api/portfolio/trade")).toEqual([
      { request_id: expect.any(String), ticker: "AAPL", side: "buy", quantity: 2.5 },
    ]);
    expect(await panel("Positions").findByText("AAPL")).toBeInTheDocument();
  });

  it("shows the reason for a failed trade, and the ticker it added to the watchlist", async () => {
    server.onTrade = () => {
      server.watchlist.push("PYPL");
      return json({ detail: "PYPL is on your watchlist but has no price yet." }, 409);
    };
    await open();
    await userEvent.clear(screen.getByLabelText("Ticker"));
    await userEvent.type(screen.getByLabelText("Ticker"), "pypl");
    await userEvent.type(screen.getByLabelText("Quantity"), "1");
    await userEvent.click(screen.getByRole("button", { name: "Buy" }));
    expect(await screen.findByText(/has no price yet/)).toBeInTheDocument();
    expect(await panel("Watchlist").findByRole("button", { name: "PYPL" })).toBeInTheDocument();
  });

  it.each([
    ["no response", noResponse],
    ["a server error", () => new Response("oops", { status: 502 })],
  ])("reuses the request ID after %s", async (_, failure) => {
    server.onTrade = failure;
    await open();
    await userEvent.type(screen.getByLabelText("Quantity"), "2.5");
    await userEvent.click(screen.getByRole("button", { name: "Sell" }));
    expect(await screen.findByText(/Press Sell again: it won't trade twice/)).toBeInTheDocument();
    server.onTrade = () => json({ trade, portfolio: server.portfolio });
    await userEvent.click(screen.getByRole("button", { name: "Sell" }));
    await waitFor(() => expect(ids()).toHaveLength(2));
    expect(ids()[0]).toBe(ids()[1]);
  });

  it("uses a new request ID after an answer, or after the input changes", async () => {
    server.onTrade = () => json({ detail: "Not enough cash" }, 400);
    await open();
    const buy = screen.getByRole("button", { name: "Buy" });
    await userEvent.type(screen.getByLabelText("Quantity"), "2");
    await userEvent.click(buy);
    server.onTrade = noResponse;
    await userEvent.click(buy);
    await userEvent.type(screen.getByLabelText("Quantity"), "5{Backspace}");
    await userEvent.click(buy);
    await waitFor(() => expect(new Set(ids()).size).toBe(3));
  });

  it("asks for a quantity before sending anything", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Buy" }));
    expect(screen.getByText(/Enter a ticker and a quantity/)).toBeInTheDocument();
    expect(ids()).toEqual([]);
  });
});

describe("chat", () => {
  it("loads past messages, with interrupted actions shown as not executed", async () => {
    server.chat = [
      { role: "user", content: "Sell V", actions: null, created_at: "" },
      {
        role: "assistant",
        content: "Selling.",
        created_at: "",
        actions: {
          trades: [
            { ticker: "V", side: "sell", quantity: 1, status: "pending", price: null, error: null },
          ],
          watchlist_changes: [],
        },
      },
    ];
    await open();
    expect(chat().getByText("Sell V")).toBeInTheDocument();
    expect(chat().getByText("Not executed: sell 1 V")).toBeInTheDocument();
  });

  it("shows a loading state, then the reply with each action's result", async () => {
    let respond!: (response: Response) => void;
    server.onChat = () => new Promise((resolve) => (respond = resolve));
    await open();
    await userEvent.type(screen.getByLabelText("Message"), "Add PYPL and buy it{Enter}");
    expect(chat().getByText("Add PYPL and buy it")).toBeInTheDocument();
    expect(chat().getByText("Thinking…")).toBeInTheDocument();

    const loads = server.count("GET /api/watchlist");
    respond(
      json({
        message: "Done.",
        trades: [
          { ticker: "V", side: "buy", quantity: 2, status: "ok", price: 280, error: null },
          { ticker: "PYPL", side: "buy", quantity: 1, status: "error", price: null, error: "No price yet." },
        ],
        watchlist_changes: [{ ticker: "PYPL", action: "add", status: "ok", error: null }],
      }),
    );
    expect(await chat().findByText("Done.")).toBeInTheDocument();
    expect(chat().queryByText("Thinking…")).not.toBeInTheDocument();
    expect(chat().getByText("Added PYPL to the watchlist")).toBeInTheDocument();
    expect(chat().getByText("Bought 2 V at $280.00")).toBeInTheDocument();
    expect(chat().getByText("Didn't buy 1 PYPL. No price yet.")).toBeInTheDocument();
    await waitFor(() => expect(server.count("GET /api/watchlist")).toBe(loads + 1));
  });

  it("puts a message back after a lost response, and resends it with the same ID", async () => {
    server.onChat = noResponse;
    await open();
    await userEvent.type(screen.getByLabelText("Message"), "Buy 1 V{Enter}");
    expect(await chat().findByRole("alert")).toHaveTextContent("nothing will be done twice");
    expect(screen.getByLabelText("Message")).toHaveValue("Buy 1 V");

    server.onChat = () => json({ message: "Bought.", trades: [], watchlist_changes: [] });
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await chat().findByText("Bought.")).toBeInTheDocument();
    const [first, second] = server.bodies("POST /api/chat");
    expect(first).toEqual(second);
  });

  it("can be hidden and shown", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Hide chat" }));
    const show = screen.getByRole("button", { name: "Show chat" });
    expect(show).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(show);
    await userEvent.click(screen.getByRole("button", { name: "Close chat" }));
    expect(screen.getByRole("button", { name: "Show chat" })).toBeInTheDocument();
  });
});
