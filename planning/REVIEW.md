# Review of the FinAlly project plan

The single-container design fits the local demo. Before the frontend and backend work split in §13, settle three contracts both sides will depend on: which quotes can fill an order, what happens when a request is retried, and how the UI learns about committed changes.

## High priority

1. **Define when a cached quote can fill an order (§§6–8, 10).** After one successful Massive poll, later failures leave the old price in the cache. The 20-second warning covers initial load only. An order could fill hours later at that same price, and a restart with a missing quote leaves the valuation of an existing holding undefined. Track the last successful poll and the market timestamp separately. Specify how delayed data and closed markets affect fills. Show the last known valuation with its timestamp and defer a snapshot if a holding has never been priced. Test a failed poll after a good one and a restart with one held ticker missing. [Massive client](../backend/app/market/massive_client.py)

2. **Make a submitted trade safe to retry (§§8–9).** The transaction covers the ledger writes, but a response can be lost after commit. Resubmitting the manual order or chat message can buy the same shares twice. Give each submission a client-generated request ID, persist it with the outcome, and return that outcome on retry. For a chat turn with several actions, record each result with its action so a restart after the first fill cannot repeat it. Test a dropped response with enough cash for two fills and assert that the ledger contains one.

3. **Correct the Massive timestamp fixture during the §6 changes.** The client divides the last-trade timestamp by 1,000, and its unit test supplies milliseconds. Massive’s snapshot example gives a nanosecond last-trade timestamp and a millisecond minute-bar timestamp. Applying the existing conversion to the trade puts it far in the future, breaking charts and quote-age checks. Specify the conversion for each fallback, including how to timestamp a day bar without its own timestamp. Test each path against a known UTC instant using provider-shaped input. [Existing test](../backend/tests/market/test_massive.py) · [Massive snapshot example](https://massive.com/docs/rest/stocks/snapshots/full-market-snapshot)

4. **Bind the unauthenticated workstation to loopback (§§2, 11).** The Compose mapping `8080:8080` publishes the port on all host addresses by default. Anyone who can reach it can modify the shared portfolio and submit chat requests using the configured account. Use `127.0.0.1:8080:8080` for the documented localhost experience. Verify the host binding in the Compose smoke test. [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/)

## Resolve before frontend integration

5. **Specify how the watchlist and history chart refresh (§§7–10).** An AI watchlist change or a manual trade in a new symbol can change watchlist membership, but §10 only calls for a portfolio refetch. The price stream includes held-only symbols, so it cannot identify membership. Refetch the watchlist after either operation, including a trade that added a symbol and then failed for lack of a quote. Also choose how an open chart receives the 30-second and post-trade snapshots. A timed history refetch and a refresh after a fill would use the existing endpoint. Test both panels without reloading the page.

6. **Choose the first-order behavior for a newly added ticker (§§6, 8–9).** Section 9 suggests that adding PYPL before buying it makes the combined request work. With Massive, adding the ticker only schedules it for a future poll, so the buy can still fail. The simplest contract is to keep the watchlist addition, return a retryable quote-pending result for the trade, and show the two outcomes separately. Test that the first attempt records no fill and a new order succeeds after a quote arrives.

7. **Define fractional-share precision before choosing the closeout tolerance (§§7–8).** With unrestricted positive quantities, a valid purchase can be smaller than the tolerance used to delete a position. Cash could be debited for a holding that immediately disappears. Specify a minimum quantity, supported decimal places, and when cash and cost basis are rounded. Apply the same rules to manual and chat orders. Test the smallest accepted purchase and a full sale assembled from several fractional buys.

## First-launch acceptance test

8. **Exercise the advertised one-command start (§§2, 5, 11–12).** Section 2 starts with `docker compose up --build`, while §11 requires copying `.env.example` first because Compose loads `.env`. Make the environment file optional to deliver the stated first launch. Run the smoke test from a fresh checkout without credentials and verify the ten simulated prices, the $10,000 balance, and the chat configuration message. Keep the mocked chat test as a separate case.
