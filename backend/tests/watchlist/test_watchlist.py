"""Tests for the watchlist API."""

import pytest


def tickers(client) -> list[str]:
    return [entry["ticker"] for entry in client.get("/api/watchlist").json()]


def tracked(client) -> set[str]:
    return set(client.app.state.context.source.get_tickers())


def test_default_watchlist(client):
    response = client.get("/api/watchlist")
    assert response.status_code == 200
    assert len(response.json()) == 10
    assert set(response.json()[0]) == {"ticker", "added_at"}


def test_add_normalizes_and_tracks(client):
    response = client.post("/api/watchlist", json={"ticker": " pypl "})
    assert response.status_code == 200
    assert response.json()["ticker"] == "PYPL"
    assert tickers(client)[-1] == "PYPL"
    assert "PYPL" in tracked(client)


def test_adding_twice_returns_the_existing_entry(client):
    first = client.post("/api/watchlist", json={"ticker": "PYPL"}).json()
    assert client.post("/api/watchlist", json={"ticker": "PYPL"}).json() == first
    assert tickers(client).count("PYPL") == 1


def test_remove_stops_tracking(client):
    response = client.delete("/api/watchlist/aapl")
    assert (response.status_code, response.content) == (204, b"")
    assert "AAPL" not in tickers(client)
    assert "AAPL" not in tracked(client)
    assert client.delete("/api/watchlist/AAPL").status_code == 204  # Already gone


def test_removing_a_held_ticker_keeps_tracking_it(client, buy):
    buy("AAPL", 1)
    client.delete("/api/watchlist/AAPL")
    assert "AAPL" not in tickers(client)
    assert "AAPL" in tracked(client)


def test_ticker_added_again_resumes_from_its_saved_price(client, buy):
    cache = client.app.state.price_cache
    cache.update("AAPL", 123.45)
    buy("V", 1)  # Every trade saves all live prices
    client.delete("/api/watchlist/AAPL")
    client.post("/api/watchlist", json={"ticker": "AAPL"})
    assert cache.get_price("AAPL") == 123.45


@pytest.mark.parametrize("body", [{"ticker": "AAPL,TSLA"}, {"ticker": ""}, {"ticker": 5}, {}])
def test_invalid_ticker(client, body):
    response = client.post("/api/watchlist", json=body)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert len(tickers(client)) == 10
