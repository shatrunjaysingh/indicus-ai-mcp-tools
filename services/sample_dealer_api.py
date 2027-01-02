"""Sharma Furniture House — a chair dealer listed on Indicus Demo Bazaar (sample_clients.py).

A made-up online marketplace's seller back office, for the voice sales demo:
a buyer finds a chair on Indicus Demo Bazaar and calls; the AI answers as the
dealer, agrees product, colour, quantity and price, gets the dealer's approval
when the price is below what it may agree alone, then creates the order here,
sends the buyer the payment link on WhatsApp; the buyer pays the 25% advance
on the sample page and the dealer sees the order confirmed on the board.

- Catalogue: GET /products, GET /products/{code} (list price, the lowest price
  the AI may agree, minimum order, bulk price, stock, dispatch days).
- Orders: POST /orders (prices, delivery, advance and the payment link),
  GET /orders?mobile=…, GET /orders/{order_id}.
- Pages, no key: /pay/{order_id} (the buyer's payment page) and /board (the
  dealer's order board, refreshing every 5 seconds).

Prices include 18% GST. Test data (tag "Test data"): POST /reset empties the
orders. Saved in state/dealer.json across restarts.
"""

from __future__ import annotations

import html
import os
import secrets
from datetime import datetime

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sample_clients import (
    IST,
    TestData,
    now_iso,
    public_url,
    remember_origin,
    require_key,
    valid_mobile,
)

SLUG = "dealer"
SELLER_ID = "SL-101"
DEFAULT_DEALER_PHONE = "+919031974521"
DEALER = "Sharma Furniture House"
OWNER = "Mr Rakesh Sharma"
ADDRESS = "Main Road, Lalpur, Ranchi, Jharkhand 834001"
MARKETPLACE = "Indicus Demo Bazaar"
ADVANCE_SHARE = 0.25

app = FastAPI(title=f"{DEALER} orders (sample client)", description=__doc__, version="1.0.0")
#: Every API route needs the API key; the payment page and the board do not.
KEYED = [Depends(require_key), Depends(remember_origin)]

#: (code, name, colours, list price, lowest price the AI may agree, minimum order,
#:  bulk price, bulk from, stock, dispatch days, unit, chairs per unit)
_CATALOGUE = [
    (
        "CH-201",
        "ErgoMax mesh office chair",
        "High back",
        ["Black", "Grey", "Blue"],
        8900,
        8200,
        1,
        7900,
        10,
        150,
        2,
        "chair",
        1,
    ),
    (
        "CH-202",
        "ExecPro leatherette executive chair",
        "",
        ["Black", "Brown", "Tan"],
        14500,
        13400,
        1,
        12900,
        10,
        60,
        3,
        "chair",
        1,
    ),
    (
        "CH-203",
        "Budget mid-back office chair",
        "",
        ["Black"],
        3600,
        3300,
        5,
        3100,
        25,
        400,
        2,
        "chair",
        1,
    ),
    (
        "CH-204",
        "Visitor chair, cantilever (set of 2)",
        "Priced per set of 2",
        ["Black", "Grey"],
        5200,
        4800,
        1,
        4600,
        10,
        90,
        2,
        "set",
        2,
    ),
    (
        "CH-205",
        "Gaming chair with footrest",
        "",
        ["Black-Red", "Black-Blue", "White"],
        16900,
        15500,
        1,
        15200,
        5,
        35,
        3,
        "chair",
        1,
    ),
    (
        "CH-206",
        "Cafe / dining chair, sheesham wood",
        "",
        ["Honey", "Walnut"],
        4800,
        4400,
        4,
        4200,
        24,
        120,
        4,
        "chair",
        1,
    ),
    (
        "CH-207",
        "Moulded plastic chair with arms",
        "",
        ["White", "Brown", "Green"],
        950,
        850,
        20,
        820,
        200,
        2000,
        1,
        "chair",
        1,
    ),
    (
        "CH-208",
        "Banquet chair, steel frame",
        "",
        ["Red", "Maroon", "Gold"],
        2100,
        1900,
        50,
        1850,
        300,
        800,
        5,
        "chair",
        1,
    ),
    (
        "CH-209",
        "Accent wing-back armchair",
        "",
        ["Mustard", "Teal", "Grey"],
        11500,
        10500,
        1,
        10400,
        5,
        22,
        3,
        "chair",
        1,
    ),
    (
        "CH-210",
        "Sheesham rocking chair",
        "",
        ["Teak finish", "Walnut"],
        14800,
        13900,
        1,
        13500,
        5,
        8,
        4,
        "chair",
        1,
    ),
    (
        "CH-211",
        "Auditorium / lecture chair with writing pad",
        "",
        ["Black", "Blue"],
        3900,
        3600,
        25,
        3450,
        100,
        300,
        7,
        "chair",
        1,
    ),
    (
        "CH-212",
        "Revolving bar stool, height adjustable",
        "",
        ["Black", "White"],
        3400,
        3100,
        2,
        3000,
        10,
        70,
        2,
        "chair",
        1,
    ),
]


