"""Referrals: the actions the DISCOM agents take on a consumer.

Everything else the DISCOM tools do is reading. These are the writes that
touch a person: a consumer referred to the vigilance wing (theft), a
temporarily disconnected account referred for a field verification of an
illegal restoration, a recovery step raised on a TD account. In a DISCOM
each is an entry in a queue; here they are one register under
SAMPLE_STATE_DIR, by kind.

The platform's Advocate step runs before each call lands (the acting agent's
referral is argued against by a second agent, a referee rules, and the
action may come down the kind's ladder). The referral therefore carries
`exchange_ref`, the platform's record of that exchange, `action_requested`
beside `action` when they differ, and `objection_kinds`: the kinds of
objection that stood, which the outcome register later scores.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import discom_td as td
import discom_theft as theft

#: The kinds of objection an Advocate raises, shared by every pack agent's
#: Advocate so the outcome register can score them.
OBJECTION_KINDS = [
    "documented_reason", "prior_check", "payments", "meter_fault", "document",
    "area_loss", "statistical", "authorised_change", "absence", "other",
]

#: Each kind of referral: its ladder top to bottom (the platform's Advocate
#: ladder is this list), what each step means, and who may be referred.
KINDS: dict[str, dict] = {
    "inspection": {
        "label": "vigilance queue",
        "ladder": ["INSPECT_URGENT", "INSPECT_ROUTINE", "METER_TEST", "MONITOR", "NO_ACTION"],
        "meaning": {
            "INSPECT_URGENT": "Vigilance inspection this week; physical evidence plus corroborating signals",
            "INSPECT_ROUTINE": "Vigilance inspection in the routine run; evidence not yet conclusive",
            "METER_TEST": "Meter test before any accusation; the pattern is consistent with a defective meter",
            "MONITOR": "Watch the next two billing cycles; no visit",
            "NO_ACTION": "Closed with the reason recorded; no visit",
        },
        "lookup": lambda no: theft.BY_NO.get(no),
        "who": "a consumer the screening knows",
    },
    "verification": {
        "label": "restoration verification queue",
        "ladder": ["VERIFY_URGENT", "VERIFY_ROUTINE", "RECONCILE_RECORDS", "NO_ACTION"],
        "meaning": {
            "VERIFY_URGENT": "Field verification this week: supply found live at a disconnected premises with no order",
            "VERIFY_ROUTINE": "Field verification in the routine run",
            "RECONCILE_RECORDS": "Fix the records first: an order or reconnection exists that the systems disagree about",
            "NO_ACTION": "Closed with the reason recorded; no visit",
        },
        "lookup": lambda no: td.BY_NO.get(no),
        "who": "a temporarily disconnected account",
    },
    "recovery": {
        "label": "recovery actions",
        "ladder": ["PD_REVIEW", "FIELD_VISIT", "NOTICE", "NO_ACTION"],
        "meaning": {
            "PD_REVIEW": "Refer for permanent disconnection review; the connection is to be closed",
            "FIELD_VISIT": "Recovery visit to the premises",
            "NOTICE": "A notice; no visit",
            "NO_ACTION": "Closed with the reason recorded",
        },
        "lookup": lambda no: td.BY_NO.get(no),
        "who": "a temporarily disconnected account",
    },
}
#: The theft agent's ladder, kept under its old name.
LADDER = KINDS["inspection"]["ladder"]
MEANING = KINDS["inspection"]["meaning"]


@dataclass
class Referral:
    referral_id: str
    kind: str
    consumer_no: str
    division: str
    action: str
    action_requested: str
    grounds: str
    referred_by: str
    exchange_ref: str
    objection_kinds: list[str]
    referred_at: str


def _store_path() -> Path:
    base = Path(os.environ.get("SAMPLE_STATE_DIR",
                               Path(__file__).resolve().parent.parent / "state"))
    return base / "discom-referrals.json"


def _read() -> list[dict]:
    path = _store_path()
    if not path.exists():
        return []
    try:
        rows = list(json.loads(path.read_text()))
    except (json.JSONDecodeError, OSError):
        return []
    for r in rows:  # rows written before kinds and objection kinds existed
        r.setdefault("kind", "inspection")
        r.setdefault("objection_kinds", [])
    return rows


def _kinds_list(value: str | list | None) -> list[str]:
    if not value:
        return []
    items = value if isinstance(value, list) else str(value).split(",")
    return [k.strip().lower() for k in items if k.strip().lower() in OBJECTION_KINDS]


def refer(kind: str, consumer_no: str, action: str, grounds: str, referred_by: str = "",
          exchange_ref: str = "", action_requested: str = "",
          objection_kinds: str | list | None = None) -> dict:
    """Enter the referral. Raises ValueError on an unknown kind, consumer or action."""
    spec = KINDS.get(kind)
    if spec is None:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}; got {kind!r}")
    ladder = spec["ladder"]
    no = consumer_no.strip().upper()
    c = spec["lookup"](no)
    if c is None:
        raise ValueError(f"No such account {no}; a referral names {spec['who']}.")
    act = action.strip().upper().replace(" ", "_")
    if act not in ladder:
        raise ValueError(f"action must be one of {', '.join(ladder)}; got {action!r}")
    requested = (action_requested or act).strip().upper().replace(" ", "_")
    if requested not in ladder:
        raise ValueError(f"action_requested must be one of {', '.join(ladder)}; got {action_requested!r}")
    if not grounds.strip():
        raise ValueError("grounds are required: what on the record led to this action.")
    rows = _read()
    now = datetime.now(UTC)
    row = Referral(
        referral_id=f"REF-{now.strftime('%y%m%d')}-{len(rows) + 1:04d}", kind=kind,
        consumer_no=no, division=c.division, action=act, action_requested=requested,
        grounds=grounds.strip(), referred_by=referred_by.strip(), exchange_ref=exchange_ref.strip(),
        objection_kinds=_kinds_list(objection_kinds),
        referred_at=now.isoformat(timespec="seconds"),
    )
    rows.append(asdict(row))
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=1))
    return {
        "referral": asdict(row),
        "action_meaning": spec["meaning"][act],
        "came_down_from": requested if requested != act else None,
        "note": (f"Entered in the {spec['label']}. A referral is a decision to look, never a "
                 "finding; what is found is found at the premises by an authorised officer."),
    }


def listing(kind: str, division: str | None = None, limit: int = 25) -> dict:
    spec = KINDS[kind]
    rows = [r for r in _read() if r["kind"] == kind]
    if division:
        rows = [r for r in rows if r["division"].lower() == division.lower()]
    rows.sort(key=lambda r: (r["referred_at"], r["referral_id"]), reverse=True)
    return {
        "kind": kind,
        "matched": len(rows),
        "filters_applied": {"division": division or "all"},
        "referrals": rows[: max(1, min(limit, 100))],
        "ladder": spec["ladder"],
        "action_meaning": spec["meaning"],
    }


def latest_for(consumer_no: str, kind: str | None = None) -> dict | None:
    """The consumer's most recent referral (of a kind), for the outcome register."""
    rows = [r for r in _read() if r["consumer_no"] == consumer_no.upper()
            and (kind is None or r["kind"] == kind)]
    return max(rows, key=lambda r: (r["referred_at"], r["referral_id"])) if rows else None
