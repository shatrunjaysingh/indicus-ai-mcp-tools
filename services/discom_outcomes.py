"""Inspection outcomes: the register that closes the loop.

A screening score is a claim about what an inspector will find. This module
holds what they did find — every vigilance inspection, what the consumer
scored when it was selected, which signals put it on the list, and the
result at the premises — so that two things become possible that a scoring
run alone never offers:

* a **hit rate** the utility can quote from its own records, by selection
  method, by band, by division and by quarter; and
* a **calibration** of the signal weights from the outcomes: which signals
  earned their weight at the premises and which did not.

The calibration is a proposal. It is applied only when a named person
approves it (`apply`), it moves no weight by more than a quarter, it never
lets statistical comparison (peer deviation) gain weight, and it does not
touch the documented-reason suppression, which is a rule about evidence and
not a weight to be tuned. A small number of inspections leaves a weight
alone: a recalibration from forty visits is noise with a decimal point.

The history is the three quarters `discom_theft.INSPECTION_HISTORY` already
quotes — 1,800 and 1,750 route-based inspections in Q1 and Q2 2026, the
400-visit score-led pilot in Q3 — generated here visit by visit so the
quarter totals, the booked counts and the assessed values match those
figures exactly. Outcomes recorded through the API (an agent told what the
visit found) are kept under SAMPLE_STATE_DIR and survive a restart.
"""

from __future__ import annotations

import json
import os
import random
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import discom_referrals as referrals
import discom_theft as theft

SEED = 20260920

RESULTS = {
    "THEFT_135": "Theft confirmed at the premises; assessment under section 135",
    "UNAUTHORISED_USE_126": "Unauthorised use (excess or wrong-category load); assessment under section 126",
    "METER_FAULT": "Meter defective, no interference; meter replaced, bill revised",
    "NO_FINDING": "Connection and meter in order",
    "NOT_ACCESSIBLE": "Premises locked or access refused; revisit required",
}
BOOKED = {"THEFT_135", "UNAUTHORISED_USE_126"}
METHODS = ("random", "score-led")
SIGNALS = list(theft.BASE_WEIGHTS)

# How much more often a visit books a case when each signal was present, in
# the generated history. Physical and metering evidence earns its place; peer
# deviation does not — which is what the calibration is there to find out.
_PROPENSITY = {
    "bypass_indicator": 3.6,
    "repeated_tampering": 3.0,
    "excess_load": 1.6,
    "sudden_drop": 1.6,
    "load_inconsistency": 1.5,
    "night_day": 1.2,
    "peer_deviation": 0.8,
}
# The score-led pilot drew from both inspection bands, so the register can
# say whether urgent books more often than routine.
PILOT_URGENT_SHARE = 0.30
# A signal needs to have been present on this many inspected premises before
# the calibration moves its weight at all, and on this many before it is
# allowed the full movement.
MIN_FIRED_TO_MOVE = 40

#: The referral review of the score-led pilot: how often each kind of
#: objection was raised, and how often it stood when the visit then found
#: nothing (the objection was right) and when it booked a case (it was wrong).
_REVIEW_RAISED = {
    "documented_reason": 0.22, "prior_check": 0.10, "payments": 0.45, "meter_fault": 0.18,
    "document": 0.12, "area_loss": 0.15, "statistical": 0.40,
}
_STOOD_WHEN_RIGHT = {  # P(objection stood | the visit found nothing or a meter fault)
    "documented_reason": 0.85, "prior_check": 0.70, "payments": 0.55, "meter_fault": 0.65,
    "document": 0.50, "area_loss": 0.60, "statistical": 0.60,
}
_STOOD_WHEN_WRONG = {  # P(objection stood | the visit booked a case)
    "documented_reason": 0.08, "prior_check": 0.25, "payments": 0.45, "meter_fault": 0.30,
    "document": 0.35, "area_loss": 0.55, "statistical": 0.55,
}
REVIEW_SHARE = 0.55
MIN_STOOD_FOR_LADDER = 20
FIRED_FOR_FULL_EFFECT = 150
MAX_MOVE = 0.25
RECENT_MONTHS = 6


