import json
import re
from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient

from app.core.database import Base, SessionLocal, engine
from app.main import app
from app.models.models import OrderConfirmation, Restaurant
from app.simulator.order_simulator import advance_orders_once
from scripts.seed_dataset import seed_database





def _eval_token(client: TestClient, diet="veg", allergens=None, city="Bengaluru", budget=500):
    res = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert res.status_code == 200
    return res.json()["token"]


def _mcp_init(client: TestClient, token: str):
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, text/event-stream",
        "Host": "localhost:8000",
    }
    r = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "pytest-mcp", "version": "1.0"},
            },
        },
        headers=headers,
    )
    assert r.status_code == 200
    sid = r.headers.get("mcp-session-id")
    if sid:
        headers["mcp-session-id"] = sid
    return headers


def _mcp_call(client: TestClient, headers: dict, name: str, args: dict, req_id: int = 2):
    r = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": req_id, "method": "tools/call", "params": {"name": name, "arguments": args}},
        headers=headers,
    )
    assert r.status_code == 200
    return r.text


def test_mcp_preview_place_track_cancel_full_flow(client):
    token = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=1000)
    headers = _mcp_init(client, token)

    # 1. Empty cart preview -> error
    empty_prev = _mcp_call(client, headers, "preview_order", {}, 2)
    assert "empty" in empty_prev.lower()

    # 2. Add to cart & valid preview
    _mcp_call(client, headers, "add_to_cart", {"dish_id": "D0001", "quantity": 1}, 3)
    prev_text = _mcp_call(client, headers, "preview_order", {}, 4)
    m = re.search(r"(conf_[A-Za-z0-9_-]+)", prev_text)
    assert m, f"Expected confirmation_id in preview_order output: {prev_text}"
    conf_id = m.group(1)

    # 3. Cross-user confirmation rejected
    other_token = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=1000)
    other_headers = _mcp_init(client, other_token)
    cross_place = _mcp_call(client, other_headers, "place_order", {"confirmation_id": conf_id}, 5)
    assert "does not belong" in cross_place.lower() or "error" in cross_place.lower()

    # 4. Place order with valid confirmation
    place_text = _mcp_call(client, headers, "place_order", {"confirmation_id": conf_id}, 6)
    assert "PLACED" in place_text
    data_line = [l for l in place_text.splitlines() if l.startswith("data: ")][0]
    order_id = json.loads(data_line[6:])["result"]["structuredContent"]["id"]

    # 5. Reused confirmation rejected
    reuse_text = _mcp_call(client, headers, "place_order", {"confirmation_id": conf_id}, 7)
    assert "already been used" in reuse_text.lower() or "error" in reuse_text.lower()

    # 6. Track order & simulator transition
    track1 = _mcp_call(client, headers, "track_order", {"order_id": order_id}, 8)
    assert "PLACED" in track1

    db = SessionLocal()
    try:
        advance_orders_once(db)
    finally:
        db.close()

    track2 = _mcp_call(client, headers, "track_order", {"order_id": order_id}, 9)
    assert "ACCEPTED" in track2

    # 7. Cross-user track & cancel rejected
    cross_track = _mcp_call(client, other_headers, "track_order", {"order_id": order_id}, 10)
    assert "permission" in cross_track.lower() or "error" in cross_track.lower()
    cross_cancel = _mcp_call(client, other_headers, "cancel_order", {"order_id": order_id}, 11)
    assert "permission" in cross_cancel.lower() or "error" in cross_cancel.lower()

    # 8. Valid cancel while ACCEPTED
    cancel_ok = _mcp_call(client, headers, "cancel_order", {"order_id": order_id}, 12)
    assert "CANCELLED" in cancel_ok

    # 9. Duplicate cancel rejected
    cancel_dup = _mcp_call(client, headers, "cancel_order", {"order_id": order_id}, 13)
    assert "cannot be cancelled" in cancel_dup.lower() or "error" in cancel_dup.lower()

    # 10. Nonexistent order track & cancel
    no_track = _mcp_call(client, headers, "track_order", {"order_id": 999999}, 14)
    assert "not found" in no_track.lower()
    no_cancel = _mcp_call(client, headers, "cancel_order", {"order_id": 999999}, 15)
    assert "not found" in no_cancel.lower()


def test_mcp_modified_cart_invalidates_confirmation(client):
    token = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=1000)
    headers = _mcp_init(client, token)

    _mcp_call(client, headers, "add_to_cart", {"dish_id": "D0001", "quantity": 1}, 2)
    prev_text = _mcp_call(client, headers, "preview_order", {}, 3)
    conf_id = re.search(r"(conf_[A-Za-z0-9_-]+)", prev_text).group(1)

    # Modify cart after preview
    _mcp_call(client, headers, "add_to_cart", {"dish_id": "D0001", "quantity": 1}, 4)
    place_text = _mcp_call(client, headers, "place_order", {"confirmation_id": conf_id}, 5)
    assert "modified after preview" in place_text.lower() or "error" in place_text.lower()
