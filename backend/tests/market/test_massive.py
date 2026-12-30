"""Tests for MassiveDataSource, using API-shaped JSON and the client's own parser."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import pytest
from massive.exceptions import BadResponse
from massive.rest.models import TickerSnapshot

from app.market.cache import PriceCache
from app.market.massive_client import (
    MassiveDataSource,
    create_client,
    extract_quote,
    extract_reference_price,
)

# 2025-12-30 13:20:00 UTC in each unit the API uses
SECONDS = 1767100800
MILLIS = SECONDS * 1_000
NANOS = SECONDS * 1_000_000_000

EMPTY_BAR = {"c": 0, "h": 0, "l": 0, "o": 0, "v": 0, "vw": 0}


def snapshot_json(ticker="AAPL", trade=190.50, minute=190.40, day=190.30, prev=188.00) -> dict:
    """One entry of the API's `tickers` array. Pass None to leave a section out."""
    data = {"ticker": ticker, "todaysChange": 0, "todaysChangePerc": 0, "updated": NANOS + 10**9}
    if trade is not None:
        data["lastTrade"] = {"c": [14], "i": "1", "p": trade, "s": 100, "t": NANOS, "x": 4}
    if minute is not None:
        data["min"] = {**EMPTY_BAR, "av": 1000, "c": minute, "t": MILLIS - 60_000, "n": 5}
    if day is not None:
        data["day"] = {**EMPTY_BAR, "c": day}
    if prev is not None:
        data["prevDay"] = {**EMPTY_BAR, "c": prev}
    return data


def snapshot(**kwargs) -> TickerSnapshot:
    return TickerSnapshot.from_dict(snapshot_json(**kwargs))


def make_source(*tickers: str) -> tuple[MassiveDataSource, PriceCache]:
    """A source that is ready to poll but has no background task."""
    cache = PriceCache()
    source = MassiveDataSource(api_key="test-key", price_cache=cache, poll_interval=60.0)
    source._client = create_client("test-key")
    source._tickers = list(tickers)
    return source, cache


async def poll(source: MassiveDataSource, *snapshots: TickerSnapshot) -> None:
    with patch.object(source, "_fetch_snapshots", return_value=list(snapshots)):
        await source._poll_once()


class TestExtractQuote:
    """Which price is used, and its conversion to a known UTC time."""

    def test_last_trade_is_nanoseconds(self):
        assert extract_quote(snapshot()) == (190.50, SECONDS)

    def test_minute_bar_is_milliseconds(self):
        assert extract_quote(snapshot(trade=None)) == (190.40, SECONDS - 60)

    def test_day_bar_uses_updated_in_nanoseconds(self):
        assert extract_quote(snapshot(trade=None, minute=None)) == (190.30, SECONDS + 1)

    @pytest.mark.parametrize("empty", [0, 0.004, None])
    def test_no_usable_price(self, empty):
        assert extract_quote(snapshot(trade=empty, minute=empty, day=empty)) is None

    def test_zero_trade_falls_through_to_minute_bar(self):
        assert extract_quote(snapshot(trade=0)) == (190.40, SECONDS - 60)

    def test_reference_price_is_previous_close(self):
        assert extract_reference_price(snapshot()) == 188.00
        assert extract_reference_price(snapshot(prev=0)) is None
        assert extract_reference_price(snapshot(prev=None)) is None