@dataclass
class InspectionOutcome:
    outcome_id: str
    consumer_no: str
    division: str
    category: str
    inspected_on: str                 # ISO date
    method: str                       # random | score-led
    period: str                       # e.g. 2026-Q3
    score_at_selection: int | None
    band_at_selection: str | None
    signals_at_selection: list[str]   # signal keys, as in signal_scores
    result: str                       # one of RESULTS
    assessed_amount_inr: float
    notes: str
    source: str                       # generated | recorded
    recorded_by: str | None = None
    #: The other side, where it was put before the referral: the exchange
    #: reference, the action asked and entered, and the kinds of objection
    #: that stood. The Q3 pilot's referral reviews are generated with it.
    review: dict | None = None

    @property
    def booked(self) -> bool:
        return self.result in BOOKED


def _band(score: int) -> str:
    if score >= 91:
        return "INSPECT_URGENT"
    if score >= 70:
        return "INSPECT_ROUTINE"
    if score >= 45:
        return "METER_TEST"
    if score >= 25:
        return "MONITOR"
    return "NO_ACTION"


def _quarter_days(period: str) -> tuple[date, int]:
    year, q = period.split("-Q")
    start = date(int(year), 3 * (int(q) - 1) + 1, 1)
    end = date(int(year) + (q == "4"), 1 if q == "4" else start.month + 3, 1)
    return start, (end - start).days


def _route_based_consumer(rng: random.Random, i: int) -> tuple[str, str, str, list[str]]:
    """A premises an inspector reached on a route, with whichever signals its
    record happened to carry. Drawn with the base population's own rates
    (discom_theft._generate), simplified: about one in nine is anomalous."""
    anomalous = rng.random() < 0.11
    fired: list[str] = []
    if anomalous:
        if rng.random() < 0.88:
            fired.append("sudden_drop")
        if rng.random() < 0.80:
            fired.append("load_inconsistency")
        if rng.random() < 0.62:
            fired.append("night_day")
        if rng.random() < 0.55:
            fired.append("peer_deviation")
        if rng.random() < 0.38:
            fired.append("repeated_tampering")
        if rng.random() < 0.06:
            fired.append("bypass_indicator")
    else:
        if rng.random() < 0.045:
            fired.append("repeated_tampering")
        if rng.random() < 0.10:
            fired.append("peer_deviation")
    if rng.random() < 0.08:
        fired.append("excess_load")
    division = rng.choices(theft.DIVISIONS, weights=[0.40, 0.32, 0.28])[0]
    category = rng.choices(list(theft.CATEGORIES), weights=list(theft.CATEGORIES.values()))[0]
    return f"MS-{200000 + i}", division, category, fired


def _assign_results(rng: random.Random, rows: list[dict], booked_n: int,
                    assessed_total: float) -> None:
    """Pick exactly `booked_n` of `rows` to have booked a case, weighted by
    the signals present, and split the rest between the other results."""
    weights = [_prod(_PROPENSITY[k] for k in r["signals"]) for r in rows]
    order = sorted(range(len(rows)), key=lambda i: -(weights[i] * rng.random() ** 0.35))
    booked = set(order[:booked_n])
    amounts: list[tuple[int, float]] = []
    for i, r in enumerate(rows):
        if i in booked:
            lean_126 = "excess_load" in r["signals"] and rng.random() < 0.7
            r["result"] = "UNAUTHORISED_USE_126" if lean_126 or rng.random() < 0.18 else "THEFT_135"
            amt = rng.lognormvariate(11.4, 0.55) if r["result"] == "THEFT_135" else rng.lognormvariate(10.3, 0.5)
            amounts.append((i, amt))
        else:
            r["result"] = rng.choices(
                ["NO_FINDING", "METER_FAULT", "NOT_ACCESSIBLE"], weights=[0.70, 0.19, 0.11])[0]
            r["assessed"] = 0.0
    scale = assessed_total / max(1.0, sum(a for _, a in amounts))
    for i, amt in amounts:
        rows[i]["assessed"] = round(amt * scale, -2)
    # Rounding leaves a few hundred rupees either way; put it on the largest.
    if amounts:
        gap = round(assessed_total - sum(rows[i]["assessed"] for i, _ in amounts), 2)
        big = max(amounts, key=lambda t: t[1])[0]
        rows[big]["assessed"] = round(rows[big]["assessed"] + gap, 2)


def _prod(xs) -> float:
    out = 1.0
    for x in xs:
        out *= x
    return out


