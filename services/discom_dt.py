"""Distribution-transformer energy balance: energy in against energy billed.

The first check every revenue-protection vendor shows, and the one a theft
screen built on consumer profiles alone cannot do: the DT meter says how much
energy went down the low-voltage side, the billing system says how much was
billed to the consumers hanging off it, and the difference, less what the
conductors and the transformer itself lose as heat, is energy somebody used
and nobody paid for.

Two things this keeps straight, because the arithmetic invites getting them
wrong.

**The balance locates, it does not accuse.** A transformer losing 22% says
"look here". It does not say which of its 140 consumers is responsible, and
the same gap is also what a DT meter with the wrong CT ratio, an unmetered
streetlight circuit or a pump taken straight off the busbar produces. So the
detail view names the consumers whose own records (an unexplained drop, tamper
events) could account for part of the gap, says how much of it they explain,
and leaves the remainder as unexplained — to be resolved by checking the DT
meter and walking the line, not by assigning it to whoever is left.

**Technical loss is an estimate and is labelled one.** It is taken from the
transformer's loading and the LT line length, which is how a DISCOM's own
energy-audit cell does it, and it is wrong by a point or two either way. A
commercial-loss figure quoted to one decimal is therefore false precision;
the bands are what carry meaning.

The planted transformers are the ones the hand-written consumers sit on, so a
run that starts from the transformer leads to the same case files:

* DT-7745 (Hinjilicut, feeder F-19-URL): 23% commercial loss. Sunrise Cold
  Storage's unexplained drop accounts for well over half of it.
* DT-4587 (Old Town, F-07-HDP): 18% loss. Ravi Traders, disconnected a year
  ago, is recording again — the illegal-restoration case, seen from the pole.
* DT-9001 (Chhatrapur, F-22-RJG): balanced. Kalinga Polymers' consumption fell
  60% and so did the energy into the transformer. The load really went away,
  which is what the sanctioned surrender on its record says.
"""

from __future__ import annotations

import random
import zlib
from dataclasses import dataclass, field

import discom_data as data
import discom_inactive as inactive
import discom_theft as theft

SEED = 20260918
DIVISIONS = ["Bhubaneswar", "Cuttack", "Ganjam Rural"]
SUBDIVISIONS = {
    "Bhubaneswar": ["Saheed Nagar", "Old Town", "Nayapalli"],
    "Cuttack": ["Badambadi"],
    "Ganjam Rural": ["Hinjilicut", "Chhatrapur"],
}
#: Distribution transformers in a division-scale run. The asset fleet
#: (discom_assets) is 8,500 assets of which 78% are DTs; this is that count.
POPULATION = 6_630
PERIODS = data.PERIODS  # 24 months, like the consumer series

#: Bands on commercial loss. Below the noise floor of the DT meter and the
#: technical estimate, nothing can be said; above the top band a transformer
#: is losing more than a fifth of what it carries.
BANDS = [
    (20.0, "INVESTIGATE_URGENT"),
    (12.0, "INVESTIGATE"),
    (7.0, "WATCH"),
    (0.0, "WITHIN_NOISE"),
]


def band(loss_pct: float) -> str:
    for floor, name in BANDS:
        if loss_pct >= floor:
            return name
    return "WITHIN_NOISE"


@dataclass
class Transformer:
    dt_id: str
    division: str
    subdivision: str
    feeder: str
    rating_kva: int
    consumers: int
    peak_load_pct: int
    lt_line_km: float
    # 24 months each, oldest first — the same window as the consumer series.
    input_kwh: list[int]
    billed_kwh: list[int]
    technical_loss_kwh: list[int] = field(default_factory=list)
    commercial_loss_kwh: list[int] = field(default_factory=list)
    # Last three months, averaged — the figure the ranking uses.
    loss_pct: float = 0.0
    recommended: str = ""
    dt_meter_note: str | None = None


def _technical(input_kwh: int, peak_load_pct: int, lt_line_km: float) -> int:
    """Iron and copper loss of the transformer plus I²R on the LT line.

    Loading squared drives the copper loss; line length the LT loss. The
    coefficients are the ones an energy-audit cell uses for 11/0.4 kV
    distribution in flat terrain, and give 3–7% for a normally loaded DT.
    """
    core = 0.012
    copper = 0.028 * (peak_load_pct / 100.0) ** 2
    line = 0.009 * lt_line_km
    return int(round(input_kwh * (core + copper + line)))


def _finish(t: Transformer) -> Transformer:
    t.technical_loss_kwh = [
        _technical(i, t.peak_load_pct, t.lt_line_km) for i in t.input_kwh]
    t.commercial_loss_kwh = [
        i - b - tl for i, b, tl in zip(t.input_kwh, t.billed_kwh, t.technical_loss_kwh, strict=True)]
    recent_in = sum(t.input_kwh[-3:])
    recent_cl = sum(t.commercial_loss_kwh[-3:])
    t.loss_pct = round(100.0 * recent_cl / recent_in, 1) if recent_in else 0.0
    t.recommended = band(t.loss_pct)
    return t