class TestPolling:
    async def test_poll_updates_cache(self):
        source, cache = make_source("AAPL", "GOOGL")
        await poll(source, snapshot(), snapshot(ticker="GOOGL", trade=175.25, prev=170.00))

        assert cache.get_price("AAPL") == 190.50
        assert cache.get("AAPL").timestamp == SECONDS
        assert cache.get("GOOGL").reference_price == 170.00
        assert cache.is_feed_fresh()

    async def test_cleared_or_missing_ticker_keeps_last_price(self):
        source, cache = make_source("AAPL", "GOOGL")
        await poll(source, snapshot(), snapshot(ticker="GOOGL"))
        before = cache.get_all()

        await poll(source, snapshot(trade=0, minute=0, day=0, prev=0))  # GOOGL is missing

        assert cache.get_all() == before

    async def test_unchanged_prices_still_bump_version(self):
        source, cache = make_source("AAPL")
        await poll(source, snapshot())
        version = cache.version
        await poll(source)
        assert cache.version > version

    @pytest.mark.parametrize("error", [BadResponse("NOT_AUTHORIZED"), RuntimeError("bug")])
    async def test_failed_poll_changes_nothing(self, error):
        source, cache = make_source("AAPL")
        with patch.object(source, "_fetch_snapshots", side_effect=error):
            await source._poll_once()  # Should not raise

        assert cache.version == 0
        assert not cache.is_feed_fresh()

    async def test_ticker_removed_during_poll_does_not_come_back(self):
        source, cache = make_source("AAPL", "GOOGL")
        source._tickers.remove("GOOGL")
        await poll(source, snapshot(), snapshot(ticker="GOOGL"))
        assert "GOOGL" not in cache

    async def test_no_tickers_makes_no_request_and_counts_as_success(self):
        source, cache = make_source()
        with patch.object(source, "_fetch_snapshots") as fetch:
            await source._poll_once()
        fetch.assert_not_called()
        assert cache.is_feed_fresh()


class TestLifecycle:
    async def test_start_polls_immediately_and_ignores_start_prices(self):
        source, cache = make_source()
        with patch.object(source, "_fetch_snapshots", return_value=[snapshot()]):
            await source.start(["AAPL", "PYPL"], start_prices={"AAPL": 1.0, "PYPL": 60.0})
        assert cache.get_price("AAPL") == 190.50
        assert "PYPL" not in cache
        await source.stop()

    async def test_stop_cancels_task_and_is_idempotent(self):
        source, _ = make_source()
        with patch.object(source, "_fetch_snapshots", return_value=[]):
            await source.start(["AAPL"])
        assert not source._task.done()
        await source.stop()
        await source.stop()
        assert source._task is None

    async def test_add_and_remove_ticker(self):
        source, cache = make_source("AAPL")
        await source.add_ticker("GOOGL", start_price=175.0)
        await source.add_ticker("GOOGL")
        assert source.get_tickers() == ["AAPL", "GOOGL"]
        assert "GOOGL" not in cache  # No price until the next poll

        await poll(source, snapshot())
        await source.remove_ticker("AAPL")
        assert source.get_tickers() == ["GOOGL"]
        assert "AAPL" not in cache


class TestRealClient:
    """The real client against a local server, so a wrong URL or field name fails."""

    @pytest.fixture
    def api(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                self.server.requests.append(self.path)
                body = json.dumps({"status": "OK", "tickers": [snapshot_json()]}).encode()
                self.send_response(self.server.status)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        server.requests, server.status = [], 200
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield server
        server.shutdown()
        server.server_close()

    async def test_request_and_response(self, api):
        source, cache = make_source("AAPL", "BRK.B")
        source._client.BASE = f"http://127.0.0.1:{api.server_port}"
        await source._poll_once()

        url = urlparse(api.requests[0])
        assert url.path == "/v2/snapshot/locale/us/markets/stocks/tickers"
        assert parse_qs(url.query)["tickers"] == ["AAPL,BRK.B"]
        assert cache.get("AAPL").price == 190.50
        assert cache.get("AAPL").timestamp == SECONDS

    @pytest.mark.parametrize("status", [401, 403, 429, 500])
    async def test_http_error_is_a_failed_poll(self, api, status):
        api.status = status
        source, cache = make_source("AAPL")
        source._client.BASE = f"http://127.0.0.1:{api.server_port}"
        await source._poll_once()

        assert len(api.requests) == 1  # No hidden retries
        assert not cache.is_feed_fresh()

    def test_timeouts_reach_the_connection_pool(self):
        pool = create_client("test-key").client.connection_from_url("https://api.massive.com")
        assert pool.timeout.connect_timeout == 5.0
        assert pool.timeout.read_timeout == 10.0
