"""Theft after disconnection that the meter cannot show.

    python3 -m pytest tests/test_discom_restoration.py

A disconnected meter reading zero is what a disconnection looks like — and
what a premises hooked to the line, or fed from next door, looks like too.
These check that the transformer and neighbour signals surface those cases,
that the arithmetic behind them adds up, and that the innocent look-alikes
and the weak cases are held back.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))

import discom_td as td  # noqa: E402
from discom_api import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

client = TestClient(app)


def _silent(kind: str) -> list:
    return [a for a in td.RANKED if a.restoration_kind == kind]


def test_transformer_figures_add_up() -> None:
    for a in td.RANKED[:5000]:
        if not a.dt_metered:
            assert a.dt_input_before_kwh == a.dt_input_after_kwh == 0
            continue
        before, after = td.dt_loss(a)
        assert before > 0
        s = td.silent_signals(a)
        assert s["dt_loss_rise_kwh"] == after - before
        assert s["dt_unmetered_estimate_kwh"] in (0, max(0, after - before - a.dt_loss_explained_kwh))


def test_silent_cases_surface_with_a_zero_meter() -> None:
    for kind in ("dt_loss", "neighbour_supply"):
        cases = _silent(kind)
        assert cases, kind
        assert all(a.consumption_after_td_kwh == 0 for a in cases)
        assert max(a.restoration_risk for a in cases) >= 70
    body = client.get("/restoration/cases", params={"kind": "dt_loss", "limit": 5}).json()
    assert body["matched"] > 0
    top = body["cases"][0]
    assert top["actual_consumption_kwh"] == 0
    assert top["silent_signals"]["dt_unmetered_share_of_old_use"] >= 0.4


def test_transformer_alone_is_capped_until_the_premises_is_seen_used() -> None:
    for a in _silent("dt_loss"):
        if a.survey_finding not in ("occupied_trading", "occupied_residential"):
            assert a.restoration_risk <= 55, a.consumer_no


def test_documented_explanations_take_the_signal_away() -> None:
    looked = 0
    for a in td.RANKED:
        if a.consumption_after_td_kwh or a.restoration_kind:
            continue
        if a.dt_loss_explanation and a.dt_metered:
            assert td.silent_signals(a)["dt_unmetered_share"] < 0.4
            looked += 1
        if a.neighbour_jumps and all(n["explanation"] for n in a.neighbour_jumps):
            assert td.silent_signals(a)["neighbour_share"] == 0
            looked += 1
    assert looked > 50


def test_unconfirmed_disconnection_caps_silent_cases_too() -> None:
    for a in td.RANKED:
        if a.restoration_kind in ("dt_loss", "neighbour_supply") and not a.executed_and_acknowledged:
            assert a.restoration_risk <= 30
            assert a.restoration_blocked_by


def test_screening_reports_the_silent_cases_and_exclusions() -> None:
    s = client.get("/restoration/screening").json()["silent_restoration"]
    assert s["zero_reads_with_a_signal"] > 0
    assert s["by_signal"]["dt_loss"] > 0 and s["by_signal"]["neighbour_supply"] > 0
    assert s["excluded_as_explained"]["transformer_loss_rise_documented"] > 0


def test_case_and_task_say_what_to_look_for() -> None:
    a = max(_silent("neighbour_supply"), key=lambda x: x.restoration_risk)
    case = client.get(f"/restoration/cases/{a.consumer_no}").json()
    assert case["kind"] == "neighbour_supply"
    assert case["what_the_meter_cannot_show"]["neighbours"]["unexplained_jump_kwh"] > 0
    silent = []
    for kind in ("dt_loss", "neighbour_supply"):
        silent += client.get("/restoration/tasks", params={"min_risk": 70, "kind": kind}).json()["tasks"]
    assert silent
    assert all("Meter reads 0" in t["basis"] for t in silent)
    assert any("neighbour" in " ".join(t["look_for"]) for t in silent if t["kind"] == "neighbour_supply")
