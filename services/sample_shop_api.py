"""Sample online stores' back offices (sample_clients.py).

What a real store's order system offers a help bot: find a customer, their
orders, one order; and three changes — cancel, return, change the delivery
address — each allowed only in the right state, as a real system would refuse.

Two stores share the code, each its own app with its own orders:

    /shop   Kettle & Co — eight orders for the four shared test people.
    /miso   Miso — the 300 orders the Customer Help Line demo used to upload
            (IDS-240001 … IDS-240300, all on +919000… test numbers), kept in
            sample_miso_orders.json with dates as days from today.

For testing, each store's data can be changed through its own API (and so
from its Swagger page, /shop/docs or /miso/docs): PATCH an order (any field,
including the phone and name, which moves it to that customer), POST a new
one, POST /reset to go back to the original. Changes — and the cancels,
returns and address changes the bot makes — are saved under SAMPLE_STATE_DIR
(state/<store>.json) so a restart keeps them until a reset.

Cash on delivery and delivery problems, for confirmation and NDR agents:
orders carry payment_mode (COD or Prepaid); COD orders wait in "Pending
confirmation" (GET /orders/cod-pending, POST /orders/{id}/confirm); a failed
delivery is "Delivery failed" with ndr_reason and attempt_count (GET
/orders/ndr, POST /orders/{id}/delivery to reattempt); GET
/orders/{id}/tracking and /orders/{id}/refund.

Delivery partners (riders), for the help line's "customer is not answering"
flow: a store's out-for-delivery orders are assigned to a partner; the partner
is found by the mobile they ring from (GET /delivery-partners?phone=), their
deliveries listed (GET /delivery-partners/{id}/deliveries), a failed attempt
recorded (POST /orders/{id}/attempt), and an order out for delivery may be
cancelled (returned to the seller) when the customer cannot be reached. The
demo partner's mobile is DEMO_PARTNER_PHONE; the customer on their first
delivery is DEMO_CUSTOMER_PHONE, so real phones can play both parts.
"""

from __future__ import annotations

import copy
import html
import json
import logging
import os
from collections.abc import Callable
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from sample_clients import ALL_PEOPLE, clean_phone, day, now_iso, require_key, valid_mobile
from sample_shop_carts import attach as attach_carts

logger = logging.getLogger(__name__)
STATE_DIR = Path(os.environ.get("SAMPLE_STATE_DIR", Path(__file__).resolve().parent.parent / "state"))

CANCELLABLE = {"Pending confirmation", "Order placed", "Packed"}
ADDRESS_CHANGEABLE = {"Pending confirmation", "Order placed", "Packed"}
NOT_SHIPPED = {"Pending confirmation", "Order placed", "Packed", "Cancelled"}


class Reattempt(BaseModel):
    address: str | None = Field(default=None, min_length=10, max_length=500, description="A corrected address, if that was the problem")
    reattempt_date: str | None = Field(default=None, description="YYYY-MM-DD, today or later; blank: tomorrow")
    landmark: str | None = Field(default=None, max_length=200)
RETURNABLE = {"Delivered"}
#: An order already with the courier can still be cancelled: it returns to the
#: seller instead of being delivered (the customer unreachable, refused it…).
COURIER_CANCELLABLE = {"Out for delivery", "Delivery failed", "Reattempt scheduled"}
#: The delivery partner who rings the help line in the demo, and the customer
#: on the first of their deliveries. Real mobiles go in .env (docker-compose
#: passes them); the placeholders are in the platform's test range.
DEMO_PARTNER_PHONE = clean_phone(os.environ.get("DEMO_PARTNER_PHONE") or "") or "+919000000777"
DEMO_CUSTOMER_PHONE = clean_phone(os.environ.get("DEMO_CUSTOMER_PHONE") or "")
ATTEMPT_OUTCOMES = ("customer_unreachable", "address_not_found", "refused", "delivered")


#: Values an API page fills in for a field nobody typed. Never saved as data.
PLACEHOLDERS = {"string", "null", "none", "undefined"}


class PartnerEdit(BaseModel):
    """Test data: the partner's own mobile, and the customer mobile their first
    delivery goes to — so two real phones can play the demo."""
    phone: str | None = Field(default=None, examples=["+919876543210"], description="The partner's mobile (rings the help line)")
    name: str | None = Field(default=None, max_length=80, examples=["Ravi Kumar"],
                             description="The partner's name, as the help line greets them; blank keeps it")
    customer_phone: str | None = Field(default=None, examples=["+919123456789"],
                                       description="The customer mobile the partner's first delivery is moved to; blank keeps it")
    status: str | None = Field(default=None, examples=["Active"],
                               description="Active, Inactive or Suspended: whether the help line may help them; blank keeps it")


PARTNER_STATUSES = ("Active", "Inactive", "Suspended")


class Attempt(BaseModel):
    outcome: str = Field(description="customer_unreachable, address_not_found, refused or delivered",
                         examples=["customer_unreachable"])
    note: str = Field(default="", max_length=500, description="What happened, in the partner's words")


class Reason(BaseModel):
    reason: str = Field(default="", max_length=500)


class Address(BaseModel):
    address: str = Field(min_length=10, max_length=500)


