"""Anomaly screening across the metered base, for intelligence-led inspection.

Use case 3. Seven signals, one score, and a ranked inspection list — the point
being to stop inspecting at random.

Two design decisions carry most of the value here, and both are refusals.

**Feeder and DT loss never enter a consumer's score.** High loss on a feeder
tells you which area to look at; it says nothing about which consumer on it is
responsible, and letting it contribute means every consumer on a lossy feeder
inherits suspicion from their neighbours. It is returned as area context and
kept out of the arithmetic.

**A documented explanation suppresses the score.** A sanctioned load surrender,
an approved seasonal shutdown, a recorded meter change — these produce exactly
the consumption profile an anomaly model flags, and a screening run that cannot
see them sends enforcement teams to businesses that filed the right paperwork.
That is not a false positive to be tuned away later; it is the single most
damaging thing this system can do.

250,000 metered consumers — a division-scale screening run rather than the
whole utility, which is how these are operated in practice.
"""

from __future__ import annotations

import heapq
import json
import random
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

SEED = 20260903
POPULATION = 250_000
MATERIALISE = 20_000

# What an enforcement wing can actually inspect in a month. The whole argument
# for scoring is that this number is small against the base.
INSPECTION_CAPACITY_PER_MONTH = 1_800
INSPECTION_COST = 2_400.0

DIVISIONS = ["Bhubaneswar", "Cuttack", "Ganjam Rural"]

# What each signal is worth at its strongest tier. These are the base weights;
# WEIGHTS holds the multiplier the outcome register's calibration has applied
# to each (discom_outcomes), 1.0 until a named person approves a change.
BASE_WEIGHTS = {
    "bypass_indicator": 34.0,
    "repeated_tampering": 26.0,
    "sudden_drop": 22.0,
    "load_inconsistency": 16.0,
    "night_day": 10.0,
    "peer_deviation": 9.0,
    "excess_load": 7.0,
}
WEIGHTS: dict[str, float] = {k: 1.0 for k in BASE_WEIGHTS}

CATEGORIES = {
    "LT-1 Domestic":     0.70,
    "LT-2 Commercial":   0.19,
    "HT Industrial":     0.02,
    "LT-5 Agricultural": 0.09,
}

# Reasons a consumption profile can look wrong and be entirely legitimate.
# Weighted so that most anomalies have no documented cause — if they all did,
# the screening would have nothing to find and the demo would prove nothing.
DOCUMENTED_REASONS = {
    None: 0.80,
    "sanctioned load surrender": 0.07,
    "approved seasonal shutdown": 0.05,
    "meter replaced on work order": 0.04,
    "tariff category change": 0.02,
    "premises vacant, notified": 0.02,
}

# Historical inspection outcomes, for the argument the client is making.
INSPECTION_HISTORY = [
    {"period": "2026-Q1", "method": "random", "inspections": 1_800,
     "theft_or_unauthorised_found": 121, "hit_rate": 0.067,
     "assessed_value": 14_800_000.0,
     "note": "Route-based selection. One inspection in fifteen found anything."},
    {"period": "2026-Q2", "method": "random", "inspections": 1_750,
     "theft_or_unauthorised_found": 108, "hit_rate": 0.062,
     "assessed_value": 12_100_000.0},
    {"period": "2026-Q3", "method": "score-led pilot", "inspections": 400,
     "theft_or_unauthorised_found": 143, "hit_rate": 0.358,
     "assessed_value": 21_400_000.0,
     "note": "Pilot on the top of the anomaly ranking. Hit rate rose from "
             "6.7% to 35.8%, and a quarter of the inspections produced more "
             "assessed value than a full quarter of random ones."},
]


