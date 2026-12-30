"""Tests for the chat API, using mock mode."""

from uuid import uuid4

import pytest


@pytest.fixture
def send(client, monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "true")

    def _send(message, request_id=None):
        body = {"request_id": request_id or str(uuid4()), "message": message}
        return client.post("/api/chat", json=body)

    return _send


def test_buy(client, send):
    response = send("Buy some Apple")
    assert response.status_code == 200
    assert response.json() == {
        "message": "Buying 1 share of AAPL.",
        "trades": [
            {
                "ticker": "AAPL",
                "side": "buy",
                "quantity": 1,
                "status": "ok",
                "price": 100,
                "error": None,
            }
        ],
        "watchlist_changes": [],
    }
    assert client.get("/api/portfolio").json()["cash_balance"] == 9900


def test_add(client, send):
    changes = send("add PYPL").json()["watchlist_changes"]
    assert changes == [{"ticker": "PYPL", "action": "add", "status": "ok", "error": None}]
    assert client.get("/api/watchlist").json()[-1]["ticker"] == "PYPL"


def test_history(client, send):
    assert client.get("/api/chat").json() == []
    reply = send("  buy  ").json()
    user, assistant = client.get("/api/chat").json()
    assert set(user) == {"role", "content", "actions", "created_at"}
    assert (user["role"], user["content"], user["actions"]) == ("user", "buy", None)
    assert assistant["content"] == reply["message"]
    assert assistant["actions"] == {k: reply[k] for k in ("trades", "watchlist_changes")}
    assert user["created_at"] <= assistant["created_at"]


def test_retry_buys_once(client, send):
    request_id = str(uuid4())
    assert send("buy", request_id).json() == send("buy", request_id).json()
    assert client.get("/api/portfolio").json()["positions"][0]["quantity"] == 1


def test_missing_key_is_a_normal_reply(client):
    body = {"request_id": str(uuid4()), "message": "Hi"}
    response = client.post("/api/chat", json=body)
    assert response.status_code == 200
    assert "OPENROUTER_API_KEY" in response.json()["message"]


@pytest.mark.parametrize("changes", [{"message": "  "}, {"message": None}, {"request_id": "1"}])
def test_invalid_request(client, changes):
    body = {"request_id": str(uuid4()), "message": "Hi"} | changes
    response = client.post("/api/chat", json=body)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert client.get("/api/chat").json() == []
