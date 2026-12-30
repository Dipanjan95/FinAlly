# FinAlly Frontend

The trading workstation: a Next.js app, built as a static export that the backend serves.

## Commands

```bash
npm install
npm run dev         # http://localhost:3000, with /api sent to a backend on port 8080
npm run build       # Static files in out/
npm test            # Unit tests (needs Node 22.22 or later)
npm run lint
npm run typecheck
```

`npm run dev` needs the backend running too. See the [main README](../README.md).

## Structure

- `src/app/` - The page, global styles and colours
- `src/components/` - One file per panel. `Workstation.tsx` puts them together and holds the selected ticker
- `src/lib/`
  - `usePriceStream.ts` - Live prices, price history since page load, and connection health
  - `useAccount.ts` - Portfolio, watchlist and value history
  - `api.ts`, `types.ts` - The backend's endpoints and response shapes
  - `valuation.ts` - Portfolio value at live prices
  - `requestId.ts` - IDs that make it safe to resend a trade or chat message
- `src/test/` - A fake backend and price stream for tests

## Conventions

- **Each accent colour has one job.** Yellow is the selected ticker (and warnings), blue is your portfolio and links, purple is buttons that send something, green and red are gains and losses only.
- **Gains and losses always show a sign too**, so nothing depends on telling green from red. The pair was checked for colour-blind readers; check again if you change it.
- **After every trade or chat reply, call `refresh()`**, even if it failed. A failed trade can still add a ticker to the watchlist.
- **Use the `figures` class for numbers**, so that digits line up and don't jump as prices change.
