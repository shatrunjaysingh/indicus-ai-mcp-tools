"""Sharma Furniture House (services/sample_dealer_api.py): chair orders from
Indicus Demo Bazaar, the buyer's payment page and the dealer's board."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))
os.environ.setdefault("SAMPLE_STATE_DIR", tempfile.mkdtemp())
os.environ["SAMPLE_CLIENT_API_KEY"] = ""

import sample_dealer_api as dealer
from fastapi.testclient import TestClient

client = TestClient(dealer.app)
ORDER = {
    "product_code": "CH-201",
    "colour": "Grey",
    "quantity": 12,
    "unit_price": 7900,
    "city": "Bhubaneswar",
    "buyer_name": "Rohit Das",
    "mobile": "+918826889512",
}


def setup_function() -> None:
    client.post("/reset")


def order(**changes) -> dict:
    return client.post("/orders", json={**ORDER, **changes})


def test_catalogue():
    got = client.get("/products").json()
    assert got["count"] == 12
    p = client.get("/products/ch-204").json()
    assert p["code"] == "CH-204" and p["unit"] == "set" and p["list_price"] == 5200
    assert client.get("/products/CH-999").status_code == 404


def test_order_works_out_totals_delivery_and_advance():
    r = order()
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["order_id"] == "DO-10001" and o["status"] == "Awaiting payment"
    assert o["subtotal"] == 94800 and o["delivery_charge"] == 2500 and o["state"] == "Odisha"
    assert o["total"] == 97300 and o["advance"] == 24325 and o["balance"] == 72975
    assert o["mobile"] == "+918826889512"
    assert o["pay_url"].startswith("https://") and o["pay_url"].endswith("/pay/DO-10001")
    assert o["summary"] == (
        "Order DO-10001: 12 × ErgoMax mesh office chair (Grey) at ₹7,900 = ₹94,800 + delivery "
        f"₹2,500 = ₹97,300. Pay the 25% advance ₹24,325 to confirm: {o['pay_url']}"
    )
    assert order(city="ranchi").json()["delivery_charge"] == 0
    assert order(city="Jamshedpur", quantity=2, unit_price=8900).json()["delivery_charge"] == 600
    far = order(city="Pune", quantity=1, unit_price=8900).json()
    assert far["delivery_charge"] == 0 and "quoted by the dealer" in far["delivery_note"]
    assert client.get("/orders/DO-10002").json()["city"] == "ranchi"


def test_colour_is_matched_or_refused():
    assert order(colour="grey").json()["colour"] == "Grey"
    r = order(colour="Pink")
    assert r.status_code == 422 and "Black, Grey, Blue" in r.json()["detail"]


def test_quantity_below_minimum_or_above_stock_is_refused():
    r = order(product_code="CH-207", colour="White", quantity=5, unit_price=950)
    assert r.status_code == 422 and "minimum order" in r.json()["detail"]
    r = order(product_code="CH-210", colour="Walnut", quantity=9, unit_price=14800)
    assert r.status_code == 422 and "in stock" in r.json()["detail"]


def test_price_below_floor_needs_the_dealer():
    r = order(quantity=2, unit_price=8000)
    assert r.status_code == 422 and "ask the dealer first" in r.json()["detail"]
    r = order(quantity=12, unit_price=7800)
    assert r.status_code == 422
    ok = order(quantity=2, unit_price=8000, dealer_approved=True)
    assert ok.status_code == 200 and ok.json()["dealer_approved"] is True


def test_bad_mobile_is_refused():
    assert order(mobile="12345").status_code == 422


def test_pay_page_and_paying_confirm_the_order():
    o = order().json()
    page = client.get("/pay/DO-10001")
    assert page.status_code == 200
    assert (
        "Indicus Demo Bazaar · Secure payment" in page.text
        and "Sharma Furniture House" in page.text
    )
    assert "Pay ₹24,325 now" in page.text and "no money moves" in page.text
    done = client.post("/pay/DO-10001")
    assert (
        "Payment received" in done.text
        and "Order DO-10001 confirmed with Sharma Furniture House" in done.text
    )
    assert "Dispatch in 2 days" in done.text
    got = client.get(f"/orders/{o['order_id']}").json()
    assert got["status"] == "Confirmed" and got["payment_ref"].startswith("PAY-") and got["paid_at"]
    assert "Payment received" in client.get("/pay/DO-10001").text


def test_html_is_escaped():
    order(buyer_name="<script>x</script>")
    assert "<script>x" not in client.get("/pay/DO-10001").text
    assert "<script>x" not in client.get("/board").text


def test_board_lists_orders_newest_first():
    order()
    order(buyer_name="Second Buyer", mobile="9031974521")
    client.post("/pay/DO-10001")
    board = client.get("/board").text
    assert "Sharma Furniture House · Orders from Indicus Demo Bazaar" in board
    assert 'http-equiv="refresh" content="5"' in board
    assert board.index("DO-10002") < board.index("DO-10001")
    assert "9512" in board and "8826889512" not in board
    assert "Confirmed" in board and "Awaiting payment" in board
    mine = client.get("/orders", params={"mobile": "8826889512"}).json()
    assert mine["count"] == 1 and mine["orders"][0]["order_id"] == "DO-10001"


def test_seller_of_a_product_and_its_mobile():
    assert client.get("/products/CH-205").json()["seller_id"] == "SL-101"
    s = client.get("/sellers", params={"product_code": "ch-201"}).json()
    assert s == {
        "seller_id": "SL-101",
        "name": "Sharma Furniture House",
        "contact_person": "Mr Rakesh Sharma",
        "mobile": "+919031974521",
        "city": "Ranchi",
        "address": "Main Road, Lalpur, Ranchi, Jharkhand 834001",
    }
    assert client.get("/sellers", params={"product_code": "CH-999"}).status_code == 404
    assert client.get("/sellers/SL-999").status_code == 404
    assert client.get("/sellers/sl-101").json()["name"] == "Sharma Furniture House"
    assert order().json()["seller_id"] == "SL-101"


def test_seller_mobile_is_changed_by_test_data_and_reset_restores_it():
    got = client.patch("/sellers/SL-101", json={"mobile": "88268 89512"}).json()
    assert got["mobile"] == "+918826889512"
    assert (
        client.get("/sellers", params={"product_code": "CH-201"}).json()["mobile"]
        == "+918826889512"
    )
    assert client.patch("/sellers/SL-101", json={"mobile": "123"}).status_code == 422
    client.post("/reset")
    assert client.get("/sellers/SL-101").json()["mobile"] == "+919031974521"


def test_dealer_phone_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("DEMO_DEALER_PHONE", "+919000000111")
    client.post("/reset")
    assert client.get("/sellers/SL-101").json()["mobile"] == "+919000000111"
    monkeypatch.delenv("DEMO_DEALER_PHONE")
    client.post("/reset")


def test_reset_and_unknown_order():
    order()
    client.post("/reset")
    assert client.get("/orders").json()["count"] == 0
    assert client.get("/orders/DO-10001").status_code == 404
    missing = client.get("/pay/DO-10001")
    assert missing.status_code == 404 and "not found" in missing.text
    assert client.post("/pay/DO-99999").status_code == 404


def test_guide_shows_the_dealer_masked_and_how_to_change_the_number():
    page = client.get("/guide/")
    assert page.status_code == 200
    text = page.text
    assert "Sharma Furniture House: the chair sales demo" in text
    assert "•••••• 4521" in text and "9031974521" not in text
    assert "(the default)" in text
    assert "PATCH /dealer/sellers/SL-101" in text
    assert "CH-201" in text and "CH-212" in text
    client.patch("/sellers/SL-101", json={"mobile": "8757869540"})
    text = client.get("/guide/").text
    assert "•••••• 9540" in text and "8757869540" not in text
    assert "a reset puts back •••••• 4521" in text


def test_guide_needs_no_api_key(monkeypatch):
    monkeypatch.setenv("SAMPLE_CLIENT_API_KEY", "secret-for-test")
    assert client.get("/guide/").status_code == 200
    assert client.get("/sellers/SL-101").status_code == 401


def test_a_quote_works_out_the_figures_the_order_would():
    """A demo call's agent multiplied 7,900 × 12 itself and said a number that
    does not exist; the dealer's system gives the figures instead."""
    q = client.get("/quote", params={"product_code": "CH-201", "quantity": 12, "city": "Bhubaneswar"}).json()
    assert (q["unit_price"], q["subtotal"], q["delivery_charge"], q["total"], q["advance"]) == (
        7900, 94800, 2500, 97300, 24325
    )
    assert q["summary"].startswith("12 × ₹7,900 = ₹94,800; delivery ₹2,500; total ₹97,300")
    assert not q["needs_dealer"] and q["problems"] == []
    placed = order(quantity=12, unit_price=7900, city="Bhubaneswar").json()
    assert (placed["subtotal"], placed["total"], placed["advance"]) == (94800, 97300, 24325)
    assert client.get("/orders").json()["count"] == 1  # the quote saved nothing