def _generate() -> list[Transformer]:
    rng = random.Random(SEED)
    rows: list[Transformer] = []
    for i in range(POPULATION):
        division = rng.choices(DIVISIONS, weights=[0.40, 0.32, 0.28])[0]
        subdivision = rng.choice(SUBDIVISIONS[division])
        rating = rng.choice([63, 100, 100, 160, 200, 250, 315, 400, 500])
        consumers = int(rating * rng.uniform(0.45, 0.9))
        peak = rng.randint(38, 96)
        line_km = round(rng.uniform(0.4, 2.6), 1)
        # Monthly energy through the transformer, with a seasonal shape.
        base = rating * 730 * (peak / 100.0) * rng.uniform(0.42, 0.58)
        season = [0.86, 0.84, 0.92, 1.04, 1.14, 1.18, 1.08, 0.98, 0.94, 0.9, 0.9, 0.92] * 2
        # Most transformers lose little beyond technical; a tail loses a lot.
        r = rng.random()
        commercial = (rng.uniform(-0.02, 0.05) if r < 0.72
                      else rng.uniform(0.05, 0.12) if r < 0.90
                      else rng.uniform(0.12, 0.23))
        inputs, billed = [], []
        for s in season:
            inp = int(base * s * rng.uniform(0.96, 1.04))
            tech = _technical(inp, peak, line_km)
            billed.append(int(inp - tech - inp * commercial * rng.uniform(0.85, 1.15)))
            inputs.append(inp)
        rows.append(_finish(Transformer(
            dt_id=f"DT-{1000 + i}", division=division, subdivision=subdivision,
            feeder=f"F-{rng.randint(1, 28):02d}", rating_kva=rating,
            consumers=consumers, peak_load_pct=peak, lt_line_km=line_km,
            input_kwh=inputs, billed_kwh=billed,
        )))
    return rows


def _planted() -> list[Transformer]:
    """The transformers the hand-written consumers sit on (discom_data), with
    their billed energy including those consumers' own series, so the gap on
    the transformer and the drop on the consumer are the same numbers."""
    cm = [r["units"] for r in data.CONSUMPTION["CM-5561093"]]
    rv = [r["units"] for r in data.CONSUMPTION["CM-8890145"]]
    dp = [r["units"] for r in data.CONSUMPTION["IN-7734021"]]
    shape = [0.9, 0.9, 0.95, 1.04, 1.12, 1.16, 1.06, 0.98, 0.94, 0.92, 0.9, 0.92] * 2
    rng = random.Random(SEED + 1)

    # DT-7745: 200 kVA, 118 consumers. The other consumers bill a steady
    # ~21,000 kWh; the transformer's input never fell when Sunrise's billing
    # did — it kept carrying the cold rooms, which draw rather more now than
    # the 8,440 kWh a month Sunrise was billed before the drop.
    others = [int(21_000 * s * rng.uniform(0.97, 1.03)) for s in shape]
    # Before the drop the transformer carried what Sunrise was billed; since
    # the drop (month 17 of its series) it has carried more, not less.
    inputs = [int((o + (c if c > 5_000 else 10_400) * (1.0 + rng.uniform(-0.03, 0.03))) / 0.945)
              for o, c in zip(others, cm, strict=True)]
    dt7745 = Transformer(
        dt_id="DT-7745", division="Ganjam Rural", subdivision="Hinjilicut", feeder="F-19-URL",
        rating_kva=200, consumers=118, peak_load_pct=81, lt_line_km=1.4,
        input_kwh=inputs, billed_kwh=[o + c for o, c in zip(others, cm, strict=True)],
    )

    # DT-4587: 315 kVA, 164 consumers on a Old Town market road. Ravi Traders
    # was disconnected in month 20 of its series and its meter is recording
    # again in the last two months; the transformer carried that load all along.
    others = [int(58_000 * s * rng.uniform(0.97, 1.03)) for s in shape]
    # What Ravi Traders actually drew: its billed series until the
    # disconnection, and about the same since — the shop never closed.
    ravi_actual = [c if c > 0 else 1_520 for c in rv]
    inputs = [int((o + ra) / 0.95 * 1.21) for o, ra in zip(others, ravi_actual, strict=True)]
    dt4587 = Transformer(
        dt_id="DT-4587", division="Bhubaneswar", subdivision="Old Town", feeder="F-07-HDP",
        rating_kva=315, consumers=164, peak_load_pct=88, lt_line_km=1.9,
        input_kwh=inputs, billed_kwh=[o + c for o, c in zip(others, rv, strict=True)],
        dt_meter_note="DT meter CT ratio verified at the Aug 2026 energy audit.",
    )

    # DT-9001: a dedicated 630 kVA transformer for Kalinga Polymers and four
    # small sheds. Input fell with the billing: the load left.
    sheds = [int(2_600 * rng.uniform(0.95, 1.05)) for _ in PERIODS]
    inputs = [int((s + d) / 0.962) for s, d in zip(sheds, dp, strict=True)]
    dt9001 = Transformer(
        dt_id="DT-9001", division="Ganjam Rural", subdivision="Chhatrapur", feeder="F-22-RJG",
        rating_kva=630, consumers=5, peak_load_pct=34, lt_line_km=0.3,
        input_kwh=inputs, billed_kwh=[s + d for s, d in zip(sheds, dp, strict=True)],
    )
    return [_finish(t) for t in (dt7745, dt4587, dt9001)]