def _generate() -> list[InspectionOutcome]:
    rng = random.Random(SEED)
    out: list[InspectionOutcome] = []
    # Score-led visits are drawn from the current ranked list — real consumers
    # the agent can look up — from the lower urgent band (91-99) and the
    # routine band, leaving the rows at 100 for the screening to lead to. The
    # planted cases are never inspected.
    planted = {c.consumer_no for c in theft.RANKED if not c.consumer_no.startswith("MS-")}
    urgent_pool = [c for c in theft.RANKED
                   if 91 <= c.anomaly_risk <= 99 and c.consumer_no not in planted]
    routine_pool = [c for c in theft.RANKED
                    if 70 <= c.anomaly_risk <= 90 and c.consumer_no not in planted]
    n = 0
    for h in theft.INSPECTION_HISTORY:
        start, days = _quarter_days(h["period"])
        method = "random" if h["method"] == "random" else "score-led"
        rows: list[dict] = []
        if method == "random":
            for _ in range(h["inspections"]):
                no, div, cat, fired = _route_based_consumer(rng, n)
                rows.append({"no": no, "division": div, "category": cat, "signals": fired,
                             "score": None, "band": None})
                n += 1
        else:
            n_urgent = round(h["inspections"] * PILOT_URGENT_SHARE)
            picked = (rng.sample(urgent_pool, n_urgent)
                      + rng.sample(routine_pool, h["inspections"] - n_urgent))
            for c in picked:
                rows.append({"no": c.consumer_no, "division": c.division, "category": c.category,
                             "signals": list(c.signal_scores), "score": c.anomaly_risk,
                             "band": c.recommended})
        _assign_results(rng, rows, h["theft_or_unauthorised_found"], h["assessed_value"])
        for r in rows:
            when = start + timedelta(days=rng.randrange(days))
            review = None
            if method == "score-led" and rng.random() < REVIEW_SHARE:
                booked = r["result"] in BOOKED
                raised = [k for k, p in _REVIEW_RAISED.items() if rng.random() < p]
                stood = [k for k in raised
                         if rng.random() < (_STOOD_WHEN_WRONG if booked else _STOOD_WHEN_RIGHT)[k]]
                ladder = referrals.KINDS["inspection"]["ladder"]
                idx = ladder.index(r["band"]) if r["band"] in ladder else 1
                review = {
                    "exchange_ref": f"REVIEW-{h['period']}-{len(out) + 1:04d}",
                    "source": "referral review (vigilance officer)",
                    "objections_raised": raised,
                    "objections_stood": stood,
                    "action_requested": r["band"],
                    "action_released": ladder[min(idx + len(stood), len(ladder) - 1)],
                }
            out.append(InspectionOutcome(
                outcome_id=f"INS-{when.strftime('%y%m')}-{len(out) + 1:05d}",
                consumer_no=r["no"], division=r["division"], category=r["category"],
                inspected_on=when.isoformat(), method=method, period=h["period"],
                score_at_selection=r["score"], band_at_selection=r["band"],
                signals_at_selection=r["signals"], result=r["result"],
                assessed_amount_inr=r["assessed"], notes="", source="generated",
                review=review,
            ))
    out.sort(key=lambda o: o.inspected_on)
    return out


HISTORY: list[InspectionOutcome] = _generate()


# --- what was recorded through the API, and the applied calibration -------------


def _store_path() -> Path:
    base = Path(os.environ.get("SAMPLE_STATE_DIR",
                               Path(__file__).resolve().parent.parent / "state"))
    return base / "discom-outcomes.json"


def _read_store() -> dict:
    path = _store_path()
    if not path.exists():
        return {"recorded": [], "calibration": None}
    try:
        blob = json.loads(path.read_text())
        return {"recorded": blob.get("recorded", []), "calibration": blob.get("calibration")}
    except (json.JSONDecodeError, OSError):
        return {"recorded": [], "calibration": None}


def _write_store(blob: dict) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(blob, indent=1))


def recorded() -> list[InspectionOutcome]:
    return [InspectionOutcome(**r) for r in _read_store()["recorded"]]


def rows() -> list[InspectionOutcome]:
    return HISTORY + recorded()


_INDEX: dict = {"stamp": None, "by_consumer": {}}


