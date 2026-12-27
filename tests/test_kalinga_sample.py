"""Kalinga Power (services/sample_kalinga_api.py): an Odisha utility whose call
lists only ever carry the tester's own phones."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))
os.environ.setdefault("SAMPLE_STATE_DIR", tempfile.mkdtemp())
os.environ["SAMPLE_CLIENT_API_KEY"] = ""

import sample_kalinga_api as kp
from fastapi.testclient import TestClient

client = TestClient(kp.app)
MINE = ["+918826889512", "+919031974521", "+918757869540"]


def setup_function() -> None:
    client.post("/reset")


def test_no_phone_means_no_one_to_call():
    assert client.get("/bills/due").json()["count"] == 0
    assert client.get("/outages/consumers").json()["count"] == 0


def test_test_phones_go_to_the_largest_overdue_bills_and_only_they_are_listed():
    got = client.put("/test-phones", json={"phones": MINE, "kind": "overdue"}).json()
    assert len(got["given"]) == 3
    amounts = [g["bill"]["amount"] for g in got["given"]]
    assert amounts == sorted(amounts, reverse=True)
    assert all(g["bill"]["days_past_due"] > 0 for g in got["given"])
    due = client.get("/bills/due").json()
    assert due["count"] == 3
    assert {r["mobile"] for r in due["bills"]} == set(MINE)
    row = due["bills"][0]
    assert row["language"] == "or-IN" and row["address"] and row["area"] and row["payment_link"].endswith(f"/pay/{row['consumer_number']}")


def test_paying_on_the_link_marks_the_bill_paid_and_drops_it_from_the_list():
    client.put("/test-phones", json={"phones": MINE[:1], "kind": "overdue"})
    cn = client.get("/bills/due").json()["bills"][0]["consumer_number"]
    assert "Pay now" in client.get(f"/pay/{cn}").text
    assert "Payment successful" in client.post(f"/pay/{cn}").text
    assert client.get(f"/accounts/{cn}/bills").json()["bills"][0]["status"] == "Paid"
    assert client.get("/bills/due").json()["count"] == 0


def test_outages_reach_only_the_feeder_and_say_times_a_call_can_speak():
    client.put("/test-phones", json={"phones": MINE[:2], "kind": "fault"})
    rows = client.get("/outages/consumers", params={"kind": "fault"}).json()["consumers"]
    assert len(rows) == 2 and all(r["kind"] == "fault" for r in rows)
    assert rows[0]["restore_said"].endswith("today") or "tomorrow" in rows[0]["restore_said"]
    assert rows[0]["expected_restore"][:4].isdigit() and "T" in rows[0]["expected_restore"]
    cn = rows[0]["consumer_number"]
    out = client.get(f"/accounts/{cn}/outage").json()
    assert out["status"] == "No supply" and out["cause"]
    assert client.get("/outages/consumers", params={"kind": "planned"}).json()["count"] == 0


def test_a_new_planned_shutdown_and_its_end():
    feeder = kp.master.CONSUMERS[200].feeder
    made = client.post("/outages", json={"feeder": feeder, "kind": "planned", "starts_in_minutes": 120, "hours": 3}).json()
    assert made["consumers_on_feeder"] > 0
    assert any(o["outage_id"] == made["outage_id"] and o["status"] == "planned" for o in client.get("/outages").json()["outages"])
    assert client.delete(f"/outages/{made['outage_id']}").json()["ended"] == made["outage_id"]


def test_ebill_promise_and_complaint():
    client.put("/test-phones", json={"phones": MINE[:1]})
    cn = client.get("/bills/due").json()["bills"][0]["consumer_number"]
    assert client.post(f"/accounts/{cn}/ebill", json={}).json()["ebill"] is True
    assert client.get(f"/accounts/{cn}").json()["ebill"] is True
    p = client.post(f"/accounts/{cn}/promise", json={"promise_date": "2027-01-05"}).json()
    assert p["amount"] > 0
    c = client.post("/complaints", json={"consumer_number": cn, "category": "Bill problem"}).json()
    assert c["complaint"]["ticket"].startswith("KP-C-")


def test_a_link_asked_for_by_another_container_uses_the_public_address(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://example.test")
    client.put("/test-phones", json={"phones": MINE[:1], "kind": "overdue"})
    row = client.get("/bills/due", headers={"host": "mcp-tools:8304"}).json()["bills"][0]
    assert row["payment_link"] == f"https://example.test/kalinga/pay/{row['consumer_number']}"
    own = client.get("/bills/due", headers={"host": "localhost:8304"}).json()["bills"][0]
    assert own["payment_link"].startswith("https://localhost:8304/")


def test_accounts_from_a_call_file_are_known_here_for_lookups_promises_and_complaints():
    n = kp.adopt([{"consumer_no": "IN-991814", "name": "Dillip Reddy", "mobile": "+918826889512",
                   "amount": 756313.2, "due_date": "2027-01-09", "language": "or-IN"}])
    assert n == 1
    acc = client.get("/accounts/IN-991814").json()
    assert acc["name"] == "Dillip Reddy" and acc["mobile"] == "+918826889512"
    bill = client.get("/accounts/IN-991814/bills").json()
    assert bill["mobile"] == "+918826889512" and bill["bills"][0]["amount"] == 756313.2
    assert bill["bills"][0]["due_date"] == "2027-01-09" and bill["bills"][0]["status"] == "Unpaid"
    p = client.post("/accounts/IN-991814/promise", json={"promise_date": "2027-01-05"}).json()
    assert p["amount"] == 756313.2
    c = client.post("/complaints", json={"consumer_number": "IN-991814", "category": "Bill problem"}).json()
    assert c["complaint"]["consumer_number"] == "IN-991814"
    # Never a number that is not a whole mobile.
    assert kp.adopt([{"consumer_no": "IN-1", "name": "x", "mobile": "12", "amount": 1, "due_date": "2027-01-01"}]) == 0


def test_a_test_phone_finds_the_account_its_newest_call_file_gave_it():
    kp.adopt([{"consumer_no": "IN-991814", "name": "Dillip Reddy", "mobile": "+918826889512",
               "amount": 9000.0, "due_date": "2027-01-09"}])
    kp.adopt([{"consumer_no": "DL-700123", "name": "Asha Patra", "mobile": "+918826889512",
               "amount": 4200.0, "due_date": "2027-01-10"}])
    found = client.get("/accounts", params={"phone": "+918826889512"}).json()
    assert [a["name"] for a in found["accounts"]] == ["Asha Patra"]
    # The account itself is still there to look up by its number.
    assert client.get("/accounts/IN-991814").json()["name"] == "Dillip Reddy"
    due = client.get("/bills/due").json()["bills"]
    assert [b["consumer_name"] for b in due if b["mobile"] == "+918826889512"] == ["Asha Patra"]
