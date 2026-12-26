"""The transformer energy balance and the inactive-meter check.

    python3 -m pytest tests/test_discom_dt.py

Needs fastapi and httpx (the service's own dependencies).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))

import discom_dt as dt  # noqa: E402
import discom_inactive as inactive  # noqa: E402
from discom_api import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def test_the_balance_adds_up_on_every_transformer() -> None:
    for t in dt.RANKED:
        for i, b, tl, cl in zip(t.input_kwh, t.billed_kwh, t.technical_loss_kwh,
                                t.commercial_loss_kwh, strict=True):
            assert i == b + tl + cl
        assert 0.015 <= sum(t.technical_loss_kwh) / sum(t.input_kwh) <= 0.09
        assert t.recommended == dt.band(t.loss_pct)


def test_the_lossy_transformer_leads_to_the_case() -> None:
    """Scene 1c to scene 2: the transformer over Sunrise Cold Storage is
    losing a fifth of what it carries, and Sunrise's own unexplained drop
    accounts for most of it — with a remainder that is left unexplained."""
    e = dt.explain("dt-7745")
    assert e["recommended"] == "INVESTIGATE_URGENT" and e["commercial_loss_pct_3m"] >= 20
    flagged = [c["consumer_no"] for c in e["consumers_with_unexplained_signals"]]
    assert flagged == ["CM-5561093"]
    assert 55 <= e["explained_share_pct"] <= 80
    assert e["unexplained_kwh_per_month"] > 0
    assert "not" in e["how_to_read"] and "attributing" in e["how_to_read"]


def test_the_balanced_transformer_corroborates_the_surrender() -> None:
    e = dt.explain("DT-9001")
    assert e["recommended"] == "WITHIN_NOISE" and e["commercial_loss_pct_3m"] < 5
    assert [c["consumer_no"] for c in e["consumers_with_documented_reason"]] == ["IN-7734021"]
    assert e["consumers_with_unexplained_signals"] == []
    # Input fell with billing: the load really went away.
    assert e["series"][-1]["input_kwh"] < 0.6 * e["series"][0]["input_kwh"]


def test_the_old_town_transformer_shows_the_silent_meters() -> None:
    """A gap the consumer screen cannot see: a disconnected consumer recording
    again, and a meter recorded as in a store reporting from the field."""
    e = dt.explain("DT-4587")
    assert e["recommended"] in ("INVESTIGATE", "INVESTIGATE_URGENT")
    assert [r["consumer_no"] for r in e["disconnected_but_recording"]] == ["CM-8890145"]
    assert [r["consumer_no"] for r in e["inactive_but_recording"]] == ["IA-3317702"]
    assert e["explained_share_pct"] < 50


def test_the_consumer_spread_is_stable_and_keeps_off_the_planted_transformers() -> None:
    import discom_theft as theft
    first = dt._dt_of(theft.RANKED[5])
    assert first == dt._dt_of(theft.RANKED[5])
    assert first not in {"DT-7745", "DT-4587", "DT-9001", "DT-1120", "DT-2210", "DT-3312"}


def test_inactive_meters_keep_the_explained_rows_and_rank_the_lead_first() -> None:
    lead = inactive.one("IA-3317702")
    assert lead["recommended"] == "FIELD_VERIFY" and lead["status"] == "meter_removed_per_record"
    assert "No NC, RC or meter-reissue order" in lead["note"]
    assert lead["not_established"].startswith("A reading")
    explained = inactive.one("IA-2208115")
    assert explained["recommended"] == "RECONCILE_RECORDS" and explained["order_reference"] == "NC/2026/0812"
    out = inactive.listing(division="Bhubaneswar", include_explained=False, limit=3)
    assert out["meters"][0]["consumer_no"] == "IA-3317702"
    assert all(m["explanation"] is None for m in out["meters"])
    both = inactive.listing(include_explained=True, limit=100)
    assert both["all_divisions"]["explained_by_order_register"] > 0
    assert both["matching"] == both["all_divisions"]["recording_in_window"]
    # A division's own counts sit beside the run's, so neither is read as the other.
    east = inactive.listing(division="Bhubaneswar", include_explained=True, limit=5)
    assert east["this_selection"]["division"] == "Bhubaneswar"
    assert east["this_selection"]["recording_in_window"] == east["matching"] < east["all_divisions"]["recording_in_window"]


def test_the_api_serves_both_checks() -> None:
    client = TestClient(app)
    r = client.get("/dt/balance", params={"division": "Ganjam Rural", "min_loss_pct": 20, "limit": 5})
    assert r.status_code == 200
    body = r.json()
    assert "DT-7745" in [t["dt_id"] for t in body["transformers"]]
    assert body["filters_applied"]["min_loss_pct_boundary"] == "inclusive (>=)"
    assert client.get("/dt/DT-7745/balance").json()["dt_id"] == "DT-7745"
    assert client.get("/dt/DT-0000/balance").status_code == 404
    r = client.get("/inactive-meters", params={"division": "Bhubaneswar", "limit": 2})
    assert r.status_code == 200 and r.json()["meters"][0]["consumer_no"] == "IA-3317702"
    assert client.get("/inactive-meters/IA-3317702").status_code == 200
    assert client.get("/inactive-meters/ZZ-1").status_code == 404
    ids = {op["operationId"] for p in client.get("/openapi.json").json()["paths"].values() for op in p.values()}
    assert {"getDTEnergyBalance", "explainDTLoss", "listInactiveMetersConsuming", "getInactiveMeter"} <= ids