def inr(amount: float) -> str:
    """Indian grouping: 94800 → 94,800; 1234567 → 12,34,567."""
    n = round(amount)
    sign, s = ("-" if n < 0 else ""), str(abs(n))
    if len(s) <= 3:
        return sign + s
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return sign + ",".join(groups + [tail])


def _product(row: tuple) -> dict:
    code, name, detail, colours, price, lowest, minimum, bulk, bulk_from, stock, days, unit, per = (
        row
    )
    each = "set" if unit == "set" else "each"
    return {
        "code": code,
        "name": name,
        "detail": detail,
        "colours": colours,
        "list_price": price,
        "lowest_price": lowest,
        "minimum_order": minimum,
        "bulk_price": bulk,
        "bulk_from": bulk_from,
        "bulk_rule": f"₹{inr(bulk)} {'per set' if unit == 'set' else each} for {bulk_from}+"
        + (" sets" if unit == "set" else ""),
        "stock": stock,
        "dispatch_days": days,
        "unit": unit,
        "chairs_per_unit": per,
        "prices_include_gst": True,
        "seller_id": SELLER_ID,
    }


PRODUCTS = {row[0]: _product(row) for row in _CATALOGUE}

# ---- delivery ------------------------------------------------------------------

_CITY_STATE = {
    "ranchi": "Jharkhand",
    "jamshedpur": "Jharkhand",
    "dhanbad": "Jharkhand",
    "bokaro": "Jharkhand",
    "bokaro steel city": "Jharkhand",
    "hazaribagh": "Jharkhand",
    "deoghar": "Jharkhand",
    "patna": "Bihar",
    "gaya": "Bihar",
    "muzaffarpur": "Bihar",
    "bhagalpur": "Bihar",
    "bhubaneswar": "Odisha",
    "cuttack": "Odisha",
    "rourkela": "Odisha",
    "puri": "Odisha",
    "kolkata": "West Bengal",
    "howrah": "West Bengal",
    "durgapur": "West Bengal",
    "asansol": "West Bengal",
    "siliguri": "West Bengal",
    "jharkhand": "Jharkhand",
    "bihar": "Bihar",
    "odisha": "Odisha",
    "orissa": "Odisha",
    "west bengal": "West Bengal",
    # As a Hindi-speaking caller's words reach the system: Devanagari.
    "रांची": "Jharkhand",
    "राँची": "Jharkhand",
    "जमशेदपुर": "Jharkhand",
    "धनबाद": "Jharkhand",
    "बोकारो": "Jharkhand",
    "हज़ारीबाग": "Jharkhand",
    "हजारीबाग": "Jharkhand",
    "देवघर": "Jharkhand",
    "पटना": "Bihar",
    "गया": "Bihar",
    "मुज़फ़्फ़रपुर": "Bihar",
    "मुजफ्फरपुर": "Bihar",
    "भागलपुर": "Bihar",
    "भुवनेश्वर": "Odisha",
    "भुबनेश्वर": "Odisha",
    "कटक": "Odisha",
    "राउरकेला": "Odisha",
    "पुरी": "Odisha",
    "कोलकाता": "West Bengal",
    "कलकत्ता": "West Bengal",
    "हावड़ा": "West Bengal",
    "दुर्गापुर": "West Bengal",
    "आसनसोल": "West Bengal",
    "सिलीगुड़ी": "West Bengal",
}
_NEARBY = {"Bihar", "Odisha", "West Bengal"}


def delivery(city: str, chairs: int) -> tuple[str, int, str]:
    """(state, charge ₹, note) for `chairs` chairs to `city`."""
    key = " ".join(city.lower().replace(",", " ").split())
    state = _CITY_STATE.get(key, "Other")
    big = chairs > 10
    if key in ("ranchi", "रांची", "राँची"):
        return state, 0, "Free delivery within Ranchi city."
    if state == "Jharkhand":
        return (
            state,
            1500 if big else 600,
            f"Jharkhand delivery for {'more than' if big else 'up to'} 10 chairs.",
        )
    if state in _NEARBY:
        return (
            state,
            2500 if big else 1200,
            f"{state} delivery for {'more than' if big else 'up to'} 10 chairs.",
        )
    return (
        state,
        0,
        "Delivery outside Jharkhand, Bihar, Odisha and West Bengal is quoted by the dealer.",
    )


