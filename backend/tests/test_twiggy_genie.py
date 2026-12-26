from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient

from app.core.database import Base, SessionLocal, engine
from app.main import app
from app.models.models import OrderConfirmation, Restaurant
from app.simulator.order_simulator import advance_orders_once
from scripts.seed_dataset import seed_database





def _get_eval_token(client: TestClient, diet="veg", allergens=None, city="Bengaluru", budget=500):
    res = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert "token" in data
    return data["token"]


def test_health(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_eval_token_unique_and_profile(client):
    t1 = _get_eval_token(client, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=500)
    t2 = _get_eval_token(client, diet="jain", allergens=[], city="Mumbai", budget=400)
    assert t1 != t2

    p1 = client.get("/api/profile", headers={"Authorization": f"Bearer {t1}"}).json()
    assert p1["diet"] == "veg"
    assert "peanut" in p1["allergens"]
    assert p1["city"] == "Bengaluru"

    p2 = client.get("/api/profile", headers={"Authorization": f"Bearer {t2}"}).json()
    assert p2["diet"] == "jain"
    assert p2["city"] == "Mumbai"


def test_register_and_login(client):
    email = f"test_{datetime.now().timestamp()}@example.com"
    res = client.post(
        "/api/auth/register",
        json={"email": email, "password": "password123", "full_name": "Tester", "diet": "veg", "city": "Bengaluru"},
    )
    assert res.status_code == 201
    assert "token" in res.json()

    login_res = client.post("/api/auth/login", json={"email": email, "password": "password123"})
    assert login_res.status_code == 200
    assert "token" in login_res.json()


def test_search_and_menu_diet_allergen_filters(client):
    token = _get_eval_token(client, diet="jain", allergens=["gluten"], city="Bengaluru", budget=1000)
    headers = {"Authorization": f"Bearer {token}"}

    rests = client.get("/api/restaurants", headers=headers).json()
    assert len(rests) > 0
    for r in rests:
        assert r["is_open"] is True
        assert r["estimated_eta_minutes"] >= 10

    menu = client.get(f"/api/restaurants/{rests[0]['id']}/menu", headers=headers).json()
    for d in menu["dishes"]:
        assert d["jain_friendly"] is True
        assert "gluten" not in d["allergens"]


def test_closed_restaurant_rejected(client):
    token = _get_eval_token(client, diet="nonveg", allergens=[], city="Bengaluru", budget=1000)
    headers = {"Authorization": f"Bearer {token}"}

    db = SessionLocal()
    try:
        closed_rest = db.query(Restaurant).filter(Restaurant.is_open.is_(False)).first()
        if closed_rest and closed_rest.dishes:
            dish_id = closed_rest.dishes[0].id
            res = client.post("/api/cart/items", json={"dish_id": dish_id, "quantity": 1}, headers=headers)
            assert res.status_code == 400
            assert "closed" in res.json()["detail"].lower()
    finally:
        db.close()


def test_cart_preview_confirmation_and_order_lifecycle(client):
    token = _get_eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=1000)
    headers = {"Authorization": f"Bearer {token}"}

    # R001 D0001 is Mysore Masala Dosa (veg, price 343)
    add_res = client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers)
    assert add_res.status_code == 200
    cart = add_res.json()
    assert cart["subtotal"] == 343
    assert cart["delivery_fee"] == 35
    assert cart["total"] == 378

    # Preview order
    prev = client.post("/api/orders/preview", headers=headers)
    assert prev.status_code == 200
    conf_id = prev.json()["confirmation_id"]
    assert conf_id.startswith("conf_")

    # Cross-user confirmation attempt must fail
    other_token = _get_eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=1000)
    other_res = client.post(
        "/api/orders",
        json={"confirmation_id": conf_id},
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert other_res.status_code == 400

    # Place order with valid confirmation
    order_res = client.post("/api/orders", json={"confirmation_id": conf_id}, headers=headers)
    assert order_res.status_code == 200
    order = order_res.json()
    assert order["status"] == "PLACED"
    order_id = order["id"]

    # Duplicate use of same confirmation_id must fail
    dup_res = client.post("/api/orders", json={"confirmation_id": conf_id}, headers=headers)
    assert dup_res.status_code == 400

    # Track order
    track_res = client.get(f"/api/orders/{order_id}", headers=headers)
    assert track_res.status_code == 200
    assert track_res.json()["status"] == "PLACED"

    # Cross-user order tracking must fail
    other_track = client.get(f"/api/orders/{order_id}", headers={"Authorization": f"Bearer {other_token}"})
    assert other_track.status_code == 403

    # Advance simulator once -> ACCEPTED
    db = SessionLocal()
    try:
        advance_orders_once(db)
    finally:
        db.close()

    track_res2 = client.get(f"/api/orders/{order_id}", headers=headers)
    assert track_res2.json()["status"] == "ACCEPTED"

    # Cancel order while ACCEPTED
    cancel_res = client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"


def test_expired_confirmation_rejected(client):
    token = _get_eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=1000)
    headers = {"Authorization": f"Bearer {token}"}
    client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers)
    prev = client.post("/api/orders/preview", headers=headers).json()
    conf_id = prev["confirmation_id"]

    db = SessionLocal()
    try:
        conf = db.query(OrderConfirmation).filter(OrderConfirmation.id == conf_id).first()
        conf.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()
    finally:
        db.close()

    res = client.post("/api/orders", json={"confirmation_id": conf_id}, headers=headers)
    assert res.status_code == 400
    assert "expired" in res.json()["detail"].lower()


def test_mcp_requires_bearer_auth(client):
    res = client.post("/mcp", json={"jsonrpc": "2.0", "method": "tools/list", "id": 1})
    assert res.status_code == 401


def test_chat_endpoint(client):
    token = _get_eval_token(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
    headers = {"Authorization": f"Bearer {token}"}
    res = client.post("/api/chat", json={"message": "Find vegetarian restaurants in Bengaluru"}, headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert "session_id" in data
    assert "reply" in data


def test_multiturn_search_to_cart_jain_delhi(client):
    token = _get_eval_token(client, diet="jain", allergens=[], city="Delhi", budget=500)
    headers = {"Authorization": f"Bearer {token}"}

    # Turn 1: search restaurants
    r1 = client.post("/api/chat", json={"message": "spicy jain under 500"}, headers=headers)
    assert r1.status_code == 200
    d1 = r1.json()
    sid = d1["session_id"]
    assert any(tc["tool"] == "search_restaurants" for tc in d1["tool_calls"])

    # Turn 2: add spicy veg -> must progress to get_menu + add_to_cart
    r2 = client.post("/api/chat", json={"message": "add spicy veg", "session_id": sid}, headers=headers)
    assert r2.status_code == 200
    d2 = r2.json()
    tools_called = [tc["tool"] for tc in d2["tool_calls"]]
    assert "add_to_cart" in tools_called

    # Verify cart is no longer empty
    cart = client.get("/api/cart", headers=headers).json()
    assert len(cart["items"]) >= 1
    assert cart["total"] > 0