def _by_consumer() -> dict[str, list[InspectionOutcome]]:
    path = _store_path()
    stamp = path.stat().st_mtime_ns if path.exists() else 0
    if _INDEX["stamp"] != stamp:
        by: dict[str, list[InspectionOutcome]] = defaultdict(list)
        for o in rows():
            by[o.consumer_no].append(o)
        _INDEX.update(stamp=stamp, by_consumer=dict(by))
    return _INDEX["by_consumer"]


def for_consumer(consumer_no: str) -> list[dict]:
    """Every inspection on one consumer's record, latest first."""
    hits = sorted(_by_consumer().get(consumer_no.upper(), []),
                  key=lambda o: o.inspected_on, reverse=True)
    return [
        {"inspected_on": o.inspected_on, "method": o.method, "result": o.result,
         "result_meaning": RESULTS[o.result], "assessed_amount_inr": o.assessed_amount_inr,
         "score_at_selection": o.score_at_selection, "notes": o.notes}
        for o in hits
    ]


def inspected_recently(as_of: date | None = None, months: int = RECENT_MONTHS) -> set[str]:
    """Consumers inspected (and reached) in the last `months`; the plan leaves them out."""
    cutoff = ((as_of or _today()) - timedelta(days=30 * months)).isoformat()
    return {o.consumer_no for o in rows()
            if o.inspected_on >= cutoff and o.result != "NOT_ACCESSIBLE"}


def _today() -> date:
    # The demo data's own present: the last inspected month in the history,
    # so "recent" means the same thing on every day the demo is given.
    return date.fromisoformat(HISTORY[-1].inspected_on)


def record(consumer_no: str, result: str, assessed_amount_inr: float = 0.0,
           inspected_on: str | None = None, notes: str = "",
           method: str = "score-led", recorded_by: str | None = None) -> dict:
    """Record what an inspection found. Returns the record and the hit rate it
    now contributes to. Raises ValueError on a result or consumer we do not know."""
    key = result.strip().upper().replace(" ", "_").replace("-", "_")
    aliases = {"THEFT": "THEFT_135", "135": "THEFT_135", "SECTION_135": "THEFT_135",
               "126": "UNAUTHORISED_USE_126", "SECTION_126": "UNAUTHORISED_USE_126",
               "UNAUTHORISED_USE": "UNAUTHORISED_USE_126", "UNAUTHORIZED_USE": "UNAUTHORISED_USE_126",
               "UNAUTHORIZED_USE_126": "UNAUTHORISED_USE_126",
               "NOTHING_FOUND": "NO_FINDING", "CLEAR": "NO_FINDING", "IN_ORDER": "NO_FINDING",
               "LOCKED": "NOT_ACCESSIBLE", "NO_ACCESS": "NOT_ACCESSIBLE"}
    key = aliases.get(key, key)
    if key not in RESULTS:
        raise ValueError(f"result must be one of {', '.join(RESULTS)}; got {result!r}")
    if method not in METHODS:
        raise ValueError(f"method must be one of {', '.join(METHODS)}; got {method!r}")
    no = consumer_no.strip().upper()
    c = theft.BY_NO.get(no)
    if c is None:
        raise ValueError(f"No screened consumer {no}; the register takes consumers the screening knows.")
    if key not in BOOKED and assessed_amount_inr:
        raise ValueError("An assessed amount goes with a booked case (THEFT_135 or UNAUTHORISED_USE_126).")
    when = date.fromisoformat(inspected_on) if inspected_on else _today()
    store = _read_store()
    ref = referrals.latest_for(no, "inspection")
    review = None
    if ref and ref.get("exchange_ref"):
        review = {
            "exchange_ref": ref["exchange_ref"], "source": "the Advocate (platform exchange)",
            "referral_id": ref["referral_id"],
            "objections_raised": None, "objections_stood": list(ref.get("objection_kinds") or []),
            "action_requested": ref["action_requested"], "action_released": ref["action"],
        }
    outcome = InspectionOutcome(
        outcome_id=f"INS-{when.strftime('%y%m')}-R{len(store['recorded']) + 1:04d}",
        consumer_no=no, division=c.division, category=c.category,
        inspected_on=when.isoformat(), method=method,
        period=f"{when.year}-Q{(when.month - 1) // 3 + 1}",
        score_at_selection=c.anomaly_risk, band_at_selection=c.recommended,
        signals_at_selection=list(c.signal_scores), result=key,
        assessed_amount_inr=round(float(assessed_amount_inr or 0.0), 2),
        notes=notes.strip(), source="recorded", recorded_by=recorded_by, review=review,
    )
    store["recorded"].append(asdict(outcome))
    _write_store(store)
    s = summary(division=c.division)
    return {
        "recorded": asdict(outcome),
        "result_meaning": RESULTS[key],
        "division_hit_rate_now": s["by_method"].get(method, {}).get("hit_rate"),
        "register": {"inspections": len(rows()), "recorded_through_api": len(store["recorded"])},
        "note": ("The record is what the inspecting officer reported. It changes the hit rate "
                 "and feeds the next calibration proposal; it does not change any score until "
                 "a calibration is approved."),
    }