class OrderEdit(BaseModel):
    """Only the fields given are changed. A new phone (and name) moves the
    order to that customer, made if they are new."""

    phone: str | None = Field(default=None, examples=["+918826889512"])
    customer_name: str | None = Field(default=None, examples=["Shiwesh Shiwam"])
    pincode: str | None = Field(default=None, examples=["110001"])
    items: str | None = None
    status: str | None = Field(
        default=None,
        examples=["Delayed"],
        description="Order placed, Packed, Shipped, Out for delivery, Delayed, Delivered, Cancelled, …",
    )
    status_detail: str | None = Field(default=None, examples=["Held at the hub due to heavy rain"])
    ordered_on: str | None = Field(default=None, examples=["2026-10-30"])
    expected_on: str | None = Field(default=None, examples=["2026-11-04"])
    delivered_on: str | None = None
    courier: str | None = None
    awb: str | None = None
    tracking_url: str | None = None
    delivery_address: str | None = None
    payment_mode: str | None = Field(default=None, examples=["COD"], description="COD or Prepaid")
    amount: float | None = Field(default=None, examples=[1299])
    language: str | None = Field(default=None, examples=["hi-IN"], description="The customer's language")
    ndr_reason: str | None = Field(default=None, examples=["Customer not reachable"])
    attempt_count: int | None = Field(default=None, ge=0)


class NewOrder(OrderEdit):
    order_id: str = Field(min_length=3, max_length=40, examples=["IDS-249001"])
    phone: str = Field(examples=["+918826889512"])
    items: str = Field(examples=["Steel water bottle"])
    status: str = Field(examples=["Packed"])


def _mask(phone: str) -> str:
    """A mobile with its last four digits only, for a page anyone may read."""
    digits = "".join(c for c in (phone or "") if c.isdigit())
    return f"••••••{digits[-4:]}" if digits else ""


