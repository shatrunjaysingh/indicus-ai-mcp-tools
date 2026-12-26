"""The consumer master (services/discom_master.py): Odisha consumers with the
address on record, the DT and feeder, some readers' GPS, and some records
wrong on purpose."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))

from fastapi.testclient import TestClient  # noqa: E402

import discom_api  # noqa: E402
import discom_master as master  # noqa: E402

client = TestClient(discom_api.app)


def test_the_master_is_odisha_paged_and_the_same_every_time():
    assert len(master.CONSUMERS) == len(master.LOCALITIES) * master.PER_LOCALITY
    assert master._build() == master.CONSUMERS  # deterministic
    r = client.get("/master/consumers", params={"division": "Berhampur", "limit": 10}).json()
    assert r["returned"] == 10 and r["total"] == 3 * master.PER_LOCALITY
    assert set(r["divisions"]) == {"Bhubaneswar", "Cuttack", "Khordha Rural", "Berhampur", "Ganjam Rural"}
    row = r["consumers"][0]
    assert {"consumer_no", "name", "address", "pincode", "dt", "feeder", "reader_lat", "reader_lng"} <= set(row)
    numbers = [c.consumer_no for c in master.CONSUMERS]
    assert len(set(numbers)) == len(numbers)


def test_some_records_are_wrong_on_purpose_and_some_have_gps():
    planted = {c.planted for c in master.CONSUMERS}
    assert {"wrong_pincode", "moved", "vague"} <= planted
    with_gps = [c for c in master.CONSUMERS if c.reader_lat is not None]
    assert with_gps and all(not c.planted for c in with_gps)
    # Village addresses read the way bills write them.
    assert any(c.address.startswith("At-") and "Dist-" in c.address for c in master.CONSUMERS)


def test_a_call_campaign_file_rings_only_the_test_numbers():
    """The demo book is never given real numbers: a call file needs test numbers,
    one row each, with a name, amount and due date to speak."""
    r = client.get("/portfolio/export", params={"division": "Bhubaneswar", "call_campaign": True})
    assert r.status_code == 400 and "test_phones" in r.json()["detail"]
    r = client.get("/portfolio/export", params={"division": "Bhubaneswar", "call_campaign": True,
                                                "test_phones": "98000 00001, +91 98000 00002"})
    body = r.json()
    assert r.status_code == 200 and body["rows"] == 2 and body["columns"][0] == "Phone"
    assert [p["Phone"] for p in body["preview"]] == ["+919800000001", "+919800000002"]
    assert all(p["Name"] and p["Amount"] and p["Due Date"] for p in body["preview"])
    assert client.get("/portfolio/export", params={"call_campaign": True, "test_phones": "12345"}).status_code == 400


def test_a_call_file_reads_naturally():
    """Indian grouping for the amount, and a due date that has not passed."""
    from datetime import date, datetime

    import discom_api as api

    assert api._rupees(756313) == "7,56,313" and api._rupees(4250) == "4,250" and api._rupees(950) == "950"
    for no in ("IN-991814", "IN-1084877", "IN-1233754"):
        _, due = api._person(no)
        assert datetime.strptime(due, "%d %B %Y").date() > date.today()