# ---- orders --------------------------------------------------------------------


def _seed() -> dict[str, dict]:
    """No orders, and the one seller. Its mobile is where the platform rings the
    dealer for approval: DEMO_DEALER_PHONE, else the default; a tester puts their
    own with PATCH /sellers/{seller_id}, saved until a reset."""
    phone = os.environ.get("DEMO_DEALER_PHONE") or DEFAULT_DEALER_PHONE
    seller = {
        "seller_id": SELLER_ID,
        "name": DEALER,
        "contact_person": OWNER,
        "mobile": phone,
        "city": "Ranchi",
        "address": ADDRESS,
        "marketplace": MARKETPLACE,
    }
    return {"orders": {}, "sellers": {SELLER_ID: seller}}


DB = TestData(SLUG, _seed)


def _find(code: str) -> dict:
    p = PRODUCTS.get((code or "").strip().upper())
    if p is None:
        raise HTTPException(404, f"No product {code}. Codes run CH-201 to CH-212.")
    return p


def _in_stock(p: dict) -> int:
    taken = sum(o["quantity"] for o in DB["orders"].values() if o["product_code"] == p["code"])
    return max(p["stock"] - taken, 0)


def _view_product(p: dict) -> dict:
    return {**p, "in_stock": _in_stock(p)}


def _order_no(order_id: str) -> int:
    try:
        return int(order_id.split("-")[-1])
    except ValueError:
        return 0


def _newest_first(orders: list[dict]) -> list[dict]:
    return sorted(orders, key=lambda o: _order_no(o["order_id"]), reverse=True)


@app.get(
    "/products",
    dependencies=KEYED,
    operation_id="listDealerProducts",
    summary="The dealer's chair catalogue",
    description="Every chair the dealer sells: colours, list price, the lowest price that may be "
    "agreed without asking the dealer, minimum order, bulk price, stock and dispatch days. "
    "Prices include 18% GST.",
)
def list_products() -> dict:
    items = [_view_product(p) for p in PRODUCTS.values()]
    return {"dealer": DEALER, "marketplace": MARKETPLACE, "count": len(items), "products": items}


def _seller(seller_id: str) -> dict:
    s = DB["sellers"].get((seller_id or "").strip().upper())
    if s is None:
        raise HTTPException(404, f"No seller {seller_id}.")
    return s


def _seller_view(s: dict) -> dict:
    return {k: s[k] for k in ("seller_id", "name", "contact_person", "mobile", "city", "address")}


@app.get(
    "/sellers",
    dependencies=KEYED,
    operation_id="findSellerOfProduct",
    summary="The seller of a product: name, contact person and mobile",
    description="Who sells this product, and the mobile to call them on (to ask the dealer to "
    "approve a price, for example). 404 for an unknown product code.",
)
def find_seller(product_code: str = Query(..., description="Product code, e.g. CH-201.")) -> dict:
    return _seller_view(_seller(_find(product_code)["seller_id"]))


@app.get(
    "/sellers/{seller_id}",
    dependencies=KEYED,
    operation_id="getSeller",
    summary="One seller by id (SL-101)",
)
def get_seller(seller_id: str) -> dict:
    return _seller_view(_seller(seller_id))


class SellerPatch(BaseModel):
    mobile: str = Field(..., description="The dealer's mobile, e.g. your own phone for a test.")


@app.patch(
    "/sellers/{seller_id}",
    dependencies=KEYED,
    operation_id="testSetSellerMobile",
    tags=["Test data"],
    summary="Change the dealer's mobile (saved until a reset)",
)
def set_seller_mobile(seller_id: str, body: SellerPatch) -> dict:
    s = _seller(seller_id)
    s["mobile"] = valid_mobile(body.mobile)
    DB.save()
    return _seller_view(s)


@app.get(
    "/products/{code}",
    dependencies=KEYED,
    operation_id="getDealerProduct",
    summary="One chair by its product code (CH-201…CH-212)",
)
def get_product(code: str) -> dict:
    return _view_product(_find(code))