# --- the hit rate --------------------------------------------------------------


def _rate(booked: int, n: int) -> float | None:
    return round(booked / n, 3) if n else None


def _block(items: list[InspectionOutcome]) -> dict:
    n = len(items)
    booked = sum(1 for o in items if o.booked)
    assessed = round(sum(o.assessed_amount_inr for o in items), 2)
    return {
        "inspections": n,
        "booked": booked,
        "hit_rate": _rate(booked, n),
        "assessed_inr": assessed,
        "assessed_per_inspection_inr": round(assessed / n, 2) if n else None,
        "results": dict(Counter(o.result for o in items)),
    }


def summary(division: str | None = None, method: str | None = None,
            since: str | None = None) -> dict:
    items = rows()
    if division:
        items = [o for o in items if o.division.lower() == division.lower()]
    if method:
        items = [o for o in items if o.method == method]
    if since:
        items = [o for o in items if o.inspected_on >= since]
    by_method = {m: _block([o for o in items if o.method == m]) for m in METHODS}
    by_band = {b: _block([o for o in items if o.band_at_selection == b])
               for b in ("INSPECT_URGENT", "INSPECT_ROUTINE", "METER_TEST")
               if any(o.band_at_selection == b for o in items)}
    rnd, led = by_method["random"], by_method["score-led"]
    quotable = None
    if rnd["inspections"] and led["inspections"]:
        quotable = (
            f"Score-led inspections booked a case in {led['hit_rate'] * 100:.1f}% of visits "
            f"against {rnd['hit_rate'] * 100:.1f}% for route-based ones, and assessed "
            f"₹{led['assessed_per_inspection_inr']:,.0f} per visit against "
            f"₹{rnd['assessed_per_inspection_inr']:,.0f}."
        )
    recent = sorted((o for o in items if o.source == "recorded"),
                    key=lambda o: o.inspected_on, reverse=True)[:10]
    return {
        "filters_applied": {"division": division or "all", "method": method or "all",
                            "since": since or "all"},
        "overall": _block(items),
        "by_method": by_method,
        "by_band_at_selection": by_band,
        "by_division": {d: _block([o for o in items if o.division == d])
                        for d in theft.DIVISIONS if any(o.division == d for o in items)},
        "by_quarter": {p: _block([o for o in items if o.period == p])
                       for p in sorted({o.period for o in items})},
        "by_signal": _by_signal(items),
        "the_other_side": _other_side(items),
        "recorded_through_api": len([o for o in items if o.source == "recorded"]),
        "recent_recorded": [asdict(o) for o in recent],
        "quotable": quotable,
        "how_to_read": (
            "A visit is booked when it found theft (section 135) or unauthorised use (section "
            "126). The hit rate counts every visit, including premises that could not be "
            "accessed, because each one cost the same. by_band_at_selection shows whether "
            "the score discriminates: urgent should book more often than routine. by_signal "
            "is the evidence for getSignalCalibration, not a judgement on any consumer."
        ),
    }


