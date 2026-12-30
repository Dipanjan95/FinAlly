import { expect, type Locator, type Page, test } from "@playwright/test";

const DEFAULT_TICKERS = ["AAPL", "GOOGL", "MSFT", "AMZN", "TSLA", "NVDA", "META", "JPM", "V", "NFLX"];

const panel = (page: Page, name: string) => page.getByRole("region", { name, exact: true });
const chat = (page: Page) => page.getByRole("complementary", { name: "Chat" });
const tickerButton = (scope: Locator, ticker: string) =>
  scope.getByRole("button", { name: ticker, exact: true });

/** The cash balance in the header, as a number. */
async function cash(page: Page): Promise<number> {
  const text = await page.getByRole("banner").locator("dt:text-is('Cash') + dd").innerText();
  return Number(text.replace(/[$,]/g, ""));
}

/** Trade through the trade bar, and return the price it filled at. */
async function trade(page: Page, side: "Buy" | "Sell", quantity: string): Promise<number> {
  const form = page.getByRole("form", { name: "Trade" });
  await form.getByLabel("Quantity").fill(quantity);
  await form.getByRole("button", { name: side }).click();
  const result = form.getByText(side === "Buy" ? /^Bought/ : /^Sold/);
  await expect(result).toBeVisible();
  return Number((await result.innerText()).split("$")[1].replace(/,/g, ""));
}

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Live", { exact: true })).toBeVisible();
});

// This one must run first: the others change the portfolio
test("a fresh start shows the default watchlist, $10,000 and moving prices", async ({ page }) => {
  await expect.poll(() => cash(page)).toBe(10000);
  await expect(panel(page, "Positions").getByText(/don.t own any shares/)).toBeVisible();

  const rows = panel(page, "Watchlist").locator("tbody tr");
  await expect(rows).toHaveCount(DEFAULT_TICKERS.length);
  for (const [i, ticker] of DEFAULT_TICKERS.entries()) {
    await expect(rows.nth(i)).toContainText(new RegExp(`^${ticker}\\s*[\\d,]+\\.\\d\\d`));
  }
  const before = await rows.allInnerTexts();
  await expect.poll(() => rows.allInnerTexts()).not.toEqual(before);
  await expect(page.getByRole("img", { name: /^AAPL price/ })).toBeVisible();
});

test("a ticker can be added to the watchlist and removed", async ({ page }) => {
  const watchlist = panel(page, "Watchlist");
  await watchlist.getByLabel("Ticker to add").fill("ko");
  await watchlist.getByRole("button", { name: "Add", exact: true }).click();
  await expect(watchlist.getByRole("row", { name: /^KO/ })).toContainText(/\d+\.\d\d/);

  await tickerButton(watchlist, "KO").click();
  await expect(page.getByRole("heading", { name: "KO", exact: true })).toBeVisible();

  await page.reload();
  await watchlist.getByRole("button", { name: "Remove KO from the watchlist" }).click();
  await expect(tickerButton(watchlist, "KO")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "AAPL", exact: true })).toBeVisible();
});

test("buying and selling updates cash and the position", async ({ page }) => {
  const positions = panel(page, "Positions");
  await expect.poll(() => cash(page)).toBeGreaterThan(0);
  await tickerButton(panel(page, "Watchlist"), "JPM").click();
  const start = await cash(page);

  const bought = await trade(page, "Buy", "2.5");
  await expect(positions.getByRole("row", { name: /^JPM/ })).toContainText(/^JPM\s*2\.5/);
  await expect(page.locator("[data-ticker=JPM]")).toBeVisible(); // In the heatmap
  await expect.poll(() => cash(page)).toBeCloseTo(start - 2.5 * bought, 1);

  const sold = await trade(page, "Sell", "2.5");
  await expect(tickerButton(positions, "JPM")).toHaveCount(0);
  await expect.poll(() => cash(page)).toBeCloseTo(start - 2.5 * bought + 2.5 * sold, 1);
});

test("a trade that can't be afforded is explained and changes nothing", async ({ page }) => {
  await expect.poll(() => cash(page)).toBeGreaterThan(0);
  const start = await cash(page);
  const form = page.getByRole("form", { name: "Trade" });
  await form.getByLabel("Quantity").fill("100000");
  await form.getByRole("button", { name: "Buy" }).click();
  await expect(form.getByText(/Not enough cash/)).toBeVisible();
  expect(await cash(page)).toBe(start);
});

test("the assistant trades and edits the watchlist, and the chat survives a reload", async ({
  page,
}) => {
  const send = async (message: string) => {
    await chat(page).getByLabel("Message").fill(message);
    await chat(page).getByRole("button", { name: "Send" }).click();
  };
  await send("Please buy some Apple");
  await expect(chat(page).getByText(/Bought 1 AAPL at \$/)).toBeVisible();
  await expect(tickerButton(panel(page, "Positions"), "AAPL")).toBeVisible();

  await send("Add a ticker");
  await expect(chat(page).getByText("Added PYPL to the watchlist")).toBeVisible();
  await expect(tickerButton(panel(page, "Watchlist"), "PYPL")).toBeVisible();

  await page.reload();
  await expect(chat(page).getByText("Please buy some Apple")).toBeVisible();
  await expect(chat(page).getByText(/Bought 1 AAPL at \$/)).toBeVisible();
});
