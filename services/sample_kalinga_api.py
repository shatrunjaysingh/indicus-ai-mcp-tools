"""Kalinga Power — a sample electricity utility in Odisha (sample_clients.py).

The consumers are the consumer master's (discom_master.py): real localities,
feeders and transformers, made-up people. What a utility's billing and outage
systems offer IndicusAI's catalog agents (the "utility" standard actions):

    accounts    a consumer's account and latest bill, a link to pay it
    bills       every unpaid bill — due soon or overdue — for reminder and
                arrears calls, with the address and area for a field visit
    outages     faults and planned shutdowns by feeder, and the consumers on
                those feeders, for the help line and shutdown notices
    complaints  raise one, follow it up
    e-bill      switch a consumer to their bill on WhatsApp instead of paper
    promises    a promise to pay by a date

Nobody here has a phone number until a tester gives one (PUT /test-phones or
PATCH /accounts/{consumer_number}), and the lists a campaign calls from carry
only consumers with one — so a campaign can only ever ring the tester's own
phones. Changes are saved under SAMPLE_STATE_DIR until POST /reset.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from types import SimpleNamespace

import discom_master as master
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sample_clients import (
    IST,
    TestData,
    day,
    now_iso,
    page,
    public_url,
    remember_origin,
    require_key,
    today,
    valid_mobile,
)

SLUG = "kalinga"
BUSINESS = "Kalinga Power"
LANGUAGE = "or-IN"

app = FastAPI(title=f"{BUSINESS} billing & outage systems (sample client)", description=__doc__, version="1.0.0")
#: Every API route needs the API key; the payment page a consumer opens does not.
KEYED = [Depends(require_key), Depends(remember_origin)]

CONSUMERS = {c.consumer_no: c for c in master.CONSUMERS}
LOCALITY = {loc.name: loc for loc in master.LOCALITIES}


def _h(*parts: str) -> int:
    return int(hashlib.sha256("|".join(parts).encode()).hexdigest()[:8], 16)


def _bill(cn: str) -> dict:
    """The latest bill, the same every day relative to today: about a third
    overdue (with arrears of one to three months), a third due within two
    weeks, the rest paid. An adopted account's bill is the one its call file
    gave (adopt, below)."""
    if cn in DB["adopted"]:
        a = DB["adopted"][cn]
        return {"amount": float(a["amount"]), "months": 1, "due_date": a["due_date"], "status": "Unpaid"}
    c = CONSUMERS[cn]
    h = _h(cn, "bill")
    monthly = (450 + h % 2150) if c.category == "Domestic" else (2500 + h % 12500)
    band = h % 10
    if band <= 2:
        months = 1 + (h >> 4) % 3
        dpd = 8 + (h >> 8) % 68
        return {"amount": float(monthly * months), "months": months, "due_date": day(-dpd), "status": "Unpaid"}
    if band <= 6:
        return {"amount": float(monthly), "months": 1, "due_date": day(2 + (h >> 8) % 13), "status": "Unpaid"}
    return {"amount": float(monthly), "months": 1, "due_date": day(-(5 + (h >> 8) % 20)), "status": "Paid"}


def _seed() -> dict[str, dict]:
    return {"phones": {}, "payments": {}, "ebill": {}, "promises": {}, "complaints": {}, "outages": {}, "adopted": {}}


DB = TestData(SLUG, _seed)


def _consumer(cn: str):
    c = CONSUMERS.get(cn.strip().upper()) or CONSUMERS.get(cn.strip())
    if c is None:
        a = DB["adopted"].get(cn.strip().upper()) or DB["adopted"].get(cn.strip())
        if a is not None:
            return SimpleNamespace(consumer_no=a["consumer_no"], name=a["name"], address=a.get("address", ""),
                                   division=a.get("division", ""), feeder="", dt="", category=a.get("category", ""),
                                   subdivision="")
        raise HTTPException(404, f"No consumer {cn}.")
    return c


def adopt(rows: list[dict]) -> int:
    """Accounts from a call file another sample system wrote (the DISCOM
    arrears book's Call Dashboard file), so a call about one of them can look
    it up, take a promise or a complaint here: the same name, test phone,
    amount and due date the call speaks. Only test phones are ever given."""
    n = 0
    given: dict[str, str] = {}
    for r in rows:
        cn = str(r.get("consumer_no") or "").strip()
        try:
            mobile = valid_mobile(str(r.get("mobile") or ""))
        except HTTPException:
            continue
        if not cn or not mobile:
            continue
        DB["adopted"][cn] = {"consumer_no": cn, "name": r.get("name") or cn, "amount": float(r["amount"]),
                             "due_date": r["due_date"], "division": r.get("division", ""),
                             "category": r.get("category", "")}
        DB["phones"][cn] = {"mobile": mobile, "language": r.get("language") or LANGUAGE}
        given[mobile] = cn
        n += 1
    # A test phone answers for the account its newest call file gave it, and
    # only that one: a call about Dillip Reddy that looks the caller up by
    # number must find Dillip Reddy, not whoever the phone rang for last week,
    # and never ask a person on a reminder call which of their accounts it is.
    for cn, p in list(DB["phones"].items()):
        if p.get("mobile") in given and given[p["mobile"]] != cn:
            del DB["phones"][cn]
    DB.save()
    return n


def _area(c) -> str:
    loc = LOCALITY.get(c.subdivision)
    return f"{c.subdivision}, {loc.town}" if loc else c.subdivision


def _phone(cn: str) -> dict:
    return DB["phones"].get(cn) or {}


def _view_bill(cn: str) -> dict:
    b = _bill(cn)
    paid = DB["payments"].get(cn)
    status = "Paid" if paid else b["status"]
    days = (datetime.fromisoformat(b["due_date"]).date() - today()).days
    return {
        "bill_id": f"KP-{cn[-6:]}-{b['due_date'][:7].replace('-', '')}",
        "amount": b["amount"],
        "months": b["months"],
        "due_date": b["due_date"],
        "days_past_due": max(-days, 0) if status != "Paid" else 0,
        "status": status,
        "paid_at": paid["paid_at"] if paid else None,
        "payment_link": public_url(SLUG, f"pay/{cn}") if status != "Paid" else None,
    }


def _account(c) -> dict:
    p = _phone(c.consumer_no)
    return {
        "consumer_number": c.consumer_no,
        "name": c.name,
        "mobile": p.get("mobile") or "",
        "language": p.get("language") or LANGUAGE,
        "address": c.address,
        "area": _area(c),
        "division": c.division,
        "feeder": c.feeder,
        "transformer": c.dt,
        "category": c.category,
        "status": "Active",
        "ebill": c.consumer_no in DB["ebill"],
    }


# --- accounts and bills -------------------------------------------------------------------------


@app.get("/accounts", dependencies=KEYED, operation_id="findAccounts", summary="A consumer's accounts by mobile")
def find_accounts(phone: str = Query(description="The consumer's registered mobile")) -> dict:
    mobile = valid_mobile(phone)
    rows = [_account(_consumer(cn)) for cn, p in DB["phones"].items()
            if p.get("mobile") == mobile and (cn in CONSUMERS or cn in DB["adopted"])]
    return {"count": len(rows), "accounts": rows}


@app.get("/accounts/{consumer_number}", dependencies=KEYED, operation_id="getAccount", summary="One account")
def get_account(consumer_number: str) -> dict:
    return _account(_consumer(consumer_number))


@app.get("/accounts/{consumer_number}/bills", dependencies=KEYED, operation_id="getBills", summary="The latest bill")
def get_bills(consumer_number: str) -> dict:
    c = _consumer(consumer_number)
    return {"consumer_number": c.consumer_no, "mobile": _phone(c.consumer_no).get("mobile") or "",
            "bills": [_view_bill(c.consumer_no)]}


@app.get("/accounts/{consumer_number}/payment-link", dependencies=KEYED, operation_id="getPaymentLink",
         summary="A link to pay what is due")
def payment_link(consumer_number: str) -> dict:
    c = _consumer(consumer_number)
    b = _view_bill(c.consumer_no)
    if b["status"] == "Paid":
        raise HTTPException(409, f"Nothing is due on {c.consumer_no}.")
    return {"consumer_number": c.consumer_no, "amount": b["amount"], "payment_link": b["payment_link"]}


@app.get("/bills/due", dependencies=KEYED, operation_id="listBillsDue",
         summary="Unpaid bills of consumers with a mobile, for reminder and arrears calls")
def bills_due(within_days: int = Query(default=15, ge=0, le=60, description="Due within this many days (overdue bills are always included)")) -> dict:
    rows = []
    for cn, p in DB["phones"].items():
        if (cn not in CONSUMERS and cn not in DB["adopted"]) or not p.get("mobile"):
            continue
        c, b = _consumer(cn), _view_bill(cn)
        days = (datetime.fromisoformat(b["due_date"]).date() - today()).days
        if b["status"] != "Unpaid" or days > within_days:
            continue
        rows.append({
            "consumer_number": cn, "consumer_name": c.name, "mobile": p["mobile"],
            "language": p.get("language") or LANGUAGE, "bill_id": b["bill_id"], "bill_amount": b["amount"],
            "due_date": b["due_date"], "days_past_due": b["days_past_due"], "months": b["months"],
            "payment_link": b["payment_link"], "address": c.address, "area": _area(c), "division": c.division,
            "feeder": c.feeder, "ebill": cn in DB["ebill"],
        })
    return {"count": len(rows), "bills": sorted(rows, key=lambda r: -r["bill_amount"])}


# --- outages ------------------------------------------------------------------------------------


def _standing() -> list[dict]:
    """Two outages that are always current, so the demo works on any day: a
    fault on Saheed Nagar's feeder now, and a planned shutdown on Nayapalli's
    feeder tomorrow morning."""
    now = datetime.now(IST).replace(second=0, microsecond=0)
    tomorrow = (now + timedelta(days=1)).replace(hour=10, minute=0)
    by_name = {loc.name: i for i, loc in enumerate(master.LOCALITIES)}

    def feeder(name: str) -> str:
        i = by_name[name]
        return f"F-{i + 11:02d}-{master.LOCALITIES[i].code}"

    return [
        {"outage_id": "OUT-STANDING-1", "kind": "fault", "feeder": feeder("Saheed Nagar"),
         "area": "Saheed Nagar, Bhubaneswar", "reason": "a fault on the 11 kV line, being repaired",
         "started_at": (now - timedelta(minutes=40)).isoformat(), "expected_restore": (now + timedelta(hours=2)).isoformat()},
        {"outage_id": "OUT-STANDING-2", "kind": "planned", "feeder": feeder("Nayapalli"),
         "area": "Nayapalli, Bhubaneswar", "reason": "planned maintenance of the transformer and tree trimming",
         "started_at": tomorrow.isoformat(), "expected_restore": (tomorrow + timedelta(hours=4)).isoformat()},
    ]


def _outages() -> list[dict]:
    now = datetime.now(IST)
    out = []
    for o in _standing() + list(DB["outages"].values()):
        end = datetime.fromisoformat(o["expected_restore"])
        start = datetime.fromisoformat(o["started_at"])
        if end <= now:
            continue
        status = "ongoing" if start <= now else "planned"
        out.append({**o, "status": status})
    return out


def _speak_time(iso: str) -> str:
    """'4:30 PM today', '10:00 AM tomorrow', '10:00 AM on 2 Jan' — what a call says."""
    t = datetime.fromisoformat(iso).astimezone(IST)
    hm = t.strftime("%I:%M %p").lstrip("0")
    days = (t.date() - today()).days
    return f"{hm} today" if days == 0 else f"{hm} tomorrow" if days == 1 else f"{hm} on {t.day} {t.strftime('%b')}"


@app.get("/outages", dependencies=KEYED, operation_id="listOutages", summary="Current faults and planned shutdowns")
def list_outages() -> dict:
    rows = _outages()
    return {"count": len(rows), "outages": rows}


class OutageIn(BaseModel):
    feeder: str = Field(description="Feeder code, e.g. F-12-NP (GET /outages shows the codes in use; every consumer's feeder is on their account)")
    kind: str = Field(default="fault", pattern="^(fault|planned)$")
    reason: str = Field(default="a fault on the line", max_length=200)
    starts_in_minutes: int = Field(default=0, ge=-600, le=60 * 24 * 14)
    hours: float = Field(default=2, gt=0, le=72)


@app.post("/outages", dependencies=KEYED, operation_id="createOutage", tags=["Test data"],
          summary="Start a fault or plan a shutdown on a feeder")
def create_outage(body: OutageIn) -> dict:
    feeders = {c.feeder: c for c in master.CONSUMERS}
    c = feeders.get(body.feeder.strip().upper())
    if c is None:
        raise HTTPException(404, f"No feeder {body.feeder}. Feeders look like F-11-SN.")
    start = datetime.now(IST).replace(second=0, microsecond=0) + timedelta(minutes=body.starts_in_minutes)
    oid = DB.next_id("outages", "OUT-", 7001)
    DB["outages"][oid] = {"outage_id": oid, "kind": body.kind, "feeder": c.feeder, "area": _area(c),
                          "reason": body.reason, "started_at": start.isoformat(),
                          "expected_restore": (start + timedelta(hours=body.hours)).isoformat()}
    DB.save()
    return {**DB["outages"][oid], "consumers_on_feeder": sum(1 for x in master.CONSUMERS if x.feeder == c.feeder)}


@app.delete("/outages/{outage_id}", dependencies=KEYED, operation_id="endOutage", tags=["Test data"],
            summary="Supply restored: end an outage")
def end_outage(outage_id: str) -> dict:
    if DB["outages"].pop(outage_id, None) is None:
        raise HTTPException(404, f"No outage {outage_id} (the two standing ones cannot be ended).")
    DB.save()
    return {"ended": outage_id}


@app.get("/accounts/{consumer_number}/outage", dependencies=KEYED, operation_id="getOutage",
         summary="Is there a power cut or a planned shutdown at this account's address")
def account_outage(consumer_number: str) -> dict:
    c = _consumer(consumer_number)
    for o in _outages():
        if o["feeder"] == c.feeder:
            return {"consumer_number": c.consumer_no, "status": "No supply" if o["status"] == "ongoing" else "Planned shutdown",
                    "kind": o["kind"], "cause": o["reason"], "area": o["area"],
                    "from": _speak_time(o["started_at"]), "expected_restore": _speak_time(o["expected_restore"]),
                    "outage_id": o["outage_id"]}
    return {"consumer_number": c.consumer_no, "status": "Supply normal", "cause": "", "area": _area(c),
            "expected_restore": "", "note": "No known fault or shutdown on this consumer's feeder: register a complaint."}


@app.get("/outages/consumers", dependencies=KEYED, operation_id="listOutageConsumers",
         summary="Consumers with a mobile on feeders with a fault or a planned shutdown")
def outage_consumers(kind: str | None = Query(default=None, pattern="^(fault|planned)$")) -> dict:
    rows = []
    for o in _outages():
        if kind and o["kind"] != kind:
            continue
        for cn, p in DB["phones"].items():
            c = CONSUMERS.get(cn)
            if c is None or c.feeder != o["feeder"] or not p.get("mobile"):
                continue
            rows.append({"consumer_number": cn, "consumer_name": c.name, "mobile": p["mobile"],
                         "language": p.get("language") or LANGUAGE, "area": o["area"], "feeder": o["feeder"],
                         "kind": o["kind"], "cause": o["reason"], "started_at": o["started_at"][:16],
                         "expected_restore": o["expected_restore"][:16], "restore_said": _speak_time(o["expected_restore"]),
                         "outage_id": o["outage_id"]})
    return {"count": len(rows), "consumers": rows}


# --- complaints, e-bill, promises ---------------------------------------------------------------


class ComplaintIn(BaseModel):
    consumer_number: str
    category: str = Field(default="No supply", max_length=80)
    description: str = Field(default="", max_length=1000)
    mobile: str | None = None


@app.post("/complaints", dependencies=KEYED, operation_id="raiseComplaint", summary="Raise a complaint")
def raise_complaint(body: ComplaintIn) -> dict:
    c = _consumer(body.consumer_number)
    ticket = DB.next_id("complaints", "KP-C-", 40001)
    hours = 4 if "supply" in body.category.lower() else 72
    row = {"ticket": ticket, "consumer_number": c.consumer_no, "category": body.category,
           "description": body.description, "mobile": valid_mobile(body.mobile) if body.mobile else _phone(c.consumer_no).get("mobile", ""),
           "status": "Open", "raised_at": now_iso(),
           "expected_by": (datetime.now(IST) + timedelta(hours=hours)).isoformat(timespec="minutes")}
    DB["complaints"][ticket] = row
    DB.save()
    return {"complaint": row, "message": f"Complaint {ticket} registered: {body.category}."}


@app.get("/complaints", dependencies=KEYED, operation_id="listComplaints", summary="Complaints, newest first")
def list_complaints(consumer_number: str | None = None) -> dict:
    rows = [r for r in DB["complaints"].values() if not consumer_number or r["consumer_number"] == consumer_number]
    return {"count": len(rows), "complaints": sorted(rows, key=lambda r: r["raised_at"], reverse=True)}


class EbillIn(BaseModel):
    mobile: str | None = Field(default=None, description="The WhatsApp number for the bill; the registered mobile when blank")


@app.post("/accounts/{consumer_number}/ebill", dependencies=KEYED, operation_id="registerEbill",
          summary="Send this consumer's bill on WhatsApp instead of paper")
def register_ebill(consumer_number: str, body: EbillIn) -> dict:
    c = _consumer(consumer_number)
    mobile = valid_mobile(body.mobile) if body.mobile else _phone(c.consumer_no).get("mobile", "")
    DB["ebill"][c.consumer_no] = {"mobile": mobile, "at": now_iso()}
    DB.save()
    return {"consumer_number": c.consumer_no, "ebill": True,
            "message": f"Bills for {c.consumer_no} will come on WhatsApp{(' to …' + mobile[-4:]) if mobile else ''}; paper bills stop."}


@app.get("/ebill", dependencies=KEYED, operation_id="listEbill", summary="Consumers who switched to e-bill")
def list_ebill() -> dict:
    return {"count": len(DB["ebill"]), "consumers": DB["ebill"]}


class PromiseIn(BaseModel):
    promise_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    amount: float | None = None


@app.post("/accounts/{consumer_number}/promise", dependencies=KEYED, operation_id="recordPromise",
          summary="Record a promise to pay by a date")
def record_promise(consumer_number: str, body: PromiseIn) -> dict:
    c = _consumer(consumer_number)
    amount = body.amount if body.amount else _view_bill(c.consumer_no)["amount"]
    DB["promises"][c.consumer_no] = {"promise_date": body.promise_date, "amount": amount, "at": now_iso()}
    DB.save()
    return {"consumer_number": c.consumer_no, "promise_date": body.promise_date, "amount": amount,
            "message": f"Promise to pay ₹{amount:,.0f} by {body.promise_date} noted."}


# --- test data ----------------------------------------------------------------------------------


class AccountEdit(BaseModel):
    mobile: str = Field(description="Your own mobile, to receive the calls and messages")
    language: str = Field(default=LANGUAGE, description="or-IN (Odia), hi-IN or en-IN")


@app.patch("/accounts/{consumer_number}", dependencies=KEYED, operation_id="testEditAccount", tags=["Test data"],
           summary="Put your own mobile on a consumer, to try a campaign on your phone")
def edit_account(consumer_number: str, body: AccountEdit) -> dict:
    c = _consumer(consumer_number)
    DB["phones"][c.consumer_no] = {"mobile": valid_mobile(body.mobile), "language": body.language}
    DB.save()
    return _account(c)


class TestPhones(BaseModel):
    phones: list[str] = Field(min_length=1, max_length=10, description="Your own mobiles")
    kind: str = Field(default="overdue", pattern="^(overdue|due|fault|planned)$",
                      description="Whose numbers they become: the largest overdue bills, bills due soon, or consumers on a fault / planned-shutdown feeder")
    language: str = Field(default=LANGUAGE)


@app.put("/test-phones", dependencies=KEYED, operation_id="testSetPhones", tags=["Test data"],
         summary="Give your phones to consumers: the only numbers any campaign can call")
def set_test_phones(body: TestPhones) -> dict:
    phones = [valid_mobile(p) for p in body.phones]
    if body.kind in ("fault", "planned"):
        feeders = {o["feeder"] for o in _outages() if o["kind"] == body.kind}
        pool = [c for c in master.CONSUMERS if c.feeder in feeders and c.planted != "vague"]
    else:
        def keep(c) -> bool:
            b = _view_bill(c.consumer_no)
            overdue = b["days_past_due"] > 0
            return b["status"] == "Unpaid" and (overdue if body.kind == "overdue" else not overdue)
        pool = sorted((c for c in master.CONSUMERS if c.planted != "vague" and keep(c)),
                      key=lambda c: -_bill(c.consumer_no)["amount"])
    DB["phones"].clear()
    given = []
    for phone, c in zip(phones, pool, strict=False):
        DB["phones"][c.consumer_no] = {"mobile": phone, "language": body.language}
        given.append({**_account(c), "bill": _view_bill(c.consumer_no)})
    DB.save()
    return {"kind": body.kind, "given": given, "note": "Every other consumer has no mobile, so no campaign can call them."}


@app.post("/reset", dependencies=KEYED, operation_id="testReset", tags=["Test data"], summary="Back to the original data")
def reset() -> dict:
    DB.reset()
    return {"reset": True}


# --- the page a consumer opens from the link ---------------------------------------------------


@app.get("/pay/{consumer_number}", response_class=HTMLResponse, include_in_schema=False)
def pay_page(consumer_number: str) -> str:
    c = CONSUMERS.get(consumer_number)
    if c is None:
        return page("Link not found", ["This payment link does not exist."])
    b = _view_bill(c.consumer_no)
    if b["status"] == "Paid":
        return page("Paid", [f"Consumer {c.consumer_no}: nothing is due. Thank you."])
    return page(f"Pay ₹{b['amount']:,.0f} to {BUSINESS}",
                [f"Consumer {c.consumer_no} · {c.name}", f"Due {b['due_date']}"],
                button="Pay now", note="A sample payment page: no money is taken.")


@app.post("/pay/{consumer_number}", response_class=HTMLResponse, include_in_schema=False)
def pay_now(consumer_number: str) -> str:
    c = CONSUMERS.get(consumer_number)
    if c is None:
        return page("Link not found", ["This payment link does not exist."])
    b = _view_bill(c.consumer_no)
    if b["status"] != "Paid":
        DB["payments"][c.consumer_no] = {"amount": b["amount"], "paid_at": now_iso(), "mode": "UPI (payment link)"}
        DB.save()
    return page("Payment successful", [f"₹{b['amount']:,.0f} received for consumer {c.consumer_no}. Thank you."],
                note="A sample payment page: no money was taken.")