def _other_side(items: list[InspectionOutcome]) -> dict:
    """What the visits said about the objections that stood before them.

    An objection that stood and the visit then found nothing was right; one
    that stood and the visit booked a case was wrong. Both are counted per
    kind, and the referrals the other side brought down are compared with
    the ones it released."""
    reviewed = [o for o in items if o.review]
    by_kind: dict[str, dict] = {}
    for k in referrals.OBJECTION_KINDS:
        stood = [o for o in reviewed if k in (o.review.get("objections_stood") or [])]
        if not stood:
            continue
        wrong = sum(1 for o in stood if o.booked)
        reached = [o for o in stood if o.result != "NOT_ACCESSIBLE"]
        right = sum(1 for o in reached if not o.booked)
        by_kind[k] = {
            "stood": len(stood),
            "visit_found_nothing": right,
            "visit_booked_a_case": wrong,
            "objection_right_rate": _rate(right, len(reached)),
            "objection_wrong_rate": _rate(wrong, len(reached)),
        }
    down = [o for o in reviewed if o.review.get("action_released") != o.review.get("action_requested")]
    same = [o for o in reviewed if o.review.get("action_released") == o.review.get("action_requested")]
    return {
        "visits_with_the_other_side_on_record": len(reviewed),
        "from_the_advocate": sum(1 for o in reviewed if "Advocate" in str(o.review.get("source", ""))),
        "from_referral_review": sum(1 for o in reviewed if "review" in str(o.review.get("source", ""))),
        "released_as_asked": _block(same),
        "brought_down_and_still_visited": _block(down),
        "by_objection_kind": by_kind,
        "how_to_read": (
            "A visit that went ahead after an objection stood is the test of that objection: "
            "nothing found means the objection was right, a case booked means it was wrong. "
            "The pilot's reviews were a vigilance officer's, recorded at referral; outcomes "
            "recorded now carry the Advocate's exchange from the referral. by_objection_kind "
            "is the evidence for the ladder proposal in getSignalCalibration."
        ),
    }


def ladder_proposal(items: list[InspectionOutcome] | None = None) -> dict:
    """How many steps each kind of objection should move an action, from what
    the visits found: two for a kind that is usually right, one as now, none
    for a kind that is usually wrong. A proposal; the platform moves one step
    per objection until a ladder is approved."""
    side = _other_side(rows() if items is None else items)
    out = {}
    for k, v in side["by_objection_kind"].items():
        n, right = v["stood"], v["objection_right_rate"]
        if n < MIN_STOOD_FOR_LADDER or right is None:
            steps, grade, why = 1, "insufficient", f"stood on {n} visits; fewer than {MIN_STOOD_FOR_LADDER}"
        elif right >= 0.75:
            steps, grade, why = 2, "strong" if n >= 60 else "indicative", f"right {right * 100:.0f}% of the time on {n} visits"
        elif right >= 0.45:
            steps, grade, why = 1, "strong" if n >= 60 else "indicative", f"right {right * 100:.0f}% of the time on {n} visits"
        else:
            steps, grade, why = 0, "strong" if n >= 60 else "indicative", (
                f"right only {right * 100:.0f}% of the time on {n} visits; an objection of this kind should not move the action")
        out[k] = {"steps_now": 1, "proposed_steps": steps, "evidence": grade, "why": why, **v}
    return {
        "by_objection_kind": out,
        "basis": f"{side['visits_with_the_other_side_on_record']} visits with the other side on record",
        "note": (
            "The platform brings an action down one step per objection the referee did not find "
            "rebutted. These are the steps the outcomes propose per kind of objection. Applying "
            "them is a decision for a named person and a change to the pack's ladder rules; "
            "nothing here applies itself."
        ),
    }


def _by_signal(items: list[InspectionOutcome]) -> dict:
    out = {}
    for k in SIGNALS:
        fired = [o for o in items if k in o.signals_at_selection]
        not_fired = [o for o in items if k not in o.signals_at_selection]
        others = [o for o in not_fired if o.signals_at_selection]
        out[k] = {
            "inspected_with_signal": len(fired),
            "booked_with_signal": sum(o.booked for o in fired),
            "hit_rate_with_signal": _rate(sum(o.booked for o in fired), len(fired)),
            "hit_rate_other_signalled_premises": _rate(sum(o.booked for o in others), len(others)),
            "hit_rate_no_signal_at_all": _rate(sum(o.booked for o in not_fired if not o.signals_at_selection),
                                               len(not_fired) - len(others)),
            "lift": _stratified_lift(items, k),
        }
    return out