@dataclass
class ScreenedConsumer:
    consumer_no: str
    division: str
    subdivision: str
    category: str
    connected_load_kw: float
    sanctioned_load_kw: float
    feeder: str
    # --- the seven signals -------------------------------------------------
    consumption_drop_pct: float          # sudden reduction
    load_factor_ratio: float             # consumption against connected load
    tamper_events_12m: int               # repeated meter tampering
    night_day_ratio: float               # unusual night/day pattern
    peer_deviation_pct: float            # against similar consumers
    bypass_indicator: bool               # physical, from a prior survey
    # --- context, deliberately not scored ----------------------------------
    feeder_loss_pct: float
    # --- what makes it innocent -------------------------------------------
    documented_reason: str | None
    anomaly_risk: int = 0
    # What the score would have been without the documented
    # explanation. Kept because it is the number that shows what the
    # check is worth: an inspection avoided at a business that filed
    # the right paperwork.
    risk_before_suppression: int = 0
    signals_fired: list[str] = field(default_factory=list)
    signal_scores: dict = field(default_factory=dict)
    recommended: str = ""
    suppressed_by: str | None = None


def _score(c: ScreenedConsumer) -> tuple[int, list[str], dict, str, str | None, int]:
    """Anomaly risk 0-100, the signals that fired, and what each contributed.

    Weighted so that physical and metering evidence outranks statistical
    comparison. A case built mainly on "consumes less than similar consumers"
    cannot reach the inspection band on its own, because peer cohorts are never
    truly comparable and a score that lets them dominate produces inspections
    at the homes of people with small families and efficient appliances.
    """
    parts: dict[str, float] = {}
    fired: list[str] = []
    w = WEIGHTS

    # Physical evidence. Worth the most, and rare.
    if c.bypass_indicator:
        parts["bypass_indicator"] = 34.0 * w["bypass_indicator"]
        fired.append("possible bypass seen at a previous visit")
    if c.tamper_events_12m >= 3:
        parts["repeated_tampering"] = 26.0 * w["repeated_tampering"]
        fired.append(f"{c.tamper_events_12m} tamper events with no work order")
    elif c.tamper_events_12m == 2:
        parts["repeated_tampering"] = 15.0 * w["repeated_tampering"]
        fired.append("2 tamper events with no work order")
    elif c.tamper_events_12m == 1:
        parts["repeated_tampering"] = 6.0 * w["repeated_tampering"]
        fired.append("1 tamper event with no work order")

    # Metering patterns.
    if c.consumption_drop_pct >= 55:
        parts["sudden_drop"] = 22.0 * w["sudden_drop"]
        fired.append(f"consumption down {c.consumption_drop_pct:.0f}%")
    elif c.consumption_drop_pct >= 35:
        parts["sudden_drop"] = 13.0 * w["sudden_drop"]
        fired.append(f"consumption down {c.consumption_drop_pct:.0f}%")

    if c.load_factor_ratio <= 0.18:
        parts["load_inconsistency"] = 16.0 * w["load_inconsistency"]
        fired.append(
            f"consumption implies {c.load_factor_ratio:.2f} of connected load")
    elif c.load_factor_ratio <= 0.30:
        parts["load_inconsistency"] = 8.0 * w["load_inconsistency"]
        fired.append("consumption low against connected load")

    if c.night_day_ratio >= 2.4:
        parts["night_day"] = 10.0 * w["night_day"]
        fired.append(f"night/day ratio {c.night_day_ratio:.1f}")

    # The weakest signal, deliberately capped low. A prompt to look, never a
    # reason to accuse.
    if c.peer_deviation_pct <= -55:
        parts["peer_deviation"] = 9.0 * w["peer_deviation"]
        fired.append(f"{abs(c.peer_deviation_pct):.0f}% below cohort median")
    elif c.peer_deviation_pct <= -35:
        parts["peer_deviation"] = 5.0 * w["peer_deviation"]
        fired.append("below cohort median")

    # Unauthorised excess load is a §126 matter, not theft, and is scored
    # separately so the report can say which it is.
    if c.connected_load_kw > c.sanctioned_load_kw * 1.25:
        parts["excess_load"] = 7.0 * w["excess_load"]
        fired.append(
            f"{c.connected_load_kw:.0f} kW connected against "
            f"{c.sanctioned_load_kw:.0f} kW sanctioned")

    before = int(round(min(100.0, sum(parts.values()))))
    raw = min(100.0, sum(parts.values()))

    # A documented explanation removes the signals it explains rather than
    # discounting the total, so the remaining score reflects what is still
    # unexplained.
    suppressed = None
    if c.documented_reason:
        explains = {
            "sanctioned load surrender": ("sudden_drop", "load_inconsistency",
                                          "peer_deviation", "excess_load"),
            "approved seasonal shutdown": ("sudden_drop", "peer_deviation",
                                           "night_day"),
            "meter replaced on work order": ("repeated_tampering", "sudden_drop"),
            "tariff category change": ("peer_deviation", "excess_load"),
            "premises vacant, notified": ("sudden_drop", "load_inconsistency",
                                          "peer_deviation"),
        }[c.documented_reason]
        removed = [k for k in parts if k in explains]
        if removed:
            suppressed = c.documented_reason
            for k in removed:
                parts.pop(k)
            fired = [f for f in fired] + [f"explained: {c.documented_reason}"]
            raw = min(100.0, sum(parts.values()))

    score = int(round(raw))
    # Urgent is 91-100, matching the requirement's own example — "Risk Score:
    # 91/100 -> Recommended for inspection". At 70 the urgent band held 3,888
    # accounts against 1,800 inspections a month, so "urgent" described more
    # than twice what could be done and stopped meaning anything.
    if score >= 91:
        action = "INSPECT_URGENT"
    elif score >= 70:
        action = "INSPECT_ROUTINE"
    elif score >= 45:
        action = "METER_TEST"
    elif score >= 25:
        action = "MONITOR"
    else:
        action = "NO_ACTION"
    return (score, fired, {k: round(v, 1) for k, v in parts.items()},
            action, suppressed, before)