class OrderIn(BaseModel):
    product_code: str = Field(..., description="Product code from the catalogue, e.g. CH-201.")
    colour: str = Field(..., description="One of the product's colours, e.g. Grey.")
    quantity: int = Field(..., ge=1, description="How many (sets, for a product sold in sets).")
    unit_price: float | None = Field(
        None,
        gt=0,
        description="A lower price per chair (per set for sets) the buyer bargained for, in rupees, "
        "GST included; blank for the standard price. A price above the standard one is ignored.",
    )
    city: str = Field(..., description="Delivery city, e.g. Ranchi, Patna, Bhubaneswar, Kolkata.")
    buyer_name: str = Field(..., min_length=1, description="The buyer's name.")
    mobile: str = Field(
        ..., description="The buyer's mobile; the payment link goes here on WhatsApp."
    )
    dealer_approved: bool = Field(
        False,
        description="True only when the dealer has approved a price "
        "below the lowest price that may be agreed.",
    )
    note: str | None = Field(None, description="Anything else agreed with the buyer.")


@app.post(
    "/orders",
    dependencies=KEYED,
    operation_id="createDealerOrder",
    summary="Create an order once product, colour, quantity and price are agreed",
    description="Checks the colour, minimum order, stock and price, works out delivery, the 25% "
    "advance and the balance, and returns the order with `pay_url` (the buyer's "
    "payment page) and `summary` (one line to send the buyer on WhatsApp). A price "
    "below the product's lowest price (or its bulk price, for a bulk quantity) is "
    "refused unless dealer_approved is true.",
)
def create_order(body: OrderIn) -> dict:
    p = _find(body.product_code)
    colour = next((c for c in p["colours"] if c.lower() == body.colour.strip().lower()), None)
    if colour is None:
        raise HTTPException(
            422, f"{p['name']} comes in {', '.join(p['colours'])}; not {body.colour}."
        )
    units = "sets" if p["unit"] == "set" else "chairs"
    if body.quantity < p["minimum_order"]:
        raise HTTPException(
            422, f"The minimum order for {p['name']} is {p['minimum_order']} {units}."
        )
    left = _in_stock(p)
    if body.quantity > left:
        raise HTTPException(422, f"Only {left} {units} of {p['name']} in stock.")
    asked, _rule, floor = _price(p, body.quantity, body.unit_price)
    if asked < floor and not body.dealer_approved:
        raise HTTPException(
            422,
            f"₹{inr(asked)} is below what can be agreed without the dealer "
            f"(₹{inr(floor)} for {body.quantity} {units}): ask the dealer first.",
        )
    mobile = valid_mobile(body.mobile)
    unit_price, subtotal, state, charge, delivery_note, total, advance = _amounts(
        p, body.quantity, asked, body.city
    )
    order_id = DB.next_id("orders", "DO-", 10001)
    pay_url = public_url(SLUG, f"pay/{order_id}")
    order = {
        "order_id": order_id,
        "status": "Awaiting payment",
        "marketplace": MARKETPLACE,
        "dealer": DEALER,
        "seller_id": p["seller_id"],
        "product_code": p["code"],
        "product_name": p["name"],
        "colour": colour,
        "quantity": body.quantity,
        "unit": p["unit"],
        "unit_price": unit_price,
        "list_price": p["list_price"],
        "subtotal": subtotal,
        "city": body.city.strip(),
        "state": state,
        "delivery_charge": charge,
        "delivery_note": delivery_note,
        "total": total,
        "advance": advance,
        "balance": total - advance,
        "dispatch_days": p["dispatch_days"],
        "buyer_name": body.buyer_name.strip(),
        "mobile": mobile,
        "dealer_approved": body.dealer_approved,
        "note": body.note,
        "created_at": now_iso(),
        "paid_at": None,
        "payment_ref": None,
        "pay_url": pay_url,
    }
    DB["orders"][order_id] = order
    DB.save()
    return {**order, "summary": _summary(order)}


def _price(p: dict, quantity: int, asked: float | None) -> tuple[float, str, float]:
    """(price per chair, where it came from, the lowest agreeable without the dealer).

    The standard price is the bulk price from the quantity, else the list price.
    A price asked for is used only when it is lower (a buyer's bargain); a higher
    one is never charged: the dealer's own price stands, whatever was said."""
    bulk = quantity >= p["bulk_from"]
    standard = p["bulk_price"] if bulk else p["list_price"]
    floor = min(p["lowest_price"], p["bulk_price"]) if bulk else p["lowest_price"]
    if asked and asked < standard:
        return asked, "the agreed price", floor
    return standard, (p["bulk_rule"] if bulk else "the list price"), floor


def _amounts(p: dict, quantity: int, unit_price: float, city: str) -> tuple:
    """(unit price, subtotal, state, delivery charge, delivery note, total, advance):
    the one place an order's and a quote's figures are worked out."""
    unit_price = round(float(unit_price), 2)
    unit_price = int(unit_price) if unit_price.is_integer() else unit_price
    subtotal = round(unit_price * quantity)
    state, charge, note = delivery(city, quantity * p["chairs_per_unit"])
    total = subtotal + charge
    return unit_price, subtotal, state, charge, note, total, round(total * ADVANCE_SHARE)