def _stratified_lift(items: list[InspectionOutcome], k: str) -> float | None:
    """The booked rate when the signal was present, against the booked rate
    across every inspected premises that carried any signal, inside each
    selection method and combined by how often the signal was present.

    1.0 means the signal booked no more often than the average signalled
    premises; 2.0 twice as often. Two choices keep it honest: the comparison
    is with other *signalled* premises, not with the quiet majority a route
    inspection visits (against which every signal looks miraculous); and it
    is computed within each method, so a signal is not credited for merely
    being on a score-led list."""
    num = den = 0.0
    for m in METHODS:
        sub = [o for o in items if o.method == m and o.signals_at_selection]
        fired = [o for o in sub if k in o.signals_at_selection]
        if len(fired) < 10 or len(sub) - len(fired) < 10:
            continue
        rf = sum(o.booked for o in fired) / len(fired)
        ra = sum(o.booked for o in sub) / len(sub)
        if ra <= 0:
            continue
        num += (rf / ra) * len(fired)
        den += len(fired)
    return round(num / den, 2) if den else None


# --- calibration ---------------------------------------------------------------


def proposal(items: list[InspectionOutcome] | None = None) -> dict:
    """Proposed weight multipliers from the outcomes, with the evidence for each.

    A signal's lift (its booked rate against the booked rate of all
    signalled premises, see _stratified_lift) relative to the average lift
    across signals moves its weight halfway towards that ratio, shrunk by
    how many inspections it was present on, never by more than MAX_MOVE
    either way. The multipliers are then scaled so the total weight in play
    on the ranked list is unchanged: a calibration moves weight between
    signals, it does not inflate or deflate every score. Peer deviation can
    only go down. Anything present on fewer than MIN_FIRED_TO_MOVE
    inspected premises is left where it is.
    """
    items = rows() if items is None else items
    sig = _by_signal(items)
    lifts = {k: v["lift"] for k, v in sig.items() if v["lift"] is not None}
    if not lifts:
        return {"multipliers": {k: 1.0 for k in SIGNALS}, "signals": {}, "basis": "no outcomes"}
    present = sum(sig[k]["inspected_with_signal"] for k in lifts)
    mean_lift = sum(lifts[k] * sig[k]["inspected_with_signal"] for k in lifts) / present
    in_play = Counter(k for c in theft.RANKED for k in c.signal_scores)

    def clamp(k: str, m: float) -> float:
        m = max(1.0 - MAX_MOVE, min(1.0 + MAX_MOVE, m))
        return min(1.0, m) if k == "peer_deviation" else m

    signals, mult, grades, whys = {}, {}, {}, {}
    for k in SIGNALS:
        n = sig[k]["inspected_with_signal"]
        lift = sig[k]["lift"]
        if lift is None or n < MIN_FIRED_TO_MOVE:
            mult[k], grades[k] = 1.0, "insufficient"
            whys[k] = f"present on {n} inspected premises; fewer than {MIN_FIRED_TO_MOVE}, so the weight stays"
            continue
        shrink = min(1.0, n / FIRED_FOR_FULL_EFFECT)
        mult[k] = clamp(k, 1.0 + 0.5 * shrink * (lift / mean_lift - 1.0))
        grades[k] = "strong" if n >= FIRED_FOR_FULL_EFFECT else "indicative"
        whys[k] = (f"booked {lift:.2f}x as often as the average signalled premises, against "
                   f"{mean_lift:.2f}x for the average signal, on {n} inspected premises")
        if k == "peer_deviation" and lift > mean_lift:
            whys[k] += "; statistical comparison is never allowed to gain weight"
    # Keep the total weight in play constant across the ranked list.
    movable = [k for k in SIGNALS if grades[k] != "insufficient"]
    if movable:
        was = sum(in_play[k] * theft.BASE_WEIGHTS[k] for k in movable)
        now = sum(in_play[k] * theft.BASE_WEIGHTS[k] * mult[k] for k in movable)
        if now > 0:
            for k in movable:
                mult[k] = clamp(k, mult[k] * was / now)
    for k in SIGNALS:
        base = theft.BASE_WEIGHTS[k]
        m = round(mult[k], 2)
        mult[k] = m
        grade, why = grades[k], whys[k]
        signals[k] = {
            "current_weight": round(base * theft.WEIGHTS.get(k, 1.0), 1),
            "base_weight": base,
            "proposed_multiplier": m,
            "proposed_weight": round(base * m, 1),
            "evidence": grade,
            "why": why,
            **{kk: vv for kk, vv in sig[k].items()},
        }
    return {"multipliers": mult, "signals": signals, "mean_lift": round(mean_lift, 2),
            "basis": f"{len(items)} inspections"}