# The hand-written transformers replace any generated one that drew the same
# number, so a lookup by id finds the one the demo describes.
_PLANTED = _planted()
RANKED: list[Transformer] = sorted(
    [t for t in _generate() if t.dt_id not in {p.dt_id for p in _PLANTED}] + _PLANTED,
    key=lambda t: (-t.loss_pct, t.dt_id))
BY_ID: dict[str, Transformer] = {t.dt_id: t for t in RANKED}

TOTALS = {
    "transformers": len(RANKED),
    "by_band": {name: sum(1 for t in RANKED if t.recommended == name) for _f, name in BANDS},
    "energy_in_kwh_3m": sum(sum(t.input_kwh[-3:]) for t in RANKED),
    "commercial_loss_kwh_3m": sum(max(0, sum(t.commercial_loss_kwh[-3:])) for t in RANKED),
}


# --- the consumers on a transformer ------------------------------------------

def _dt_of(consumer: theft.ScreenedConsumer) -> str:
    """Which transformer a screened consumer hangs off. The hand-written
    consumers have it on their record; the generated base is spread over the
    generated transformers in the same division, deterministically."""
    rec = data.CONSUMERS.get(consumer.consumer_no)
    if rec:
        return rec["dt"]
    pool = _POOL[consumer.division]
    return pool[zlib.crc32(consumer.consumer_no.encode()) % len(pool)].dt_id


_HAND_WRITTEN = {c["dt"] for c in data.CONSUMERS.values()}
_POOL: dict[str, list[Transformer]] = {
    d: [t for t in RANKED if t.division == d and t.dt_id not in _HAND_WRITTEN] for d in DIVISIONS}
# Spread the screening list over the transformers once; the lookup below is
# what the detail view reads.
_ON_DT: dict[str, list[theft.ScreenedConsumer]] = {}
for _c in theft.RANKED:
    _ON_DT.setdefault(_dt_of(_c), []).append(_c)


def _unbilled_estimate(c: theft.ScreenedConsumer) -> int:
    """How much a consumer's unexplained drop could be worth a month, if the
    energy is still being used: the drop applied to what the connected load
    would draw at a typical load factor. An upper bound, and labelled one."""
    rec = data.CONSUMPTION.get(c.consumer_no)
    if rec:
        series = [r["units"] for r in rec]
        before = sum(series[:12]) / 12
        after = sum(series[-3:]) / 3
        return int(max(0.0, before - after))
    typical = c.connected_load_kw * 730 * 0.35
    return int(typical * max(0.0, c.consumption_drop_pct) / 100.0)


