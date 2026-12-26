"""The documents on a DISCOM consumer's file, and the files behind them.

    python3 -m pytest tests/test_discom_documents.py

Needs fastapi and httpx (the service's own dependencies). The files are the
committed output of seeds/make_discom_documents.py; the test does not rebuild
them, it checks they are there, are what the listing says, and are served.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))

import discom_documents as documents  # noqa: E402
from discom_api import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def test_every_listed_document_has_its_file() -> None:
    for consumer, docs in documents.DOCUMENTS.items():
        for d in docs:
            path = documents.FILES / d["file"]
            assert path.is_file(), (consumer, d["file"])
            assert path.stat().st_size > 500


def test_the_listing_links_each_file_and_vouches_for_nothing() -> None:
    out = documents.for_consumer("cm-5561093")
    assert out["consumer_no"] == "CM-5561093"
    assert [d["kind"] for d in out["documents"]] == ["payment_receipt", "meter_photograph"]
    for d in out["documents"]:
        assert d["url"].endswith("/documents/" + d["file_name"])
        assert "file" not in d  # the internal name is not the API's field
        assert d["presented_as"] and d["submitted_by"] in ("consumer", "field_staff")
    assert "Nothing here has been checked" in out["note"]
    assert documents.for_consumer("DL-9982334")["documents"] == []


def test_the_forgeries_and_the_genuine_pair_are_as_described() -> None:
    """The receipt presented by CM-5561093 was saved a second time by an online
    editor with the amount changed; IN-7734021's is one save by the gateway."""
    forged = (documents.FILES / "receipt-CM-5561093.pdf").read_bytes()
    genuine = (documents.FILES / "receipt-IN-7734021.pdf").read_bytes()
    assert forged.count(b"%%EOF") == 2 and b"iLovePDF" in forged and b"12,300.00" in forged
    assert genuine.count(b"%%EOF") == 1 and b"iLovePDF" not in genuine
    recycled = (documents.FILES / "meter-photo-CM-5561093.jpg").read_bytes()
    clean = (documents.FILES / "meter-photo-IN-7734021.jpg").read_bytes()
    assert b"Snapseed" in recycled and b"2025:11:02" in recycled
    assert b"Snapseed" not in clean


def test_the_api_lists_and_serves_them() -> None:
    client = TestClient(app)
    r = client.get("/consumers/CM-5561093/documents")
    assert r.status_code == 200
    docs = r.json()["documents"]
    assert len(docs) == 2
    name = docs[0]["url"].rsplit("/", 1)[-1]
    f = client.get(f"/documents/{name}")
    assert f.status_code == 200
    assert f.headers["content-type"].startswith("application/pdf")
    assert f.content.startswith(b"%PDF")
    assert client.get("/documents/../services/discom_api.py").status_code in (404, 400)
    assert client.get("/documents/nothing.pdf").status_code == 404
    assert client.get("/consumers/ZZ-0000000/documents").status_code == 404


def test_the_planted_cases_are_in_the_screening_list() -> None:
    """Scene 1 to scene 2 without a seam: the ranked list the agent shows
    contains the consumer whose case it then builds."""
    client = TestClient(app)
    top = client.get("/screening/accounts", params={"division": "Ganjam Rural", "min_risk": 91, "limit": 5}).json()
    assert top["accounts"][0]["consumer_no"] == "CM-5561093"
    assert top["accounts"][0]["recommended"] == "INSPECT_URGENT"
    assert "3 tamper events with no work order" in top["accounts"][0]["signals_fired"]
    one = client.get("/screening/accounts/CM-5561093").json()
    assert one["anomaly_risk"] == 100
    explained = client.get("/screening/accounts/IN-7734021").json()
    assert explained["anomaly_risk"] == 0 and explained["risk_before_suppression"] == 22
    assert explained["suppressed_by"] == "sanctioned load surrender"
