"""Tests for the portfolio API's status codes and response shapes."""

from uuid import uuid4

import pytest

URL = "/api/portfolio/trade"


def body(**changes) -> dict:
    return {"request_id": str(uuid4()), "ticker": "AAPL", "side": "buy", "quantity": 10} | changes


def test_new_portfolio(client):
    assert client.get("/api/portfolio").json() == {
        "cash_balance": 10000,
        "total_value": 10000,
        "unrealized_pnl": 0,
        "positions": [],
    }


def test_trade_response(client):
    response = client.post(URL, json=body())
    assert response.status_code == 200
    data = response.json()
    assert set(data["trade"]) == {"ticker", "side", "quantity", "price", "executed_at"}
    assert set(data["portfolio"]["positions"][0]) == {
        "ticker",
        "quantity",
        "avg_cost",
        "current_price",
        "unrealized_pnl",
        "pnl_percent",
        "price_as_of",
    }
    assert data["portfolio"] == client.get("/api/portfolio").json()


def test_retry_returns_the_original_trade(client):
    request = body()
    first = client.post(URL, json=request)
    again = client.post(URL, json=request)
    assert (again.status_code, again.json()) == (200, first.json())
    assert again.json()["portfolio"]["cash_balance"] == 9000


def test_history_has_a_first_point_and_one_per_trade(client):
    assert len(client.get("/api/portfolio/history").json()) == 1
    client.post(URL, json=body())
    history = client.get("/api/portfolio/history").json()
    assert len(history) == 2
    assert history[0]["recorded_at"] < history[1]["recorded_at"]


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"quantity": 1000}, 400),
        ({"side": "sell"}, 400),
        ({"quantity": 0}, 422),
        ({"quantity": "lots"}, 422),
        ({"side": "short"}, 422),
        ({"ticker": "not a ticker"}, 422),
        ({"request_id": "1"}, 422),
    ],
)
def test_errors_have_a_readable_detail(client, changes, status):
    response = client.post(URL, json=body(**changes))
    assert response.status_code == status
    assert list(response.json()) == ["detail"]
    assert isinstance(response.json()["detail"], str)