def _generate() -> tuple[list[ScreenedConsumer], dict]:
    rng = random.Random(SEED)
    cats = list(CATEGORIES)
    cat_w = list(CATEGORIES.values())
    reasons = list(DOCUMENTED_REASONS)
    reason_w = list(DOCUMENTED_REASONS.values())

    heap: list[tuple[int, int, ScreenedConsumer]] = []
    agg = {
        "screened": 0,
        "by_action": {"INSPECT_URGENT": 0, "INSPECT_ROUTINE": 0,
                      "METER_TEST": 0, "MONITOR": 0, "NO_ACTION": 0},
        "suppressed_by_documentation": 0,
        "would_have_been_flagged": 0,
        "bypass_indicator": 0,
        "repeated_tampering": 0,
        "by_division": {d: {"screened": 0, "inspect": 0} for d in DIVISIONS},
    }

    for i in range(POPULATION):
        cat = rng.choices(cats, weights=cat_w)[0]
        sanctioned = {"LT-1 Domestic": rng.choice([1.0, 2.0, 3.0, 4.0, 5.0]),
                      "LT-2 Commercial": rng.choice([8.0, 15.0, 30.0, 45.0]),
                      "HT Industrial": rng.choice([100.0, 250.0, 500.0]),
                      "LT-5 Agricultural": rng.choice([5.0, 7.5, 10.0])}[cat]
        excess = rng.random() < 0.08
        connected = sanctioned * (rng.uniform(1.3, 1.9) if excess else
                                  rng.uniform(0.85, 1.05))
        anomalous = rng.random() < 0.11
        c = ScreenedConsumer(
            consumer_no=f"MS-{800000 + i}",
            division=rng.choices(DIVISIONS, weights=[0.40, 0.32, 0.28])[0],
            subdivision=rng.choice(["Saheed Nagar", "Old Town", "Nayapalli", "Badambadi",
                                    "Hinjilicut", "Chhatrapur"]),
            category=cat,
            connected_load_kw=round(connected, 1),
            sanctioned_load_kw=sanctioned,
            feeder=f"F-{rng.randint(1, 28):02d}",
            consumption_drop_pct=round(
                rng.uniform(35, 85) if anomalous else rng.uniform(-15, 25), 1),
            load_factor_ratio=round(
                rng.uniform(0.05, 0.28) if anomalous else rng.uniform(0.3, 0.9), 3),
            tamper_events_12m=rng.choices(
                [0, 1, 2, 3, 4],
                weights=[88, 7, 3, 1.5, 0.5] if not anomalous
                else [40, 22, 20, 12, 6])[0],
            night_day_ratio=round(
                rng.uniform(1.8, 3.4) if anomalous else rng.uniform(0.4, 1.6), 2),
            peer_deviation_pct=round(
                rng.uniform(-75, -30) if anomalous else rng.uniform(-30, 40), 1),
            bypass_indicator=anomalous and rng.random() < 0.06,
            feeder_loss_pct=round(rng.uniform(8, 31), 1),
            documented_reason=rng.choices(reasons, weights=reason_w)[0],
        )
        (c.anomaly_risk, c.signals_fired, c.signal_scores,
         c.recommended, c.suppressed_by, c.risk_before_suppression) = _score(c)

        agg["screened"] += 1
        agg["by_action"][c.recommended] += 1
        agg["bypass_indicator"] += int(c.bypass_indicator)
        agg["repeated_tampering"] += int(c.tamper_events_12m >= 2)
        if c.suppressed_by:
            agg["suppressed_by_documentation"] += 1
            # Only counts as saved if the documentation actually took it out
            # of the inspection band. An account that was 100 and is still 100
            # has unexplained evidence left and is not saved by anything.
            if c.risk_before_suppression >= 45 and c.anomaly_risk < 45:
                agg["would_have_been_flagged"] += 1
        d = agg["by_division"][c.division]
        d["screened"] += 1
        if c.recommended.startswith("INSPECT"):
            d["inspect"] += 1

        if len(heap) < MATERIALISE:
            heapq.heappush(heap, (c.anomaly_risk, i, c))
        elif c.anomaly_risk > heap[0][0]:
            heapq.heapreplace(heap, (c.anomaly_risk, i, c))

    ranked = [x for _s, _i, x in sorted(heap, key=lambda t: (-t[0], t[1]))]
    return ranked, agg


