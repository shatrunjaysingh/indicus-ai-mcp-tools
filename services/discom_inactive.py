"""Inactive accounts whose meters are still recording, from the head-end.

The second check every revenue-protection product demonstrates, and the one
the billing system cannot make on its own: an account the billing system
believes is dead — permanently disconnected, closed, the meter recorded as
removed to store, the premises notified vacant — while the smart-meter
head-end is still receiving interval reads from the meter on that service.

This is deliberately separate from the illegal-restoration screen
(discom_td), which works the *temporarily* disconnected book from billing
reads. This one starts from the head-end and covers the statuses the TD book
does not: PD, closed, meter-removed-per-record, vacant. Where both see the
same consumer, the restoration case is the one to work; the row here just
says so.

What it refuses to do is call a reading an offence. A meter recorded as
removed that is still reporting is at least as likely to be a store that was
never updated, or a meter reissued to a new connection under a number the
head-end was not told about, as it is to be a bypass round a disconnection.
Every row therefore carries the order register check — new-connection,
reconnection, meter-reissue orders against that meter or that premises —
and a row with a matching order is explained and listed as such, not
dropped, so the count of what was explained stays visible.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

import discom_data as data

SEED = 20260919
DIVISIONS = ["Bhubaneswar", "Cuttack", "Ganjam Rural"]
SUBDIVISIONS = {
    "Bhubaneswar": ["Saheed Nagar", "Old Town", "Nayapalli"],
    "Cuttack": ["Badambadi"],
    "Ganjam Rural": ["Hinjilicut", "Chhatrapur"],
}
#: Inactive accounts with a smart meter on the service, division scale.
POPULATION = 9_400
STATUSES = {
    "permanently_disconnected": 0.46,
    "account_closed": 0.27,
    "meter_removed_per_record": 0.15,
    "premises_vacant_notified": 0.12,
}
#: Why a dead account's meter can legitimately be recording.
EXPLANATIONS = {
    None: 0.64,
    "meter reissued to a new connection, head-end not updated": 0.15,
    "reconnection order executed, billing not updated": 0.11,
    "new connection at the same premises under a new number": 0.07,
    "head-end test load after meter replacement": 0.03,
}
WINDOW_PERIODS = data.PERIODS[-3:]


@dataclass
class InactiveMeter:
    consumer_no: str
    meter_no: str
    division: str
    subdivision: str
    dt: str
    category: str
    status: str
    status_since: str
    # Interval reads summed per month over the window, from the head-end.
    kwh_by_month: list[int]
    kwh_90d: int
    explanation: str | None
    order_reference: str | None
    risk: int = 0
    recommended: str = ""
    note: str | None = None


def _finish(m: InactiveMeter) -> InactiveMeter:
    """Risk: how much is being recorded, how long the account has been dead,
    and whether anything in the order register explains it. Capped low when
    explained — kept, not zeroed, because the register entry itself may be
    stale and the figure shows what the check was worth."""
    if m.explanation:
        m.risk = 15
        m.recommended = "RECONCILE_RECORDS"
        return m
    if m.kwh_90d < 60:
        m.risk = 20
        m.recommended = "MONITOR"
        m.note = "Below 20 kWh a month: a standby load, a test, or meter creep. Not worth a visit yet."
        return m
    base = 45 + min(35, m.kwh_90d // 60)
    if m.status == "meter_removed_per_record":
        base += 12  # a meter that should be in a store is reporting from the field
    m.risk = min(100, base)
    m.recommended = "FIELD_VERIFY" if m.risk >= 70 else "FIELD_VERIFY_ROUTINE"
    return m


def _generate() -> list[InactiveMeter]:
    rng = random.Random(SEED)
    rows: list[InactiveMeter] = []
    statuses, s_w = list(STATUSES), list(STATUSES.values())
    expl, e_w = list(EXPLANATIONS), list(EXPLANATIONS.values())
    for i in range(POPULATION):
        # Most dead accounts' meters are silent; about one in eight record.
        if rng.random() >= 0.12:
            continue
        division = rng.choices(DIVISIONS, weights=[0.40, 0.32, 0.28])[0]
        status = rng.choices(statuses, weights=s_w)[0]
        reason = rng.choices(expl, weights=e_w)[0]
        monthly = [int(abs(rng.gauss(140, 160))) for _ in WINDOW_PERIODS]
        if rng.random() < 0.25:
            monthly = [int(x * 0.12) for x in monthly]  # the trickle cases
        since = f"{rng.choice(['2024', '2025', '2025', '2026'])}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
        if since[:7] >= "2026-06":
            since = "2026-05-" + since[8:]
        rows.append(_finish(InactiveMeter(
            consumer_no=f"IA-{700000 + i}", meter_no=f"MT-{rng.randint(20_000_000, 89_999_999)}",
            division=division, subdivision=rng.choice(SUBDIVISIONS[division]),
            dt=f"DT-{rng.randint(1000, 7629)}",
            category=rng.choices(["LT-1 Domestic", "LT-2 Commercial", "LT-5 Agricultural"],
                                 weights=[0.66, 0.26, 0.08])[0],
            status=status, status_since=since, kwh_by_month=monthly, kwh_90d=sum(monthly),
            explanation=reason,
            order_reference=(f"{'NC' if reason and 'new connection' in reason else 'RC' if reason and 'reconnection' in reason else 'MR'}"
                             f"/2026/{rng.randint(100, 999):04d}") if reason else None,
        )))
    return rows


def _planted() -> list[InactiveMeter]:
    """Two hand-written rows on the transformers the demo already visits.

    IA-3317702, Galaxy Mobile Shop, Old Town, on DT-4587 beside Ravi Traders:
    permanently disconnected in Nov 2025 with the dues written off and the
    meter recorded as removed to store — and the head-end has 1,230 kWh from
    that meter in the last 90 days. No order of any kind against the meter or
    the premises. The lead.

    IA-2208115, Badambadi: PD in Feb 2026, meter reissued to a new connection on
    order NC/2026/0812 that the head-end was never told about. Explained; the
    fix is in the records, not in the field.
    """
    return [_finish(m) for m in (
        InactiveMeter(
            consumer_no="IA-3317702", meter_no="MT-55210077", division="Bhubaneswar",
            subdivision="Old Town", dt="DT-4587", category="LT-2 Commercial",
            status="meter_removed_per_record", status_since="2025-11-14",
            kwh_by_month=[390, 410, 430], kwh_90d=1_230, explanation=None, order_reference=None,
            note=("PD on 2025-11-14 after write-off of Rs 41,600; meter MT-55210077 "
                  "recorded as removed to Old Town store on 2025-11-20. The head-end "
                  "shows the meter reporting from the field with a steady "
                  "shop-hours profile. No NC, RC or meter-reissue order against the "
                  "meter or Shop 9, Market Road."),
        ),
        InactiveMeter(
            consumer_no="IA-2208115", meter_no="MT-44120955", division="Cuttack",
            subdivision="Badambadi", dt="DT-3312", category="LT-1 Domestic",
            status="permanently_disconnected", status_since="2026-02-03",
            kwh_by_month=[310, 295, 330], kwh_90d=935,
            explanation="meter reissued to a new connection, head-end not updated",
            order_reference="NC/2026/0812",
        ),
    )]


ROWS: list[InactiveMeter] = sorted(_generate() + _planted(),
                                   key=lambda m: (-m.risk, -m.kwh_90d, m.consumer_no))
BY_NO: dict[str, InactiveMeter] = {m.consumer_no: m for m in ROWS}

TOTALS = {
    "inactive_accounts_with_smart_meter": POPULATION + 2,
    "recording_in_window": len(ROWS),
    "explained_by_order_register": sum(1 for m in ROWS if m.explanation),
    "below_monitor_threshold": sum(1 for m in ROWS if m.recommended == "MONITOR"),
    "field_verify": sum(1 for m in ROWS if m.recommended.startswith("FIELD_VERIFY")),
    "by_status": {s: sum(1 for m in ROWS if m.status == s) for s in STATUSES},
    "kwh_90d_unexplained": sum(m.kwh_90d for m in ROWS if not m.explanation),
}


def _row(m: InactiveMeter, detail: bool = False) -> dict:
    out = {
        "consumer_no": m.consumer_no, "meter_no": m.meter_no, "division": m.division,
        "subdivision": m.subdivision, "dt": m.dt, "category": m.category,
        "status": m.status, "status_since": m.status_since,
        "kwh_90d": m.kwh_90d, "risk": m.risk, "recommended": m.recommended,
        "explanation": m.explanation, "order_reference": m.order_reference,
    }
    if detail or m.note:
        out["note"] = m.note
    if detail:
        out["kwh_by_month"] = [{"period": p, "kwh": k}
                               for p, k in zip(WINDOW_PERIODS, m.kwh_by_month, strict=True)]
        out["what_a_visit_should_establish"] = [
            "Is the meter physically on the service it was recorded on, with its seals?",
            "Is the premises occupied and drawing supply? From which point of connection?",
            "Does any order exist that the register missed (ask the subdivision office)?",
            "If the meter is in store, which meter is reporting under this number?",
        ]
        out["not_established"] = (
            "A reading from a meter that should be silent is a lead for a field "
            "check. It is not a finding of unauthorised use, and nothing here "
            "identifies who, if anyone, is drawing the supply.")
    return out


def listing(division: str | None = None, min_kwh: int = 0,
            include_explained: bool = True, limit: int = 25) -> dict:
    rows = [m for m in ROWS
            if (not division or m.division == division)
            and m.kwh_90d >= min_kwh
            and (include_explained or not m.explanation)]
    limit = max(1, min(limit, 100))
    selection = {
        "division": division or "all",
        "recording_in_window": len(rows),
        "explained_by_order_register": sum(1 for m in rows if m.explanation),
        "unexplained": sum(1 for m in rows if not m.explanation),
        "kwh_90d_unexplained": sum(m.kwh_90d for m in rows if not m.explanation),
    }
    return {
        # The run's totals are for every division. The selection's own counts
        # are beside them so a division's figures are never read off the run's.
        "all_divisions": TOTALS,
        "this_selection": selection,
        "window": f"{WINDOW_PERIODS[0]} to {WINDOW_PERIODS[-1]}",
        "filters_applied": {"division": division or "all", "min_kwh_90d": min_kwh,
                            "include_explained": include_explained, "limit": limit},
        "matching": len(rows),
        "meters": [_row(m) for m in rows[:limit]],
        "note": (
            "Temporarily disconnected accounts are not here; they are the "
            "illegal-restoration screen (getRestorationScreening). A row here is a "
            "meter the billing system believes dead and the head-end hears from. "
            "Explained rows are kept so the count of what the order register "
            "resolved stays visible; work the unexplained ones."),
    }


def one(consumer_no: str) -> dict | None:
    m = BY_NO.get(consumer_no.upper())
    return _row(m, detail=True) if m else None