def store_app(
    title: str,
    customers: dict[str, dict],
    orders: dict[str, dict],
    *,
    slug: str = "",
    id_prefix: str = "C",
    original: Callable[[], tuple[dict[str, dict], dict[str, dict]]] | None = None,
    partners: dict[str, dict] | None = None,
) -> FastAPI:
    """One store's order API over its own customers and orders (changed in
    place, and saved when the store has a slug). `partners` are its delivery
    partners; each is kept assigned to three of the store's deliveries."""
    app = FastAPI(title=title, description=__doc__, version="1.0.0", dependencies=[Depends(require_key)])
    state = STATE_DIR / f"{slug}.json" if slug else None
    partners = partners or {}
    if state is not None and state.exists():
        try:
            saved = json.loads(state.read_text())
            customers.clear(), customers.update(saved["customers"])
            orders.clear(), orders.update(saved["orders"])
            # A partner's phones set through the API outlive a restart.
            for pid, kept in (saved.get("partners") or {}).items():
                if pid in partners:
                    partners[pid].update({k: v for k, v in kept.items() if k in ("phone", "name", "demo_customer", "status")
                                          and not (k == "name" and str(v).strip().lower() in PLACEHOLDERS)})
        except (ValueError, KeyError) as exc:
            logger.warning("%s: saved test data unreadable, using the original: %s", slug, exc)
    by_phone = {c["phone"]: cid for cid, c in customers.items()}
    for p in partners.values():
        p.setdefault("status", "Active")
    partner_by_phone = {p["phone"]: pid for pid, p in partners.items()}

    def _save() -> None:
        if state is None:
            return
        try:
            state.parent.mkdir(parents=True, exist_ok=True)
            tmp = state.with_suffix(".tmp")
            tmp.write_text(json.dumps({"customers": customers, "orders": orders, "partners": partners}, ensure_ascii=False))
            tmp.replace(state)
        except OSError as exc:  # read-only disk: the change still holds until a restart
            logger.warning("%s: could not save test data: %s", slug, exc)

    def _customer(phone: str, name: str | None, pincode: str | None, language: str | None = None) -> str:
        """The customer with this mobile, made if new; their name updated if given."""
        phone = valid_mobile(phone)
        cid = by_phone.get(phone)
        if cid is None:
            cid = f"{id_prefix}{phone[-6:]}"
            while cid in customers and customers[cid]["phone"] != phone:
                cid += "X"
            customers[cid] = {"customer_id": cid, "name": name or "Test customer", "phone": phone,
                              "pincode": pincode or "", "language": language or "en-IN"}
            by_phone[phone] = cid
        elif name:
            customers[cid]["name"] = name
        if language:
            customers[cid]["language"] = language
        return cid

    def _get(order_id: str) -> dict:
        o = orders.get(order_id.strip().upper())
        if o is None:
            raise HTTPException(404, f"No order {order_id}.")
        return o

    def _deliveries(pid: str) -> list[dict]:
        """The partner's deliveries still in hand, nearest expected date first."""
        mine = [o for o in orders.values()
                if o.get("delivery_partner") == pid and o["status"] not in ("Delivered", "Cancelled", "Return requested")]
        return sorted(mine, key=lambda o: (o.get("expected_on") or "", o["order_id"]))

    def _ensure_deliveries() -> None:
        """Every partner holds three deliveries: orders already out for delivery
        first, then shipped ones brought forward. The first delivery's customer
        is the demo customer when DEMO_CUSTOMER_PHONE is set. Runs on start, on
        saved state from before partners existed, and after a reset."""
        changed = False
        for pid, p in partners.items():
            have = _deliveries(pid)
            if len(have) >= 3:
                changed = _place_demo_customer(p, have) or changed
                continue
            taken = {o["order_id"] for o in have}
            pool = [o for o in sorted(orders.values(), key=lambda o: o["order_id"])
                    if o["order_id"] not in taken and not o.get("delivery_partner")
                    and o["status"] in ("Out for delivery", "Shipped")]
            pool.sort(key=lambda o: o["status"] != "Out for delivery")
            for o in pool[: 3 - len(have)]:
                o.update(delivery_partner=pid, status="Out for delivery", expected_on=day(0),
                         status_detail=f"With {p['name']}, out for delivery today")
                if not str(o.get("delivery_address") or "").strip() or o["delivery_address"].startswith("Pincode"):
                    o["delivery_address"] = f"House 12, Main Road, pincode {o['pincode']}"
                have.append(o)
                changed = True
            changed = _place_demo_customer(p, have) or changed
        if changed:
            _save()

    def _place_demo_customer(p: dict, have: list[dict]) -> bool:
        """The partner's first delivery goes to the demo customer's mobile."""
        if not p.get("demo_customer") or not have:
            return False
        first = have[0]
        if first["phone"] == p["demo_customer"]:
            return False
        cid = _customer(p["demo_customer"], None, first.get("pincode"))
        first.update(customer_id=cid, phone=customers[cid]["phone"])
        customers[cid]["name"] = first.get("customer_name") or customers[cid]["name"]
        return True

    _ensure_deliveries()

    @app.get("/customers", operation_id="findCustomer", summary="Find a customer by mobile number")
    def find_customer(phone: str = Query(description="The customer's mobile, any format")) -> dict:
        cid = by_phone.get(clean_phone(phone))
        if cid is None:
            raise HTTPException(404, "No customer with that mobile.")
        return customers[cid]

    @app.get("/orders", operation_id="listOrders", summary="A customer's orders, newest first")
    def list_orders(
        phone: str | None = Query(default=None, description="The customer's mobile"),
        customer_id: str | None = Query(default=None),
    ) -> dict:
        if not phone and not customer_id:
            raise HTTPException(422, "Give phone or customer_id.")
        cid = customer_id or by_phone.get(clean_phone(phone))
        mine = [o for o in orders.values() if o["customer_id"] == cid]
        return {"orders": sorted(mine, key=lambda o: o["ordered_on"] or "", reverse=True)}

    # --- cash on delivery and delivery problems (before /orders/{order_id}) -------

    def _who(o: dict) -> dict:
        c = customers.get(o["customer_id"], {})
        return {"mobile": o["phone"], "customer_name": o.get("customer_name") or c.get("name"),
                "language": c.get("language", "en-IN")}

    @app.get(
        "/orders/cod-pending", operation_id="listCodPendingOrders", tags=["Cash on delivery"],
        summary="Cash-on-delivery orders waiting for the customer to confirm, for a COD confirmation campaign",
    )
    def cod_pending() -> dict:
        rows = [{**_who(o), "order_id": o["order_id"], "total": o.get("amount"), "items": o["items"],
                 "payment_mode": o.get("payment_mode", "Prepaid"), "created_at": o["ordered_on"],
                 "delivery_address": o.get("delivery_address")}
                for o in orders.values() if o["status"] == "Pending confirmation"]
        return {"count": len(rows), "orders": sorted(rows, key=lambda r: r["created_at"] or "")}

    @app.get(
        "/orders/ndr", operation_id="listFailedDeliveries", tags=["Delivery problems"],
        summary="Failed deliveries (NDR) with the courier's reason and attempts, for a reattempt campaign",
    )
    def ndr() -> dict:
        rows = [{**_who(o), "order_id": o["order_id"], "items": o["items"], "total": o.get("amount"),
                 "payment_mode": o.get("payment_mode", "Prepaid"), "courier_name": o.get("courier"),
                 "awb_code": o.get("awb"), "ndr_reason": o.get("ndr_reason") or "Delivery attempt failed",
                 "attempt_count": o.get("attempt_count", 1), "last_attempt_on": o.get("last_attempt_on"),
                 "delivery_address": o.get("delivery_address")}
                for o in orders.values() if o["status"] == "Delivery failed"]
        return {"count": len(rows), "shipments": rows}

    # --- delivery partners (riders) --------------------------------------------------

    @app.get(
        "/delivery-partners", operation_id="findDeliveryPartner", tags=["Deliveries"],
        summary="The delivery partner (rider) with this mobile, and how many deliveries they hold today",
    )
    def find_partner(phone: str = Query(description="The partner's mobile, any format")) -> dict:
        pid = partner_by_phone.get(clean_phone(phone))
        if pid is None:
            raise HTTPException(404, "No delivery partner with that mobile.")
        return {**partners[pid], "deliveries_in_hand": len(_deliveries(pid))}

    @app.get(
        "/delivery-partners/verify", operation_id="verifyDeliveryPartner", tags=["Deliveries"],
        summary="Check a delivery partner: the ID they give matches the partner on this mobile, they are active, "
        "and what they are delivering now",
    )
    def verify_partner(
        phone: str = Query(description="The mobile the partner is calling from"),
        partner_id: str = Query(description="The partner ID they say, e.g. MS-P001"),
    ) -> dict:
        pid = partner_by_phone.get(clean_phone(phone))
        if pid is None:
            return {"verified": False, "reason": "No delivery partner is registered on this mobile."}
        given = "".join(ch for ch in partner_id.upper() if ch.isalnum())
        want = "".join(ch for ch in pid if ch.isalnum())
        if not given or not (given == want or (len(given) >= 3 and want.endswith(given))):
            # The right ID is never told: the caller has to know it.
            return {"verified": False, "reason": "The ID does not match the partner registered on this mobile."}
        p = partners[pid]
        status = p.get("status") or "Active"
        in_hand = _deliveries(pid)
        return {
            "verified": status == "Active",
            "reason": "" if status == "Active" else f"The partner is {status.lower()}: they may not be helped.",
            "partner_id": pid,
            "name": p.get("name"),
            "status": status,
            "active": status == "Active",
            "hub": p.get("hub"),
            "current_trip": ", ".join(o["order_id"] for o in in_hand) or "none",
            "deliveries_in_hand": len(in_hand),
        }

    @app.get(
        "/delivery-partners/{partner_id}/deliveries", operation_id="listPartnerDeliveries", tags=["Deliveries"],
        summary="A delivery partner's deliveries still in hand: order, customer, mobile, address, amount to collect",
    )
    def partner_deliveries(partner_id: str) -> dict:
        pid = partner_id.strip().upper()
        if pid not in partners:
            raise HTTPException(404, f"No delivery partner {partner_id}.")
        rows = [{"order_id": o["order_id"], "customer_name": o.get("customer_name"), "mobile": o["phone"],
                 "delivery_address": o.get("delivery_address"), "items": o["items"],
                 "payment_mode": o.get("payment_mode", "Prepaid"),
                 "to_collect": o.get("amount") if o.get("payment_mode") == "COD" else 0,
                 "status": o["status"], "expected_on": o.get("expected_on"),
                 "attempt_count": o.get("attempt_count", 0)}
                for o in _deliveries(pid)]
        return {"partner": partners[pid], "count": len(rows), "deliveries": rows}

    @app.patch(
        "/delivery-partners/{partner_id}", operation_id="testEditDeliveryPartner", tags=["Test data"],
        summary="Test data: the partner's mobile, and the customer mobile their first delivery goes to",
    )
    def edit_partner(partner_id: str, body: PartnerEdit) -> dict:
        pid = partner_id.strip().upper()
        if pid not in partners:
            raise HTTPException(404, f"No delivery partner {partner_id}.")
        p = partners[pid]
        given = body.model_dump(exclude_unset=True)
        if "phone" in given and given["phone"]:
            new_phone = valid_mobile(given["phone"])  # refused before anything changes
            partner_by_phone.pop(p["phone"], None)
            p["phone"] = new_phone
            partner_by_phone[p["phone"]] = pid
        # "string" is what the API page's Try it out fills in for a field left
        # alone; saved, the help line greeted the rider as "नमस्ते string".
        if given.get("name") and given["name"].strip().lower() not in PLACEHOLDERS:
            p["name"] = given["name"].strip()
        if "customer_phone" in given:
            p["demo_customer"] = valid_mobile(given["customer_phone"]) if given["customer_phone"] else ""
        if given.get("status"):
            picked = next((x for x in PARTNER_STATUSES if x.lower() == given["status"].strip().lower()), None)
            if picked is None:
                raise HTTPException(422, f"Status is one of {', '.join(PARTNER_STATUSES)}.")
            p["status"] = picked
        _ensure_deliveries()
        _save()
        first = next(iter(_deliveries(pid)), None)
        return {"message": f"{p['name']} rings from {p['phone']}"
                + (f"; delivery {first['order_id']} is on {first['phone']}" if first else ""),
                "partner": p, "deliveries": _deliveries(pid)}

    @app.post(
        "/orders/{order_id}/attempt", operation_id="recordDeliveryAttempt", tags=["Deliveries"],
        summary="Record a delivery attempt: the customer unreachable, address not found, refused, or delivered",
    )
    def record_attempt(order_id: str, body: Attempt) -> dict:
        o = _get(order_id)
        if o["status"] not in ("Out for delivery", "Reattempt scheduled", "Delivery failed"):
            raise HTTPException(409, f"Order {o['order_id']} is {o['status']}; it is not out for delivery.")
        outcome = body.outcome.strip().lower()
        if outcome not in ATTEMPT_OUTCOMES:
            raise HTTPException(422, f"outcome must be one of {', '.join(ATTEMPT_OUTCOMES)}.")
        o["attempt_count"] = int(o.get("attempt_count") or 0) + 1
        o["last_attempt_on"] = day(0)
        if outcome == "delivered":
            o.update(status="Delivered", delivered_on=day(0), status_detail="Delivered by the partner")
            message = f"Order {o['order_id']} is delivered."
        else:
            reason = {"customer_unreachable": "Customer not reachable", "address_not_found": "Address not found",
                      "refused": "Refused by the customer"}[outcome]
            o.update(status="Delivery failed", ndr_reason=reason,
                     status_detail=f"{reason}" + (f": {body.note.strip()}" if body.note.strip() else ""))
            message = (f"Attempt {o['attempt_count']} on {o['order_id']} recorded: {reason.lower()}. "
                       "The order can be reattempted or cancelled.")
        _save()
        return {"message": message, "order": o}

    @app.get("/orders/{order_id}", operation_id="getOrder", summary="One order")
    def get_order(order_id: str) -> dict:
        return _get(order_id)

    @app.post(
        "/orders/{order_id}/cancel", operation_id="cancelOrder",
        summary="Cancel an order: before it ships, or while out for delivery (it then returns to the seller)",
    )
    def cancel_order(order_id: str, body: Reason) -> dict:
        o = _get(order_id)
        if o["status"] in COURIER_CANCELLABLE:
            o.update(status="Cancelled", cancelled_at=now_iso(), cancel_reason=body.reason,
                     status_detail="Cancelled on the way; returning to the seller")
            _save()
            refund = " The refund reaches the customer in 5 to 7 working days." if o.get("payment_mode") != "COD" else ""
            return {"message": f"Order {o['order_id']} is cancelled and returns to the seller.{refund}", "order": o}
        if o["status"] not in CANCELLABLE:
            raise HTTPException(409, f"Order {o['order_id']} is {o['status']} and can no longer be cancelled.")
        o.update(status="Cancelled", cancelled_at=now_iso(), cancel_reason=body.reason)
        _save()
        return {"message": f"Order {o['order_id']} is cancelled. The refund reaches you in 5 to 7 working days.", "order": o}

    @app.post("/orders/{order_id}/return", operation_id="startReturn", summary="Start a return for a delivered order")
    def start_return(order_id: str, body: Reason) -> dict:
        o = _get(order_id)
        if o["status"] not in RETURNABLE:
            raise HTTPException(409, f"Order {o['order_id']} is {o['status']}; only delivered orders can be returned.")
        o.update(status="Return requested", return_pickup_on=day(2), return_reason=body.reason)
        _save()
        return {"message": f"Return started for {o['order_id']}. Pickup on {o['return_pickup_on']}.", "order": o}

    @app.post("/orders/{order_id}/address", operation_id="changeAddress", summary="Change the delivery address before it ships")
    def change_address(order_id: str, body: Address) -> dict:
        o = _get(order_id)
        if o["status"] not in ADDRESS_CHANGEABLE:
            raise HTTPException(409, f"Order {o['order_id']} is {o['status']}; the address can no longer change.")
        o["delivery_address"] = body.address.strip()
        _save()
        return {"message": f"The delivery address for {o['order_id']} is changed.", "order": o}

    @app.post(
        "/orders/{order_id}/confirm", operation_id="confirmCodOrder", tags=["Cash on delivery"],
        summary="Confirm a cash-on-delivery order so it is packed and shipped",
    )
    def confirm_order(order_id: str) -> dict:
        o = _get(order_id)
        if o["status"] != "Pending confirmation":
            raise HTTPException(409, f"Order {o['order_id']} is {o['status']}; only orders pending confirmation can be confirmed.")
        o.update(status="Order placed", confirmed_at=now_iso())
        _save()
        return {"message": f"Order {o['order_id']} is confirmed. Keep ₹{o.get('amount') or 0:,.0f} ready at delivery.",
                "order": o}

    @app.get(
        "/orders/{order_id}/tracking", operation_id="getShipmentTracking", tags=["Delivery problems"],
        summary="Where a shipment is: status, courier, AWB, last scan, expected delivery date, tracking link",
    )
    def tracking(order_id: str) -> dict:
        o = _get(order_id)
        st = o["status"]
        shipment_status = {
            "Pending confirmation": "Awaiting confirmation", "Order placed": "Not yet shipped", "Packed": "Ready to ship",
            "Shipped": "In transit", "Delayed": "Delayed in transit", "Out for delivery": "Out for delivery",
            "Delivered": "Delivered", "Delivery failed": "Undelivered", "Reattempt scheduled": "Reattempt scheduled",
            "Cancelled": "Cancelled", "Return requested": "Return pickup scheduled",
        }.get(st, st)
        shipped = st not in NOT_SHIPPED
        hub = f"{o.get('courier') or 'Courier'} hub, pincode {o.get('pincode') or ''}".strip()
        last_scan = None
        if shipped:
            when = o.get("delivered_on") or o.get("last_attempt_on") or o.get("expected_on") or o["ordered_on"]
            activity = {"Delivered": "Delivered", "Out for delivery": "Out for delivery",
                        "Delivery failed": o.get("ndr_reason") or "Delivery attempt failed",
                        "Delayed": o.get("status_detail") or "Held at hub"}.get(st, "Arrived at hub")
            last_scan = {"location": hub, "activity": activity, "scanned_at": f"{when}T09:30:00+05:30" if when else None}
        return {
            "order_id": o["order_id"],
            "shipment_status": shipment_status,
            "courier_name": o.get("courier") if shipped else None,
            "awb_code": o.get("awb") if shipped else None,
            "current_location": last_scan["location"] if last_scan else None,
            "last_scan": last_scan,
            "edd": o.get("reattempt_on") or o.get("expected_on"),
            "delivered_on": o.get("delivered_on"),
            "tracking_url": o.get("tracking_url") if shipped else None,
        }

    @app.post(
        "/orders/{order_id}/delivery", operation_id="rescheduleDelivery", tags=["Delivery problems"],
        summary="After a failed delivery: book a reattempt, with a corrected address or date if given",
    )
    def reattempt(order_id: str, body: Reattempt) -> dict:
        o = _get(order_id)
        if o["status"] not in ("Delivery failed", "Reattempt scheduled"):
            raise HTTPException(409, f"Order {o['order_id']} is {o['status']}; a reattempt is only for a failed delivery.")
        when = body.reattempt_date or day(1)
        if when < day(0):
            raise HTTPException(422, "reattempt_date must be today or later, as YYYY-MM-DD.")
        if body.address:
            o["delivery_address"] = body.address.strip()
        if body.landmark:
            o["delivery_address"] = f"{o['delivery_address']} (near {body.landmark.strip()})"
        o.update(status="Reattempt scheduled", reattempt_on=when, expected_on=when)
        _save()
        return {"message": f"Delivery of {o['order_id']} will be tried again on {when}.", "order": o}

    @app.get(
        "/orders/{order_id}/refund", operation_id="getRefundStatus", tags=["Refunds"],
        summary="Refund status for a cancelled or returned order: amount, status, reference and expected date",
    )
    def refund(order_id: str) -> dict:
        o = _get(order_id)
        base = {"order_id": o["order_id"], "payment_mode": o.get("payment_mode", "Prepaid"), "refund_amount": 0,
                "refund_status": "Not applicable", "refund_ref": None, "initiated_on": None, "expected_by": None}
        if o.get("refund"):
            return {**base, **o["refund"]}
        if o["status"] not in ("Cancelled", "Return requested", "Returned"):
            return {**base, "message": f"Order {o['order_id']} is {o['status']}; there is no refund."}
        if o.get("payment_mode") == "COD" and not o.get("delivered_on"):
            return {**base, "message": "Cash on delivery, not delivered: nothing was paid, so nothing is refunded."}
        started = (o.get("cancelled_at") or "")[:10] or o.get("return_pickup_on") or day(0)
        status = "Initiated" if o["status"] == "Cancelled" else "Awaiting pickup"
        return {**base, "refund_amount": o.get("amount") or 0, "refund_status": status,
                "refund_ref": f"RF{o['order_id'].replace('-', '')}", "initiated_on": started,
                "expected_by": started if status != "Initiated" else day(5), "refund_mode": "Original payment method"}

    # --- test data: change the store's orders from Swagger ------------------------

    def _apply(o: dict, edit: OrderEdit) -> None:
        given = edit.model_dump(exclude_unset=True)
        if "phone" in given or "customer_name" in given or "language" in given:
            cid = _customer(given.get("phone") or o["phone"], given.get("customer_name"), given.get("pincode"),
                            given.get("language"))
            c = customers[cid]
            o.update(customer_id=cid, phone=c["phone"])
            if "customer_name" in o or "customer_name" in given:
                o["customer_name"] = c["name"]
        for key in ("pincode", "items", "status", "status_detail", "ordered_on", "expected_on",
                    "delivered_on", "courier", "awb", "tracking_url", "delivery_address",
                    "payment_mode", "amount", "ndr_reason", "attempt_count"):
            if key in given:
                o[key] = given[key]

    @app.patch(
        "/orders/{order_id}", operation_id="testEditOrder", tags=["Test data"],
        summary="Test data: change an order (only the fields you give)",
    )
    def edit_order(order_id: str, body: OrderEdit) -> dict:
        o = _get(order_id)
        _apply(o, body)
        _save()
        return o

    @app.post(
        "/orders", operation_id="testAddOrder", tags=["Test data"], status_code=201,
        summary="Test data: add an order",
    )
    def add_order(body: NewOrder) -> dict:
        oid = body.order_id.strip().upper()
        if oid in orders:
            raise HTTPException(409, f"Order {oid} exists; change it with PATCH instead.")
        cid = _customer(body.phone, body.customer_name, body.pincode, body.language)
        c = customers[cid]
        o = {"payment_mode": "Prepaid", "order_id": oid, "customer_id": cid, "customer_name": c["name"], "phone": c["phone"],
             "pincode": body.pincode or c["pincode"], "items": body.items, "status": body.status,
             "status_detail": "", "ordered_on": day(0), "expected_on": None, "delivered_on": None,
             "courier": "", "awb": "", "tracking_url": "", "delivery_address": f"Pincode {body.pincode or c['pincode']}"}
        _apply(o, body)
        orders[oid] = o
        _save()
        return o

    if partners:
        # Mounted, not a route: the store's own routes all need the API key, and
        # a mounted app is outside them, so the guide is readable by anyone the
        # docs site lets in.
        guide_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

        @guide_app.get("/", include_in_schema=False)
        def guide() -> HTMLResponse:
            """The delivery demo for people: the partner, their deliveries today, and how the
            help line's call-back runs on it (docs.indicus-ai.com)."""
            e = html.escape
            rows = ""
            for pid, p in partners.items():
                for o in _deliveries(pid):
                    rows += (
                        f"<tr><td>{e(p['name'])}</td><td><b>{e(o['order_id'])}</b></td><td>{e(str(o.get('customer_name') or ''))}"
                        f"<br><span class=m>{e(_mask(o['phone']))}</span></td><td>{e(str(o.get('delivery_address') or ''))}</td>"
                        f"<td>{e(o['items'])}</td><td>{e(o['status'])}</td></tr>"
                    )
            who = "".join(
                f"<li><b>{e(p['name'])}</b> ({e(pid)}), {e(p.get('hub', ''))}, mobile {e(_mask(p['phone']))}"
                + (" — a real phone" if p["phone"] not in ("+919000000777",) else " — a placeholder; set DEMO_PARTNER_PHONE")
                + "</li>"
                for pid, p in partners.items()
            )
            demo_customer = next((p.get("demo_customer") for p in partners.values() if p.get("demo_customer")), "")
            cust = (f"The customer on the first delivery is a real phone ({e(_mask(demo_customer))})." if demo_customer
                    else "DEMO_CUSTOMER_PHONE is not set, so the customers are placeholder numbers no phone answers.")
            return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}: the delivery demo</title><style>body{{font:15px/1.55 system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#1d2433}}
h1{{font-size:24px;color:#16325c}}h2{{font-size:18px;color:#16325c;border-bottom:1px solid #d9dee7;padding-bottom:4px;margin-top:28px}}
table{{border-collapse:collapse;width:100%;font-size:14px}}th{{text-align:left;background:#16325c;color:#fff;padding:6px 8px}}td{{padding:6px 8px;border-bottom:1px solid #d9dee7;vertical-align:top}}
.m{{color:#5b6475;font-size:13px}}code{{background:#f4f6fa;padding:1px 5px;border-radius:4px;font-size:13px}}pre{{background:#f4f6fa;border:1px solid #d9dee7;border-radius:6px;padding:10px 12px;overflow-x:auto}}
.say{{border-left:3px solid #16325c;background:#f4f6fa;padding:8px 12px;margin:8px 0}}a{{color:#2856c6}}</style></head><body>
<p><a href="../datasets">← All demo data</a></p>
<h1>{e(title)}: the delivery call-back demo</h1>
<p>A delivery partner is at the customer's door and the customer is not picking up. The partner rings the store's help line.
The bot recognises them by the number they ring from, confirms which delivery, rings the customer from the store's own number and,
when the customer answers, joins the two on one call. If nobody answers, the bot follows the store's rule: cancel the order
(the parcel returns to the seller), record a failed attempt, or just tell the partner.</p>
<h2>Who is in it today</h2>
<ul>{who}</ul><p>{cust}</p>
<table><tr><th>Partner</th><th>Order</th><th>Customer</th><th>Address</th><th>Items</th><th>Status</th></tr>{rows or '<tr><td colspan=6>No deliveries in hand (every one was cancelled or delivered). POST /reset puts three back.</td></tr>'}</table>
<h2>The script</h2>
<div class=say><b>Partner</b> rings the help line: “I am the delivery partner. I am at the customer's address and they are not picking up.”</div>
<div class=say><b>Bot</b> names the partner and the delivery, asks which one, then: “I am ringing the customer now. Please stay on the line.”</div>
<div class=say><b>Customer does not answer</b> (about 30 seconds): “The customer did not answer. I have cancelled the order; please bring the parcel back.” The order below turns Cancelled.</div>
<div class=say><b>Customer answers</b>: hears “Hello, this is {e(title.split(' ')[0])}. Your delivery partner is at your address and could not reach you. I am connecting you now.” and is joined to the partner.</div>
<h2>Putting real phones in</h2>
<p>Through the API, any time (the <a href="docs#/Test%20data">API reference</a> has <i>Try it out</i>; authorise with the sample key first):</p>
<pre>PATCH /miso/delivery-partners/MS-P001
{{"phone": "9876543210", "customer_phone": "9123456789"}}</pre>
<p>The partner is then found by that mobile, and their first delivery is moved to the customer's. Both survive a restart. The same two can be set once in
<code>indicus-ai-mcp-tools/.env</code> (<code>DEMO_PARTNER_PHONE</code>, <code>DEMO_CUSTOMER_PHONE</code>) for a fresh install. Numbers are shown here with their last four digits only.</p>
<h2>Between demos</h2>
<p><code>POST /reset</code> on this store (with the API key) puts the original orders back and re-assigns three deliveries to the partner; so does a restart when fewer than three are in hand.</p>
<h2>What the help bot calls</h2>
<table><tr><th>Call</th><th>What for</th></tr>
<tr><td><code>GET /delivery-partners?phone=</code></td><td>the partner by the mobile they rang from</td></tr>
<tr><td><code>GET /delivery-partners/{{id}}/deliveries</code></td><td>their deliveries in hand: order, customer, mobile, address, amount to collect</td></tr>
<tr><td><code>POST /orders/{{id}}/attempt</code></td><td>a delivery attempt: customer_unreachable, address_not_found, refused, delivered</td></tr>
<tr><td><code>POST /orders/{{id}}/cancel</code></td><td>cancel, also while out for delivery: the parcel returns to the seller</td></tr></table>
<p>The full API is at <a href="docs">docs</a> (read-only from here). On the platform the flow is <code>docs/CUSTOMER-HELP-CALLBACK.md</code>; the step-by-step test is <code>docs/testing/HELP-DELIVERY-CALLBACK.html</code>.</p>
</body></html>""")

        app.mount("/guide", guide_app)

    @app.post(
        "/reset", operation_id="testReset", tags=["Test data"],
        summary="Test data: back to the original orders (every change is undone)",
    )
    def reset() -> dict:
        if original is None:
            raise HTTPException(409, "This store has no original to go back to.")
        base_customers, base_orders = original()
        customers.clear(), customers.update(base_customers)
        orders.clear(), orders.update(base_orders)
        by_phone.clear(), by_phone.update({c["phone"]: cid for cid, c in customers.items()})
        if state is not None and state.exists():
            state.unlink()
        _ensure_deliveries()
        _save()  # the partners' phones are settings, not test data: kept
        return {"message": "Back to the original data.", "orders": len(orders)}

    return app


# ---- Kettle & Co ---------------------------------------------------------------

KETTLE_CUSTOMERS = {f"KC-C{100 + i}": {**p, "customer_id": f"KC-C{100 + i}"} for i, p in enumerate(ALL_PEOPLE)}

#: (customer, item, status, ordered days ago, expected in days or None, delivered days ago or None)
#: The first eight are prepaid; the rest are in _COD_AND_NDR below.
_ORDERS = [
    ("KC-C100", "Blue electric kettle", "Shipped", -3, 1, None),
    ("KC-C100", "Steel water bottle (1 L)", "Delivered", -12, None, -6),
    ("KC-C100", "Mixer grinder 750 W", "Packed", 0, 4, None),
    ("KC-C101", "Pressure cooker 5 L", "Delayed", -9, -2, None),
    ("KC-C101", "Non-stick tawa", "Delivered", -20, None, -14),
    ("KC-C102", "LED desk lamp", "Order placed", 0, 6, None),
    ("KC-C102", "Cotton bedsheet set", "Out for delivery", -4, 0, None),
    ("KC-C103", "Air fryer 4 L", "Delivered", -8, None, -2),
    ("KC-C101", "Induction cooktop", "Pending confirmation", 0, 5, None),
    ("KC-C102", "Copper water jug", "Pending confirmation", -1, 4, None),
    ("KC-C104", "Steel lunch box set", "Pending confirmation", 0, 5, None),
    ("KC-C105", "Wet grinder 2 L", "Delivery failed", -6, -1, None),
    ("KC-C103", "Ceramic dinner set", "Delivery failed", -7, -2, None),
    ("KC-C106", "Bluetooth speaker", "Cancelled", -10, None, None),
]
#: order → (payment mode, amount, extra fields). Orders not listed are prepaid.
_COD_AND_NDR = {
    "KC-240109": ("COD", 2499, {}),
    "KC-240110": ("COD", 899, {}),
    "KC-240111": ("COD", 649, {}),
    "KC-240112": ("COD", 3299, {"ndr_reason": "Customer not reachable", "attempt_count": 1, "last_attempt_on": -1}),
    "KC-240113": ("Prepaid", 1899, {"ndr_reason": "Address incomplete", "attempt_count": 2, "last_attempt_on": -2}),
    "KC-240114": ("Prepaid", 1499, {"cancelled_at": -9, "refund": {
        "refund_amount": 1499, "refund_status": "Processed", "refund_ref": "RFKC240114", "initiated_on": -9,
        "expected_by": -4, "processed_on": -5, "refund_mode": "UPI"}}),
}


def _order(n: int, row) -> dict:
    cid, item, status, ordered, expected, delivered = row
    c = KETTLE_CUSTOMERS[cid]
    return {
        "order_id": f"KC-{240100 + n}",
        "customer_id": cid,
        "phone": c["phone"],
        "pincode": c["pincode"],
        "items": item,
        "status": status,
        "ordered_on": day(ordered),
        "expected_on": day(expected) if expected is not None else None,
        "delivered_on": day(delivered) if delivered is not None else None,
        "courier": "Delhivery" if n % 2 else "BlueDart",
        "awb": f"AWB{770100 + n}",
        "tracking_url": f"https://track.example.com/AWB{770100 + n}",
        "delivery_address": c["address"],
        "amount": [1299, 449, 3499, 2799, 899, 1599, 1999, 5499][n % 8],
        "payment_mode": "Prepaid",
    }


def _cod_and_ndr(o: dict) -> dict:
    mode, amount, extra = _COD_AND_NDR.get(o["order_id"], ("Prepaid", o["amount"], {}))
    o.update(payment_mode=mode, amount=amount)
    for key, value in extra.items():
        if key == "refund":
            value = {k: day(v) if k in ("initiated_on", "expected_by", "processed_on") else v for k, v in value.items()}
        elif key == "last_attempt_on":
            value = day(value)
        elif key == "cancelled_at":
            value = day(value) + "T10:00:00+05:30"
        o[key] = value
    if o["status"] == "Pending confirmation":
        o["courier"], o["awb"], o["tracking_url"] = "", "", ""
    return o


def _kettle() -> tuple[dict[str, dict], dict[str, dict]]:
    return (
        copy.deepcopy(KETTLE_CUSTOMERS),
        {o["order_id"]: o for o in (_cod_and_ndr(_order(n, r)) for n, r in enumerate(_ORDERS, start=1))},
    )


_KC, KETTLE_ORDERS = _kettle()
app = store_app(
    "Kettle & Co order system (sample client)", _KC, KETTLE_ORDERS, slug="shop", id_prefix="KC-C", original=_kettle
)
# Unfinished carts and pay-online links (the cart-recovery agent), Kettle only.
attach_carts(app, _KC, KETTLE_ORDERS)


# ---- Miso ----------------------------------------------------------------------


def _miso() -> tuple[dict[str, dict], dict[str, dict]]:
    rows = json.loads((Path(__file__).with_name("sample_miso_orders.json")).read_text())
    customers: dict[str, dict] = {}
    orders: dict[str, dict] = {}
    for r in rows:
        cid = "MS-C" + r["phone"][-6:]
        customers.setdefault(cid, {"customer_id": cid, "name": r["name"], "phone": r["phone"], "pincode": r["pincode"]})
        orders[r["ref"]] = {
            "order_id": r["ref"],
            "customer_id": cid,
            "customer_name": r["name"],
            "phone": r["phone"],
            "pincode": r["pincode"],
            "items": r["items"],
            "status": r["status"],
            "status_detail": r["detail"],
            "ordered_on": day(r["ordered"]) if r["ordered"] is not None else None,
            "expected_on": day(r["expected"]) if r["expected"] is not None else None,
            "delivered_on": day(r["delivered"]) if r["delivered"] is not None else None,
            "courier": r["courier"],
            "awb": r["awb"],
            "tracking_url": r["tracking"],
            "delivery_address": f"Pincode {r['pincode']}",
        }
    return customers, orders


MISO_CUSTOMERS, MISO_ORDERS = _miso()
#: Miso's delivery partner for the help-line demo (DEMO_PARTNER_PHONE rings the
#: line; DEMO_CUSTOMER_PHONE is the customer on their first delivery).
MISO_PARTNERS = {
    "MS-P001": {
        "partner_id": "MS-P001", "name": "Ravi Kumar", "phone": DEMO_PARTNER_PHONE, "hub": "Ranchi hub",
        "vehicle": "Two-wheeler JH01 AB 4321", "demo_customer": DEMO_CUSTOMER_PHONE,
    },
}
miso_app = store_app(
    "Miso order system (sample client)", MISO_CUSTOMERS, MISO_ORDERS, slug="miso", id_prefix="MS-C", original=_miso,
    partners=MISO_PARTNERS,
)