def _load() -> tuple[list[ScreenedConsumer], dict]:
    key = f"{SEED}-{POPULATION}-{MATERIALISE}-v4-bands-odisha"
    cache = Path(__file__).resolve().parent / "_theft_cache.json"
    if cache.exists():
        try:
            blob = json.loads(cache.read_text())
            if blob.get("key") == key:
                return [ScreenedConsumer(**a) for a in blob["ranked"]], blob["agg"]
        except (json.JSONDecodeError, TypeError, KeyError):
            pass
    ranked, agg = _generate()
    try:
        cache.write_text(json.dumps({
            "key": key, "ranked": [asdict(a) for a in ranked], "agg": agg}))
    except OSError:
        pass
    return ranked, agg


RANKED, TOTALS = _load()


def _planted() -> list[ScreenedConsumer]:
    """The two hand-written cases (discom_data), screened by the same rules as
    the generated base so they appear in the ranked list and can be followed
    from the list to the case. Their signal values are read off their own
    records: consumption series, meter events, cohort, load.

    CM-5561093, Sunrise Cold Storage: 8,440 → 3,035 kWh a month (−64%) against
    45 kW connected (3,035 / (45 × 730) = 0.09 of the load), three tamper
    events with no work order, scoring round the terminal cover at the Aug
    2026 survey, 62% under its cohort's median, 45 kW connected on 30 kW
    sanctioned. Scores 100, urgent.

    IN-7734021, Kalinga Polymers: 90,000 → 36,000 kWh (−60%), which is exactly
    what a theft model flags — and exactly what the sanctioned load surrender
    LS/2025/1188 on its record explains. Scores 0 after suppression, from 22
    before it; the case the screening must *not* send an inspector to.
    """
    rows = [
        ScreenedConsumer(
            consumer_no="CM-5561093", division="Ganjam Rural", subdivision="Hinjilicut",
            category="LT-2 Commercial", connected_load_kw=45.0, sanctioned_load_kw=30.0,
            feeder="F-19-URL", consumption_drop_pct=64.0, load_factor_ratio=0.092,
            tamper_events_12m=3, night_day_ratio=2.6, peer_deviation_pct=-61.6,
            bypass_indicator=True, feeder_loss_pct=19.4, documented_reason=None,
        ),
        ScreenedConsumer(
            consumer_no="IN-7734021", division="Ganjam Rural", subdivision="Chhatrapur",
            category="HT Industrial", connected_load_kw=100.0, sanctioned_load_kw=100.0,
            feeder="F-22-RJG", consumption_drop_pct=60.0, load_factor_ratio=0.49,
            tamper_events_12m=0, night_day_ratio=1.1, peer_deviation_pct=-12.2,
            bypass_indicator=False, feeder_loss_pct=11.8,
            documented_reason="sanctioned load surrender",
        ),
    ]
    for c in rows:
        (c.anomaly_risk, c.signals_fired, c.signal_scores,
         c.recommended, c.suppressed_by, c.risk_before_suppression) = _score(c)
    return rows