@app.get(
    "/quote",
    dependencies=KEYED,
    operation_id="quoteDealerOrder",
    summary="The price of an order before it is placed: unit price, delivery, total, advance",
    description="Works out an order's figures exactly as POST /orders would: the price per chair "
    "(the bulk price from its quantity, or the price agreed), the delivery charge for the city, "
    "the total and the 25% advance. Read the figures from here rather than working them out. "
    "Nothing is saved.",
)
def quote(
    product_code: str = Query(..., description="Product code, e.g. CH-201."),
    quantity: int = Query(..., ge=1, description="How many (sets, for a product sold in sets)."),
    city: str = Query(..., description="Delivery city, e.g. Bhubaneswar."),
    unit_price: float | None = Query(
        None,
        gt=0,
        description="Only a lower price per chair the buyer bargained for; blank for the "
        "standard price. A price above the standard one is ignored.",
    ),
) -> dict:
    p = _find(product_code)
    units = "sets" if p["unit"] == "set" else "chairs"
    asked, rule, floor = _price(p, quantity, unit_price)
    price, subtotal, _state, charge, note, total, advance = _amounts(p, quantity, asked, city)
    problems = []
    if quantity < p["minimum_order"]:
        problems.append(f"The minimum order is {p['minimum_order']} {units}.")
    if quantity > _in_stock(p):
        problems.append(f"Only {_in_stock(p)} {units} in stock.")
    out = {
        "product_code": p["code"],
        "product_name": p["name"],
        "colours": p["colours"],
        "quantity": quantity,
        "unit_price": price,
        "price_rule": rule,
        "subtotal": subtotal,
        "city": city.strip(),
        "delivery_charge": charge,
        "delivery_note": note,
        "total": total,
        "advance": advance,
        "balance": total - advance,
        "needs_dealer": price < floor,
        "problems": problems,
    }
    deliv = f"delivery ₹{inr(charge)}" if charge else note
    out["summary"] = (
        f"{quantity} × ₹{inr(price)} = ₹{inr(subtotal)}; {deliv}; total ₹{inr(total)}; "
        f"advance (25%) ₹{inr(advance)}."
        + (" Below what may be agreed without the dealer." if out["needs_dealer"] else "")
        + (" " + " ".join(problems) if problems else "")
    )
    return out


def _summary(o: dict) -> str:
    if o["delivery_charge"]:
        deliv = f"+ delivery ₹{inr(o['delivery_charge'])}"
    elif o["state"] == "Other":
        deliv = "+ delivery (quoted by the dealer)"
    else:
        deliv = "+ free delivery"
    return (
        f"Order {o['order_id']}: {o['quantity']} × {o['product_name']} ({o['colour']}) at "
        f"₹{inr(o['unit_price'])} = ₹{inr(o['subtotal'])} {deliv} = ₹{inr(o['total'])}. "
        f"Pay the 25% advance ₹{inr(o['advance'])} to confirm: {o['pay_url']}"
    )


@app.get(
    "/orders",
    dependencies=KEYED,
    operation_id="listDealerOrders",
    summary="A buyer's orders by mobile, newest first (all orders without a mobile)",
)
def list_orders(
    mobile: str | None = Query(None, description="The buyer's mobile, any format."),
) -> dict:
    orders = list(DB["orders"].values())
    if mobile:
        phone = valid_mobile(mobile)
        orders = [o for o in orders if o["mobile"] == phone]
    orders = _newest_first(orders)
    return {
        "mobile": mobile,
        "count": len(orders),
        "orders": [{**o, "summary": _summary(o)} for o in orders],
    }


@app.get(
    "/orders/{order_id}",
    dependencies=KEYED,
    operation_id="getDealerOrder",
    summary="One order: its status (Awaiting payment / Confirmed), amounts and payment link",
)
def get_order(order_id: str) -> dict:
    o = DB["orders"].get(order_id.strip().upper())
    if o is None:
        raise HTTPException(404, f"No order {order_id}.")
    return {**o, "summary": _summary(o)}


@app.post(
    "/reset",
    dependencies=KEYED,
    operation_id="testReset",
    tags=["Test data"],
    summary="Empty the orders and restore the seller (the catalogue stays)",
)
def reset() -> dict:
    return DB.reset()


# ---- pages: the buyer's payment page and the dealer's board ---------------------------