def test_a_quote_uses_the_list_price_below_bulk_and_flags_a_price_for_the_dealer():
    few = client.get("/quote", params={"product_code": "CH-201", "quantity": 2, "city": "Ranchi"}).json()
    assert few["unit_price"] == 8900 and few["delivery_charge"] == 0 and few["total"] == 17800
    low = client.get(
        "/quote", params={"product_code": "CH-201", "quantity": 12, "city": "Patna", "unit_price": 7000}
    ).json()
    assert low["needs_dealer"] and "without the dealer" in low["summary"]
    far = client.get("/quote", params={"product_code": "CH-201", "quantity": 12, "city": "Pune"}).json()
    assert far["delivery_charge"] == 0 and "quoted by the dealer" in far["summary"]
    assert client.get("/quote", params={"product_code": "CH-999", "quantity": 1, "city": "Patna"}).status_code == 404


def test_a_price_above_the_dealers_own_is_never_charged():
    """A voice agent on another model offered "₹8,200 for 12" (the bulk price is
    ₹7,900) and passed it on; the dealer's own price stands."""
    q = client.get(
        "/quote", params={"product_code": "CH-201", "quantity": 12, "city": "Bhubaneswar", "unit_price": 8200}
    ).json()
    assert (q["unit_price"], q["total"], q["advance"]) == (7900, 97300, 24325)
    assert q["price_rule"] != "the agreed price"
    placed = order(quantity=12, unit_price=8200).json()
    assert (placed["unit_price"], placed["total"]) == (7900, 97300)


def test_a_lower_bargained_price_is_used_and_a_blank_price_is_the_standard_one():
    q = client.get(
        "/quote", params={"product_code": "CH-201", "quantity": 2, "city": "Ranchi", "unit_price": 8500}
    ).json()
    assert q["unit_price"] == 8500 and q["price_rule"] == "the agreed price"
    body = {k: v for k, v in ORDER.items() if k != "unit_price"}
    placed = client.post("/orders", json=body).json()
    assert (placed["unit_price"], placed["total"]) == (7900, 97300)


def test_hindi_city_names_get_the_same_delivery():
    for city in ("भुवनेश्वर", "भुबनेश्वर"):
        q = client.get("/quote", params={"product_code": "CH-201", "quantity": 12, "city": city}).json()
        assert (q["delivery_charge"], q["total"]) == (2500, 97300), city
    free = client.get("/quote", params={"product_code": "CH-201", "quantity": 2, "city": "रांची"}).json()
    assert free["delivery_charge"] == 0 and "Free delivery" in free["delivery_note"]