# The planted cases join the ranked list: the urgent one at the head of its
# band, the explained one at the tail, where a score of 0 belongs.
for _c in _planted():
    RANKED.insert(0 if _c.anomaly_risk >= 91 else len(RANKED), _c)
BY_NO: dict[str, ScreenedConsumer] = {a.consumer_no: a for a in RANKED}


def stream_book():
    ranked, _ = _generate()
    yield from ranked


# --- recalibration from inspection outcomes -----------------------------------
# discom_outcomes computes a proposal from what inspections found; when a named
# person approves it, rescore() applies it here. The list is re-scored in
# place and re-sorted (a stable sort, so rows on the same score keep their
# order), and the run's band totals are adjusted by what moved among the
# materialised rows.


def _band_of(score: int) -> str:
    if score >= 91:
        return "INSPECT_URGENT"
    if score >= 70:
        return "INSPECT_ROUTINE"
    if score >= 45:
        return "METER_TEST"
    if score >= 25:
        return "MONITOR"
    return "NO_ACTION"


def band_counts() -> dict:
    return {b: TOTALS["by_action"][b] for b in ("INSPECT_URGENT", "INSPECT_ROUTINE")}


def preview(multipliers: dict[str, float]) -> dict[str, tuple[int, str]]:
    """Score and band of every ranked row under `multipliers`, without changing anything."""
    global WEIGHTS
    saved = WEIGHTS
    WEIGHTS = {k: float(multipliers.get(k, 1.0)) for k in BASE_WEIGHTS}
    try:
        return {c.consumer_no: (s, _band_of(s)) for c in RANKED for s in (_score(c)[0],)}
    finally:
        WEIGHTS = saved


def rescore(multipliers: dict[str, float]) -> None:
    global WEIGHTS
    before = Counter(c.recommended for c in RANKED)
    before_div = Counter(c.division for c in RANKED if c.recommended.startswith("INSPECT"))
    WEIGHTS = {k: float(multipliers.get(k, 1.0)) for k in BASE_WEIGHTS}
    for c in RANKED:
        (c.anomaly_risk, c.signals_fired, c.signal_scores,
         c.recommended, c.suppressed_by, c.risk_before_suppression) = _score(c)
    RANKED.sort(key=lambda c: -c.anomaly_risk)
    after = Counter(c.recommended for c in RANKED)
    after_div = Counter(c.division for c in RANKED if c.recommended.startswith("INSPECT"))
    for b in TOTALS["by_action"]:
        TOTALS["by_action"][b] += after[b] - before[b]
    for d in DIVISIONS:
        TOTALS["by_division"][d]["inspect"] += after_div[d] - before_div[d]