_STYLE = """
:root{--ink:#1d2433;--muted:#667085;--line:#e4e7ec;--bg:#f6f7f9;--card:#fff;--accent:#1f6feb;
--ok:#067647;--okbg:#dcfae6;--wait:#b54708;--waitbg:#fef0c7}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,sans-serif;color:var(--ink);
background:var(--bg)}header{background:#13203b;color:#fff;padding:14px 16px;font-weight:600}
main{max-width:460px;margin:0 auto;padding:16px}.card{background:var(--card);border:1px solid var(--line);
border-radius:12px;padding:16px;margin-bottom:12px}h1{font-size:1.2rem;margin:0 0 4px}
.muted{color:var(--muted);font-size:.9rem}table{width:100%;border-collapse:collapse}
td{padding:6px 0;vertical-align:top}td.r{text-align:right;white-space:nowrap}
tr.total td{border-top:1px solid var(--line);font-weight:600;padding-top:10px}
tr.due td{font-weight:700;font-size:1.05rem;color:var(--accent)}
button{width:100%;padding:16px;font-size:1.1rem;font-weight:600;border:0;border-radius:10px;
background:var(--accent);color:#fff;cursor:pointer}.note{color:var(--muted);font-size:.8rem;
text-align:center;margin-top:10px}.tick{font-size:2.4rem;color:var(--ok)}
.badge{display:inline-block;padding:3px 9px;border-radius:999px;font-size:.8rem;font-weight:600}
.ok{background:var(--okbg);color:var(--ok)}.wait{background:var(--waitbg);color:var(--wait)}
"""


def _e(value: object) -> str:
    return html.escape(str(value))


def _shell(title: str, body: str, header: str, wide: bool = False, refresh: bool = False) -> str:
    meta = '<meta http-equiv="refresh" content="5">' if refresh else ""
    width = "main{max-width:1100px}.grid td{padding:8px 6px}" if wide else ""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"{meta}<title>{_e(title)}</title><style>{_STYLE}{width}</style></head>"
        f"<body><header>{_e(header)}</header><main>{body}</main></body></html>"
    )


_PAY_HEADER = f"{MARKETPLACE} · Secure payment"
_SAMPLE_NOTE = '<p class="note">Sample payment page — no money moves.</p>'


def _lines(o: dict) -> str:
    unit = "set" if o["unit"] == "set" else "chair"
    deliv = (
        f"₹{inr(o['delivery_charge'])}"
        if o["delivery_charge"]
        else ("Quoted by the dealer" if o["state"] == "Other" else "Free")
    )
    rows = [
        (
            (
                f"{_e(o['product_name'])} ({_e(o['colour'])})<br>"
                f"<span class='muted'>{_e(o['quantity'])} × ₹{inr(o['unit_price'])} per {unit}</span>"
            ),
            f"₹{inr(o['subtotal'])}",
        ),
        (f"Delivery to {_e(o['city'])}", deliv),
    ]
    body = "".join(
        f"<tr><td>{label}</td><td class='r'>{_e(amount)}</td></tr>" for label, amount in rows
    )
    return (
        f"<table>{body}"
        f"<tr class='total'><td>Total (GST included)</td><td class='r'>₹{inr(o['total'])}</td></tr>"
        f"<tr class='due'><td>Advance due now (25%)</td><td class='r'>₹{inr(o['advance'])}</td></tr>"
        f"<tr><td class='muted'>Balance before dispatch</td><td class='r muted'>₹{inr(o['balance'])}</td></tr>"
        "</table>"
    )


def _not_found(order_id: str) -> HTMLResponse:
    body = (
        "<div class='card'><h1>Payment link not found</h1>"
        f"<p class='muted'>There is no order {_e(order_id)}. Please check the link the seller sent "
        "you, or ask them to send it again.</p></div>"
    )
    return HTMLResponse(_shell("Payment link not found", body, _PAY_HEADER), status_code=404)


def _confirmed(o: dict) -> str:
    body = (
        "<div class='card' style='text-align:center'><div class='tick'>&#10003;</div>"
        "<h1>Payment received</h1>"
        f"<p>Order {_e(o['order_id'])} confirmed with {_e(DEALER)}</p>"
        f"<p class='muted'>Dispatch in {_e(o['dispatch_days'])} days</p></div>"
        f"<div class='card'><p class='muted'>Paid ₹{inr(o['advance'])} · Ref {_e(o['payment_ref'])} · "
        f"{_e(_when(o['paid_at']))}</p>{_lines(o)}</div>{_SAMPLE_NOTE}"
    )
    return _shell(f"Order {o['order_id']} confirmed", body, _PAY_HEADER)