def explain(dt_id: str) -> dict | None:
    t = BY_ID.get(dt_id.upper())
    if t is None:
        return None
    on = _ON_DT.get(t.dt_id, [])
    gap_month = max(0, int(sum(t.commercial_loss_kwh[-3:]) / 3))
    flagged, documented = [], []
    for c in sorted(on, key=lambda x: -x.anomaly_risk):
        row = {
            "consumer_no": c.consumer_no, "category": c.category,
            "anomaly_risk": c.anomaly_risk, "recommended": c.recommended,
            "signals_fired": c.signals_fired,
            "unexplained_drop_kwh_per_month": _unbilled_estimate(c),
        }
        if c.suppressed_by:
            row["documented_reason"] = c.suppressed_by
            documented.append(row)
        elif c.anomaly_risk >= 45:
            flagged.append(row)
    explained = sum(r["unexplained_drop_kwh_per_month"] for r in flagged)
    share = round(100.0 * min(explained, gap_month) / gap_month) if gap_month else 0
    # A disconnected consumer recording again is a gap this balance sees and
    # the theft screen does not: it is not anomalous consumption, it is
    # consumption that should be zero.
    recording_after_td = []
    for no, rec in data.DISCONNECTIONS.items():
        cons = data.CONSUMERS[no]
        if cons["dt"] != t.dt_id:
            continue
        after = [r for r in data.CONSUMPTION[no] if r["period"] > rec["td_date"][:7] and r["units"] > 0]
        if after:
            recording_after_td.append({
                "consumer_no": no, "status": rec["status"], "td_date": rec["td_date"],
                "kwh_since_disconnection": sum(r["units"] for r in after),
                "see": "getDisconnectionRecord, getRestorationCase",
            })
    # And a meter the billing system believes dead that the head-end hears
    # from: the other gap a consumer screen cannot see.
    inactive_recording = [
        {"consumer_no": m.consumer_no, "meter_no": m.meter_no, "status": m.status,
         "kwh_90d": m.kwh_90d, "explanation": m.explanation,
         "see": "getInactiveMeter"}
        for m in inactive.ROWS if m.dt == t.dt_id]
    return {
        "dt_id": t.dt_id, "division": t.division, "subdivision": t.subdivision,
        "feeder": t.feeder, "rating_kva": t.rating_kva, "consumers": t.consumers,
        "peak_load_pct": t.peak_load_pct, "lt_line_km": t.lt_line_km,
        "commercial_loss_pct_3m": t.loss_pct, "recommended": t.recommended,
        "series": [
            {"period": p, "input_kwh": i, "billed_kwh": b,
             "technical_loss_kwh_est": tl, "commercial_loss_kwh": cl}
            for p, i, b, tl, cl in zip(PERIODS, t.input_kwh, t.billed_kwh,
                                       t.technical_loss_kwh, t.commercial_loss_kwh, strict=True)],
        "gap_kwh_per_month_3m": gap_month,
        "consumers_with_unexplained_signals": flagged,
        "consumers_with_documented_reason": documented,
        "disconnected_but_recording": recording_after_td,
        "inactive_but_recording": inactive_recording,
        "explained_kwh_per_month": explained,
        "explained_share_pct": share,
        "unexplained_kwh_per_month": max(0, gap_month - explained),
        "dt_meter_note": t.dt_meter_note,
        "technical_loss_method": (
            "Core loss 1.2% of input, copper loss 2.8% × (peak loading)², LT line "
            "0.9% per km — the energy-audit cell's coefficients for 11/0.4 kV "
            "distribution. Accurate to about ±2 points; the bands, not the "
            "decimals, carry the meaning."),
        "how_to_read": (
            "The balance says where energy is going unbilled; it does not say who "
            "is using it. The consumers listed are the ones whose own records could "
            "account for part of the gap, with how much. What remains unexplained "
            "is resolved by checking the DT meter and its CT ratio, looking for "
            "unmetered connections on the LT line, and walking the line — not by "
            "attributing it to the consumers who are left."),
    }


def ranked(division: str | None = None, min_loss_pct: float = 12.0,
           limit: int = 25) -> dict:
    rows = [t for t in RANKED
            if (not division or t.division == division) and t.loss_pct >= min_loss_pct]
    limit = max(1, min(limit, 100))
    out = []
    for t in rows[:limit]:
        on = _ON_DT.get(t.dt_id, [])
        out.append({
            "dt_id": t.dt_id, "division": t.division, "subdivision": t.subdivision,
            "feeder": t.feeder, "rating_kva": t.rating_kva, "consumers": t.consumers,
            "input_kwh_3m": sum(t.input_kwh[-3:]), "billed_kwh_3m": sum(t.billed_kwh[-3:]),
            "technical_loss_kwh_3m_est": sum(t.technical_loss_kwh[-3:]),
            "commercial_loss_kwh_3m": sum(t.commercial_loss_kwh[-3:]),
            "commercial_loss_pct_3m": t.loss_pct, "recommended": t.recommended,
            "consumers_flagged_by_screening": sum(
                1 for c in on if c.anomaly_risk >= 45 and not c.suppressed_by),
        })
    return {
        "transformers_analysed": TOTALS["transformers"],
        "by_band": TOTALS["by_band"],
        "energy_in_kwh_3m": TOTALS["energy_in_kwh_3m"],
        "commercial_loss_kwh_3m": TOTALS["commercial_loss_kwh_3m"],
        "filters_applied": {"division": division or "all", "min_loss_pct": min_loss_pct,
                            "min_loss_pct_boundary": "inclusive (>=)",
                            "window": f"{PERIODS[-3]} to {PERIODS[-1]}", "limit": limit},
        "matching": len(rows),
        "transformers": out,
        "note": (
            "Loss on a transformer locates an area. It is never evidence against "
            "any consumer on it and must not enter a consumer's anomaly score; use "
            "explainDTLoss to see which consumers' own records could account for "
            "the gap, and how much is left over."),
    }