def _effect(multipliers: dict[str, float]) -> dict:
    """What applying `multipliers` would do to the ranked list, without applying it."""
    before = {c.consumer_no: (c.anomaly_risk, c.recommended) for c in theft.RANKED}
    after = theft.preview(multipliers)
    moves = Counter()
    into_inspect = out_of_inspect = 0
    for no, (_s0, b0) in before.items():
        b1 = after[no][1]
        if b0 != b1:
            moves[f"{b0} -> {b1}"] += 1
            if b1.startswith("INSPECT") and not b0.startswith("INSPECT"):
                into_inspect += 1
            if b0.startswith("INSPECT") and not b1.startswith("INSPECT"):
                out_of_inspect += 1
    bands_after = Counter(b for _, b in after.values())
    return {
        "rows_rescored": len(after),
        "rows_changing_band": sum(moves.values()),
        "moving_into_inspection_bands": into_inspect,
        "moving_out_of_inspection_bands": out_of_inspect,
        "band_moves": dict(moves.most_common()),
        "inspection_bands_after": {b: bands_after.get(b, 0)
                                   for b in ("INSPECT_URGENT", "INSPECT_ROUTINE")},
        "planted_cases": {no: {"before": before[no][0], "after": after[no][0]}
                          for no in before if not no.startswith("MS-")},
    }


def calibration() -> dict:
    p = proposal()
    cal = _read_store()["calibration"]
    return {
        "applied": cal or {"state": "none", "note": "Scores use the base weights."},
        "proposal": p,
        "effect_if_applied": _effect(p["multipliers"]),
        "ladder": ladder_proposal(),
        "rules": [
            f"No weight moves by more than {int(MAX_MOVE * 100)}% in one calibration.",
            "Peer deviation (statistical comparison) can lose weight but never gain it.",
            (f"A signal present on fewer than {MIN_FIRED_TO_MOVE} inspected premises is left alone; "
             f"full movement needs {FIRED_FOR_FULL_EFFECT}."),
            "Documented-reason suppression is not a weight and is not calibrated.",
            ("Lift is computed within each selection method and combined, so a signal is not "
             "credited for merely being on a score-led list."),
            "Nothing is applied without a named approver (applySignalCalibration).",
        ],
        "how_to_read": (
            "This is a proposal from the outcome register, not a change. Read `signals` for "
            "what each signal earned at the premises and `effect_if_applied` for what would "
            "move. A utility applies it by a decision, records who took it, and the next "
            "quarter's outcomes test it."
        ),
    }


def apply(approved_by: str, note: str = "", revert: bool = False) -> dict:
    who = approved_by.strip()
    if not who:
        raise ValueError("approved_by is required: a calibration is applied by a named person.")
    store = _read_store()
    before = theft.band_counts()
    if revert:
        multipliers = {k: 1.0 for k in SIGNALS}
        basis = "reverted to base weights"
    else:
        p = proposal()
        multipliers, basis = p["multipliers"], p["basis"]
    theft.rescore(multipliers)
    store["calibration"] = None if revert else {
        "state": "applied", "applied_on": datetime.now(UTC).date().isoformat(), "approved_by": who,
        "note": note.strip(), "basis": basis, "multipliers": multipliers,
        "weights": {k: round(theft.BASE_WEIGHTS[k] * multipliers[k], 1) for k in SIGNALS},
    }
    _write_store(store)
    return {
        "applied": store["calibration"] or {"state": "none", "note": f"Reverted by {who}."},
        "inspection_bands_before": before,
        "inspection_bands_after": theft.band_counts(),
        "planted_cases": {c.consumer_no: c.anomaly_risk for c in theft.RANKED
                          if not c.consumer_no.startswith("MS-")},
        "note": ("The ranked list, the inspection plan and every consumer's score now use these "
                 "weights. Rows below the materialised floor are rescored on the next full "
                 "screening run."),
    }


def restore_applied() -> None:
    """At start-up: put back whatever calibration was approved earlier."""
    cal = _read_store()["calibration"]
    if cal and cal.get("multipliers"):
        theft.rescore(cal["multipliers"])


restore_applied()