@app.get("/pay/{order_id}", response_class=HTMLResponse, include_in_schema=False)
def pay_page(order_id: str):
    o = DB["orders"].get(order_id.strip().upper())
    if o is None:
        return _not_found(order_id)
    if o["status"] == "Confirmed":
        return _confirmed(o)
    body = (
        f"<div class='card'><p class='muted'>Seller</p><h1>{_e(DEALER)}</h1>"
        f"<p class='muted'>{_e(ADDRESS)}</p></div>"
        f"<div class='card'><p class='muted'>Order {_e(o['order_id'])} · for {_e(o['buyer_name'])}</p>"
        f"{_lines(o)}</div>"
        f"<form method='post'><button type='submit'>Pay ₹{inr(o['advance'])} now</button></form>"
        f"{_SAMPLE_NOTE}"
    )
    return _shell(f"Pay {DEALER} · {o['order_id']}", body, _PAY_HEADER)


@app.post("/pay/{order_id}", response_class=HTMLResponse, include_in_schema=False)
def pay_now(order_id: str):
    o = DB["orders"].get(order_id.strip().upper())
    if o is None:
        return _not_found(order_id)
    if o["status"] != "Confirmed":
        o.update(
            status="Confirmed", paid_at=now_iso(), payment_ref=f"PAY-{secrets.token_hex(3).upper()}"
        )
        DB.save()
    return _confirmed(o)


def _when(iso: str | None) -> str:
    if not iso:
        return "—"
    try:
        return datetime.fromisoformat(iso).astimezone(IST).strftime("%d %b, %I:%M %p")
    except ValueError:
        return iso


def _masked(mobile: str) -> str:
    return "•••••• " + mobile[-4:] if len(mobile) >= 4 else mobile


@app.get("/board", response_class=HTMLResponse, include_in_schema=False)
def board() -> str:
    seller = DB["sellers"].get(SELLER_ID, {})
    title = f"{seller.get('name') or DEALER} · Orders from {MARKETPLACE}"
    orders = _newest_first(list(DB["orders"].values()))
    rows = []
    for o in orders:
        ok = o["status"] == "Confirmed"
        badge = f"<span class='badge {'ok' if ok else 'wait'}'>{_e(o['status'])}</span>"
        rows.append(
            "<tr>"
            f"<td>{_e(o['order_id'])}</td><td>{_e(o['buyer_name'])}<br>"
            f"<span class='muted'>{_e(_masked(o['mobile']))} · {_e(o['city'])}</span></td>"
            f"<td>{_e(o['product_name'])}<br><span class='muted'>{_e(o['colour'])}</span></td>"
            f"<td class='r'>{_e(o['quantity'])}</td><td class='r'>₹{inr(o['total'])}</td>"
            f"<td class='r'>₹{inr(o['advance'])}</td><td>{badge}</td>"
            f"<td class='muted'>{_e(_when(o['created_at']))}</td>"
            f"<td class='muted'>{_e(_when(o['paid_at']))}</td></tr>"
        )
    confirmed = sum(1 for o in orders if o["status"] == "Confirmed")
    head = "".join(
        f"<th style='text-align:left;padding:8px 6px;border-bottom:1px solid var(--line)'>{h}</th>"
        for h in (
            "Order",
            "Buyer",
            "Product",
            "Qty",
            "Total",
            "Advance",
            "Status",
            "Created",
            "Paid",
        )
    )
    table = (
        f"<div style='overflow-x:auto'><table class='grid' style='min-width:760px'><tr>{head}</tr>{''.join(rows)}</table></div>"
        if rows
        else "<p class='muted'>No orders yet. New orders appear here within 5 seconds.</p>"
    )
    body = (
        f"<div class='card'><h1>{_e(title)}</h1>"
        f"<p class='muted'>{_e(OWNER)} · {_e(ADDRESS)} · {len(orders)} orders, {confirmed} confirmed · "
        f"refreshes every 5 seconds</p></div><div class='card'>{table}</div>"
        "<p class='note'>Sample dealer board — no money moves.</p>"
    )
    return _shell(title, body, f"{MARKETPLACE} · Seller board", wide=True, refresh=True)


# ---- the demo guide (docs.indicus-ai.com/dealer/guide) ------------------------------

