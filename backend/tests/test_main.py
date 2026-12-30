"""Tests for startup, restart and the assembled app, using the real simulator."""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import create_app


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_unknown_api_path_is_404(client):
    assert client.get("/api/nope").status_code == 404


def test_restart_keeps_the_portfolio_and_prices(app_env):
    with TestClient(create_app()) as client:
        order = {"request_id": str(uuid4()), "ticker": "PYPL", "side": "buy", "quantity": 5}
        assert client.post("/api/portfolio/trade", json=order).status_code == 200
        assert client.delete("/api/watchlist/PYPL").status_code == 204
        before = client.get("/api/portfolio").json()

    with TestClient(create_app()) as client:
        after = client.get("/api/portfolio").json()
        assert client.post("/api/portfolio/trade", json=order).status_code == 200  # A retry
        assert client.get("/api/portfolio").json()["cash_balance"] == before["cash_balance"]

    assert after["cash_balance"] == before["cash_balance"]
    assert after["positions"][0]["quantity"] == 5
    # PYPL has no seed price, so without saved prices it would restart anywhere from $50-300
    price = before["positions"][0]["current_price"]
    assert abs(after["positions"][0]["current_price"] - price) < 0.06 * price
