"""The inspection outcome register, the hit rate and the calibration it proposes.

    python3 -m pytest tests/test_discom_outcomes.py

Needs fastapi and httpx (the service's own dependencies). The register's
recorded outcomes go under SAMPLE_STATE_DIR, which these tests point at a
temporary folder so nothing they record outlives them.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))
os.environ["SAMPLE_STATE_DIR"] = tempfile.mkdtemp(prefix="discom-outcomes-")

import discom_outcomes as outcomes  # noqa: E402
import discom_theft as theft  # noqa: E402
from discom_api import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def test_the_history_is_the_three_quarters_the_screening_quotes() -> None:
    by_period = outcomes.summary()["by_quarter"]
    for h in theft.INSPECTION_HISTORY:
        q = by_period[h["period"]]
        assert q["inspections"] == h["inspections"]
        assert q["booked"] == h["theft_or_unauthorised_found"]
        assert abs(q["assessed_inr"] - h["assessed_value"]) < 1.0
        assert abs(q["hit_rate"] - h["hit_rate"]) < 0.002
    # Every booked case carries an assessment and nothing else does.
    for o in outcomes.HISTORY:
        assert (o.assessed_amount_inr > 0) == o.booked
        assert o.result in outcomes.RESULTS


def test_score_led_visits_are_real_consumers_and_the_planted_cases_are_untouched() -> None:
    led = [o for o in outcomes.HISTORY if o.method == "score-led"]
    assert all(o.consumer_no in theft.BY_NO for o in led)
    assert all(o.band_at_selection in ("INSPECT_URGENT", "INSPECT_ROUTINE") for o in led)
    assert not any(o.consumer_no in ("CM-5561093", "IN-7734021") for o in outcomes.rows())
    # The rows at 100 are left for the screening to lead to.
    assert all(theft.BY_NO[o.consumer_no].anomaly_risk < 100 for o in led)
    bands = outcomes.summary()["by_band_at_selection"]
    assert bands["INSPECT_URGENT"]["hit_rate"] > bands["INSPECT_ROUTINE"]["hit_rate"]


def test_the_calibration_rewards_physical_evidence_and_never_peer_deviation() -> None:
    cal = outcomes.calibration()
    p = cal["proposal"]
    m = p["multipliers"]
    assert m["bypass_indicator"] >= 1.0 and m["repeated_tampering"] >= 1.0
    assert m["peer_deviation"] <= 1.0
    assert all(0.75 <= v <= 1.25 for v in m.values())
    # Scale-preserving: the weight in play on the ranked list is unchanged.
    from collections import Counter
    in_play = Counter(k for c in theft.RANKED for k in c.signal_scores)
    was = sum(in_play[k] * theft.BASE_WEIGHTS[k] for k in m)
    now = sum(in_play[k] * theft.BASE_WEIGHTS[k] * m[k] for k in m)
    assert abs(now / was - 1.0) < 0.02
    assert cal["applied"]["state"] == "none"
    eff = cal["effect_if_applied"]
    assert eff["planted_cases"]["CM-5561093"] == {"before": 100, "after": 100}
    assert eff["planted_cases"]["IN-7734021"] == {"before": 0, "after": 0}
    assert eff["rows_changing_band"] < 0.1 * eff["rows_rescored"]
    for k, sig in p["signals"].items():
        assert sig["evidence"] in ("strong", "indicative", "insufficient")
        assert sig["proposed_weight"] == round(theft.BASE_WEIGHTS[k] * m[k], 1)


def test_lift_is_measured_within_method_against_other_signalled_premises() -> None:
    rows = outcomes.rows()
    # Hand computation for one signal, one method.
    led = [o for o in rows if o.method == "score-led" and o.signals_at_selection]
    fired = [o for o in led if "bypass_indicator" in o.signals_at_selection]
    rf = sum(o.booked for o in fired) / len(fired)
    ra = sum(o.booked for o in led) / len(led)
    rnd = [o for o in rows if o.method == "random" and o.signals_at_selection]
    fired_r = [o for o in rnd if "bypass_indicator" in o.signals_at_selection]
    rf_r = sum(o.booked for o in fired_r) / len(fired_r)
    ra_r = sum(o.booked for o in rnd) / len(rnd)
    expect = ((rf / ra) * len(fired) + (rf_r / ra_r) * len(fired_r)) / (len(fired) + len(fired_r))
    assert abs(outcomes._stratified_lift(rows, "bypass_indicator") - expect) < 0.01


def test_recording_an_outcome_changes_the_register_and_the_case_not_the_score() -> None:
    client = TestClient(app)
    recent = outcomes.inspected_recently()
    no = next(c.consumer_no for c in theft.RANKED
              if c.consumer_no.startswith("MS-") and c.anomaly_risk < 100 and c.consumer_no not in recent)
    before = client.get(f"/screening/accounts/{no}").json()["anomaly_risk"]
    n0 = outcomes.summary()["overall"]["inspections"]
    r = client.post("/inspections/outcomes", params={
        "consumer_no": no.lower(), "result": "section 135", "assessed_amount_inr": 184000,
        "inspected_on": "2026-09-28", "notes": "Shunt across terminals; seal broken.",
        "recorded_by": "test"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["recorded"]["result"] == "THEFT_135"
    assert body["recorded"]["score_at_selection"] == before
    assert outcomes.summary()["overall"]["inspections"] == n0 + 1
    one = client.get(f"/screening/accounts/{no}").json()
    assert one["anomaly_risk"] == before
    assert one["inspection_history"][0]["result"] == "THEFT_135"
    assert one["inspection_history"][0]["assessed_amount_inr"] == 184000.0
    # It survives a fresh read of the store, and the index notices the change.
    assert any(o.consumer_no == no for o in outcomes.recorded())
    # The rules: an amount on a clear visit, an unknown result, an unknown consumer.
    assert client.post("/inspections/outcomes", params={
        "consumer_no": no, "result": "NO_FINDING", "assessed_amount_inr": 10}).status_code == 422
    assert client.post("/inspections/outcomes", params={
        "consumer_no": no, "result": "GUILTY"}).status_code == 422
    assert client.post("/inspections/outcomes", params={
        "consumer_no": "ZZ-1", "result": "NO_FINDING"}).status_code == 422


def test_the_plan_leaves_out_premises_inspected_recently_and_the_list_shows_them() -> None:
    client = TestClient(app)
    plan = client.get("/screening/inspection-plan").json()
    assert plan["selected"] == theft.INSPECTION_CAPACITY_PER_MONTH
    pilot = sum(1 for o in outcomes.HISTORY if o.method == "score-led" and o.result != "NOT_ACCESSIBLE")
    assert plan["already_inspected_excluded"] >= pilot
    recent = outcomes.inspected_recently()
    assert not any(s["consumer_no"] in recent for s in plan["sample"])
    assert plan["expected_hit_rate_from_register"] == outcomes.summary()["by_method"]["score-led"]["hit_rate"]
    # The list shows the last visit on each row. The rows at 100 were never
    # visited, so put a locked-premises visit on the first MS row and look.
    top = theft.RANKED[1].consumer_no
    assert top.startswith("MS-")
    assert client.post("/inspections/outcomes", params={
        "consumer_no": top, "result": "NOT_ACCESSIBLE", "notes": "Locked; revisit"}).status_code == 200
    rows = client.get("/screening/accounts", params={"min_risk": 91, "limit": 5}).json()["accounts"]
    assert rows[0]["consumer_no"] == "CM-5561093" and rows[0]["last_inspection"] is None
    assert rows[1]["consumer_no"] == top and rows[1]["last_inspection"]["result"] == "NOT_ACCESSIBLE"
    # A premises nobody could enter is still on the plan: it has to be revisited.
    assert top in {s["consumer_no"] for s in client.get("/screening/inspection-plan").json()["sample"]}
    assert client.get("/screening/accounts/CM-5561093").json()["inspection_history"] == []


def test_apply_needs_a_name_rescoring_moves_the_list_and_revert_restores_it() -> None:
    client = TestClient(app)
    base_bands = dict(theft.TOTALS["by_action"])
    base_order = [c.consumer_no for c in theft.RANKED[:50]]
    assert client.post("/inspections/calibration", params={"approved_by": " "}).status_code == 422
    r = client.post("/inspections/calibration", params={
        "approved_by": "Division head, Ganjam Rural", "note": "Q3 outcomes reviewed"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["applied"]["state"] == "applied"
    assert body["applied"]["approved_by"] == "Division head, Ganjam Rural"
    assert body["inspection_bands_after"] != body["inspection_bands_before"]
    assert body["planted_cases"] == {"CM-5561093": 100, "IN-7734021": 0}
    assert theft.WEIGHTS["peer_deviation"] < 1.0
    assert theft.RANKED[0].consumer_no == "CM-5561093" and theft.RANKED[-1].consumer_no == "IN-7734021"
    assert sum(theft.TOTALS["by_action"].values()) == theft.POPULATION
    assert client.get("/screening/accounts", params={"limit": 1}).json()["scoring_weights"] == theft.WEIGHTS
    assert client.get("/inspections/calibration").json()["applied"]["state"] == "applied"
    # Every row's score is what the weights say it is.
    c = next(c for c in theft.RANKED if "peer_deviation" in c.signal_scores and not c.suppressed_by)
    assert c.signal_scores["peer_deviation"] in (round(9.0 * theft.WEIGHTS["peer_deviation"], 1),
                                                 round(5.0 * theft.WEIGHTS["peer_deviation"], 1))
    # Revert puts everything back, order included.
    r = client.post("/inspections/calibration", params={"approved_by": "Division head", "revert": "true"})
    assert r.status_code == 200
    assert theft.WEIGHTS == {k: 1.0 for k in theft.BASE_WEIGHTS}
    assert dict(theft.TOTALS["by_action"]) == base_bands
    assert [c.consumer_no for c in theft.RANKED[:50]] == base_order
    assert client.get("/inspections/calibration").json()["applied"]["state"] == "none"


def test_the_routes_are_tools() -> None:
    spec = TestClient(app).get("/openapi.json").json()
    ids = {op["operationId"] for p in spec["paths"].values() for op in p.values() if "operationId" in op}
    assert {"getInspectionOutcomes", "recordInspectionOutcome",
            "getSignalCalibration", "applySignalCalibration"} <= ids
    out = TestClient(app).get("/inspections/outcomes", params={"division": "Ganjam Rural"}).json()
    assert out["filters_applied"]["division"] == "Ganjam Rural"
    assert out["quotable"] and "Score-led" in out["quotable"]
    assert TestClient(app).get("/inspections/outcomes", params={"method": "guess"}).status_code == 422


def test_a_referral_is_the_one_write_that_touches_a_person() -> None:
    import discom_referrals as referrals

    client = TestClient(app)
    r = client.post("/inspections/referrals", params={
        "consumer_no": "cm-5561093", "action": "inspect_urgent",
        "grounds": "Three tamper events with no work order; cold rooms running at the 25 Aug survey; "
                   "receipt and photograph edited per Forensic AI.",
        "referred_by": "Theft/Anomaly agent", "exchange_ref": "EX-1", "action_requested": "INSPECT_URGENT"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["referral"]["action"] == "INSPECT_URGENT" and body["came_down_from"] is None
    assert body["referral"]["division"] == "Ganjam Rural"
    assert "never a finding" in body["note"]
    down = client.post("/inspections/referrals", params={
        "consumer_no": "IN-7734021", "action": "NO_ACTION", "action_requested": "INSPECT_ROUTINE",
        "grounds": "Approved load surrender LS/2025/1188 explains the drop.", "exchange_ref": "EX-2"}).json()
    assert down["came_down_from"] == "INSPECT_ROUTINE" and down["referral"]["action"] == "NO_ACTION"
    queue = client.get("/inspections/referrals", params={"division": "Ganjam Rural"}).json()
    assert queue["matched"] == 2 and queue["referrals"][0]["consumer_no"] == "IN-7734021"
    assert queue["ladder"] == referrals.LADDER
    for bad in ({"consumer_no": "ZZ-1", "action": "MONITOR", "grounds": "x"},
                {"consumer_no": "CM-5561093", "action": "ARREST", "grounds": "x"},
                {"consumer_no": "CM-5561093", "action": "MONITOR", "grounds": " "}):
        assert client.post("/inspections/referrals", params=bad).status_code == 422


def test_the_advocate_is_blind_read_only_and_inside_the_theft_agents_tools() -> None:
    import re
    sys.path.insert(0, str(ROOT / "seeds"))
    import discom as seed

    agents = {a[0]: a for a in seed.AGENTS}
    theft, advocate = agents["theft"], agents["advocate"]
    assert set(advocate[4]) <= set(theft[4])
    methods = {t["name"]: t["method"] for t in seed.TOOLS}
    assert all(methods[n] == "GET" for n in advocate[4])
    assert "referForInspection" in theft[4] and methods["referForInspection"] == "POST"
    gated = seed.ADVOCATE["theft"]["gated_tools"]["referForInspection"]
    import discom_referrals as referrals
    assert gated["ladder"] == referrals.LADDER
    skill = (ROOT / "skills" / "theft-advocate.md").read_text()
    declared = re.findall(r"^\s+-\s+(\S+)\s*$", skill.split("---")[1], re.MULTILINE)
    assert set(declared) == set(advocate[4])
    assert "not the recommendation" in advocate[5] or "not the recommendation" in skill.lower() or "do not see the recommendation" in skill
    assert '"objections"' in advocate[5]


def test_three_kinds_of_referral_each_with_its_ladder_and_the_objection_kinds() -> None:
    import discom_referrals as referrals
    import discom_td as td

    client = TestClient(app)
    acct = td.RANKED[0].consumer_no
    v = client.post("/restoration/referrals", params={
        "consumer_no": acct, "action": "VERIFY_ROUTINE", "action_requested": "VERIFY_URGENT",
        "grounds": "Consumption after disconnection with no order.", "exchange_ref": "EX-9",
        "objection_kinds": "documented_reason, payments, nonsense"})
    assert v.status_code == 200, v.text
    assert v.json()["referral"]["kind"] == "verification" and v.json()["came_down_from"] == "VERIFY_URGENT"
    assert v.json()["referral"]["objection_kinds"] == ["documented_reason", "payments"]
    r = client.post("/td/actions", params={
        "consumer_no": acct, "action": "NOTICE", "grounds": "Dues outstanding; notice not yet served."})
    assert r.status_code == 200 and r.json()["referral"]["kind"] == "recovery"
    assert client.get("/restoration/referrals").json()["ladder"] == referrals.KINDS["verification"]["ladder"]
    assert client.get("/td/actions").json()["matched"] == 1
    # A kind's ladder is its own: an inspection action is refused on a recovery step.
    assert client.post("/td/actions", params={"consumer_no": acct, "action": "INSPECT_URGENT", "grounds": "x"}).status_code == 422
    # A consumer the theft screening knows is not a TD account, and the other way round.
    assert client.post("/td/actions", params={"consumer_no": "CM-5561093", "action": "NOTICE", "grounds": "x"}).status_code == 422
    # The inspection queue does not show the other kinds.
    assert all(x["kind"] == "inspection" for x in client.get("/inspections/referrals").json()["referrals"])


def test_the_other_side_is_scored_by_what_the_visits_found() -> None:
    s = outcomes.summary()["the_other_side"]
    assert s["from_referral_review"] > 100 and s["released_as_asked"]["inspections"] > 0
    kinds = s["by_objection_kind"]
    # A documented reason that stood was right nearly every time; statistical objections far less.
    assert kinds["documented_reason"]["objection_right_rate"] > 0.85
    assert kinds["statistical"]["objection_right_rate"] < kinds["documented_reason"]["objection_right_rate"]
    ladder = outcomes.ladder_proposal()["by_objection_kind"]
    assert ladder["documented_reason"]["proposed_steps"] == 2
    assert all(v["steps_now"] == 1 for v in ladder.values())
    assert "ladder" in TestClient(app).get("/inspections/calibration").json()
    # An outcome recorded after a referral with an exchange carries that exchange.
    client = TestClient(app)
    no = next(c.consumer_no for c in theft.RANKED
              if c.consumer_no.startswith("MS-") and c.anomaly_risk < 100
              and c.consumer_no not in outcomes.inspected_recently())
    client.post("/inspections/referrals", params={
        "consumer_no": no, "action": "METER_TEST", "action_requested": "INSPECT_ROUTINE",
        "grounds": "x", "exchange_ref": "EX-77", "objection_kinds": "meter_fault"})
    rec = client.post("/inspections/outcomes", params={"consumer_no": no, "result": "METER_FAULT"}).json()
    assert rec["recorded"]["review"]["exchange_ref"] == "EX-77"
    assert rec["recorded"]["review"]["objections_stood"] == ["meter_fault"]
    assert outcomes.summary()["the_other_side"]["from_the_advocate"] >= 1


def test_the_counter_case_load_register_reflects_its_surrender() -> None:
    import discom_data as data
    assert data.CONSUMERS["IN-7734021"]["sanctioned_load_kw"] == 100.0
    assert theft.BY_NO["IN-7734021"].anomaly_risk == 0 and theft.BY_NO["IN-7734021"].risk_before_suppression == 22