#: Mounted, not a route: the dealer's own routes all need the API key, and a
#: mounted app is outside them, so the guide is readable by anyone the docs
#: site lets in. It shows the dealer's mobile with its last four digits only.
guide_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@guide_app.get("/", response_class=HTMLResponse, include_in_schema=False)
def guide() -> str:
    """The chair sales demo for people: the dealer, the chairs, the script, and
    how to put a real phone in as the dealer's."""
    seller = DB["sellers"].get(SELLER_ID, {})
    mobile = seller.get("mobile") or ""
    default = os.environ.get("DEMO_DEALER_PHONE") or DEFAULT_DEALER_PHONE
    chairs = "".join(
        f"<tr><td><b>{_e(p['code'])}</b></td><td>{_e(p['name'])}<br>"
        f"<span class='muted'>{_e(', '.join(p['colours']))}</span></td>"
        f"<td class='r'>₹{inr(p['list_price'])}</td><td class='r'>₹{inr(p['lowest_price'])}</td>"
        f"<td class='r'>{_e(p['minimum_order'])}</td><td>{_e(p['bulk_rule'])}</td>"
        f"<td class='r'>{_in_stock(p)}</td></tr>"
        for p in PRODUCTS.values()
    )
    head = "".join(
        f"<th>{h}</th>"
        for h in ("Code", "Chair", "List", "Lowest alone", "Min", "Bulk", "In stock")
    )
    calls = "".join(
        f"<tr><td><code>{_e(c)}</code></td><td>{_e(w)}</td></tr>"
        for c, w in (
            ("GET /quote", "the figures for an order: price per chair, delivery, total, advance"),
            ("GET /sellers?product_code=", "the dealer of a chair and the mobile to ring them on"),
            ("POST /orders", "the order once the buyer and the dealer agree; returns the payment link"),
            ("GET /products, /products/{code}", "the catalogue, if the bot is given it"),
        )
    )
    body = f"""<style>.grid th{{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line)}}
h2{{font-size:1.05rem;margin:0 0 8px}}pre{{background:var(--bg);padding:10px;border-radius:8px;overflow-x:auto}}</style>
<div class='card'><p><a href='/datasets'>← All demo data</a></p>
<h1>{_e(DEALER)}: the chair sales demo</h1>
<p>A buyer finds a chair on {_e(MARKETPLACE)}, a made-up marketplace, and presses Call. The
AI answers for the dealer: it answers questions about the chairs, agrees colour, quantity
and price, and when the buyer wants the dealer (or a price below what it may agree alone)
it rings the dealer's mobile and asks, or joins the buyer and the dealer on one call.
Then it creates the order here and sends the buyer the payment link.</p></div>
<div class='card'><h2>The dealer</h2>
<p><b>{_e(seller.get('name') or DEALER)}</b>, {_e(seller.get('contact_person') or OWNER)},
{_e(seller.get('address') or ADDRESS)}<br>
Mobile the AI rings: <b>{_e(_masked(mobile))}</b>
{"(the default)" if mobile == default else "(set by a tester; a reset puts back " + _e(_masked(default)) + ")"}</p>
<h2>Putting a real phone in as the dealer's</h2>
<p>In the <a href='/dealer/docs#/Test%20data'>API reference</a>, press <i>Authorize</i> and give
the sample key, then <i>Try it out</i> on <code>PATCH /sellers/{{seller_id}}</code>:</p>
<pre>PATCH /dealer/sellers/SL-101
{{"mobile": "9876543210"}}</pre>
<p>It is saved across restarts until a reset. For a number that survives resets too, set
<code>DEMO_DEALER_PHONE</code> in <code>indicus-ai-mcp-tools/.env</code> and restart the
container. Numbers here show their last four digits only.</p></div>
<div class='card'><h2>The chairs</h2><p class='muted'>Prices include 18% GST. “Lowest alone”
is the lowest price the AI may agree without asking the dealer.</p>
<div style='overflow-x:auto'><table class='grid'><tr>{head}</tr>{chairs}</table></div></div>
<div class='card'><h2>The script</h2>
<p><b>Buyer</b> rings the line from the listing: “I want 12 of the ErgoMax chairs in grey.
What is the best price?”</p>
<p><b>AI</b> gives the price and the delivery charge for the buyer's city. Asked for less than
it may agree alone, or to speak to the dealer, it says it will check with the dealer.</p>
<p><b>Dealer's phone rings</b>: the AI asks for approval (or joins the two). After a yes it
creates the order and sends the payment link on WhatsApp or SMS.</p>
<p><b>Buyer pays</b> the 25% advance on the sample payment page; the order turns Confirmed on
the <a href='/dealer/board'>dealer's board</a> within 5 seconds. No money moves.</p></div>
<div class='card'><h2>What the bot calls</h2>
<div style='overflow-x:auto'><table class='grid'><tr><th>Call</th><th>What for</th></tr>{calls}</table></div>
<p><code>POST /reset</code> (with the API key) empties the orders and puts the dealer's
default mobile back. The full API is at <a href='/dealer/docs'>API reference</a>.</p></div>"""
    return _shell(f"{DEALER}: the chair sales demo", body, f"{MARKETPLACE} · Demo guide", wide=True)


app.mount("/guide", guide_app)
