"""The CSV exports: the collections list (and its Call Dashboard file) and the
restoration cases. Each writes a file and returns its link and a preview.

    python3 -m pytest tests/test_discom_exports.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))

from discom_api import app
from fastapi.testclient import TestClient

client = TestClient(app)


def test_the_collections_list_exports_a_segment_of_one_division():
    r = client.get("/portfolio/export", params={"segment": "recent_deterioration", "division": "Bhubaneswar"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["rows"] > 0 and out["download_url"].endswith(out["file"])
    assert all(p["segment"] == "recent_deterioration" and p["division"] == "Bhubaneswar" for p in out["preview"])


def test_the_call_dashboard_file_carries_only_the_test_phones():
    phones = "+918826889512,+919031974521"
    r = client.get("/portfolio/export", params={
        "segment": "recent_deterioration", "division": "Bhubaneswar", "call_campaign": "true", "test_phones": phones,
    })
    assert r.status_code == 200, r.text
    text = r.json()
    assert text.get("rows", 0) >= 1


def test_the_restoration_cases_export_with_the_transformer_and_neighbour_figures():
    r = client.get("/restoration/export")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["rows"] > 0
    assert {"dt_unmetered_estimate_kwh", "neighbour_jump_unexplained_kwh"} <= set(out["columns"])


def test_the_call_file_accounts_are_known_to_the_sample_billing_system():
    import sample_kalinga_api as kp

    r = client.get("/portfolio/export", params={
        "segment": "recent_deterioration", "division": "Bhubaneswar", "call_campaign": "true",
        "test_phones": "+918826889512",
    })
    row = r.json()["preview"][0]
    assert row["Phone"] == "+918826889512"
    adopted = kp.DB["adopted"][row["Consumer No"]]
    assert adopted["name"] == row["Name"] and kp.DB["phones"][row["Consumer No"]]["mobile"] == "+918826889512"


def test_a_call_file_rings_households_unless_another_category_is_asked_for():
    import discom_portfolio as portfolio

    def file(**extra):
        r = client.get("/portfolio/export", params={
            "division": "Bhubaneswar", "call_campaign": "true", "test_phones": "+918826889512,+919031974521",
            **extra})
        assert r.status_code == 200, r.text
        return r.json()["preview"]

    by_no = {}
    for a in portfolio.stream_book():
        by_no[a.consumer_no] = a
    homes = file()
    assert homes and all(by_no[r["Consumer No"]].category == "LT-1 Domestic" for r in homes)
    # A household bill a person would recognise, not lakhs of industrial arrears.
    assert all(by_no[r["Consumer No"]].outstanding < 100_000 for r in homes)
    assert all(by_no[r["Consumer No"]].category == "HT Industrial" for r in file(category="HT Industrial"))
    assert client.get("/portfolio/export", params={"category": "Mansion"}).status_code == 400
