"""Inspection referrals: the action the Theft agent takes on a consumer.

Everything else the theft tools do is reading. This is the one write that
touches a person: a consumer is referred to the vigilance wing with an action
(inspect urgently, inspect in the routine run, test the meter, monitor, or no
action with the reason) and the grounds for it. In a DISCOM this is the entry
in the vigilance queue; here it is a register under SAMPLE_STATE_DIR.

The platform's Advocate step runs before this call lands (the acting agent's
referral is argued against by a second agent, and the action may come down a
step). The referral therefore carries `exchange_ref`, the platform's record
of that exchange, and `action_requested` beside `action` when they differ.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import discom_theft as theft

#: Top to bottom. The platform's Advocate ladder for this tool is this list.
LADDER = ["INSPECT_URGENT", "INSPECT_ROUTINE", "METER_TEST", "MONITOR", "NO_ACTION"]
MEANING = {
    "INSPECT_URGENT": "Vigilance inspection this week; physical evidence plus corroborating signals",
    "INSPECT_ROUTINE": "Vigilance inspection in the routine run; evidence not yet conclusive",
    "METER_TEST": "Meter test before any accusation; the pattern is consistent with a defective meter",
    "MONITOR": "Watch the next two billing cycles; no visit",
    "NO_ACTION": "Closed with the reason recorded; no visit",
}


@dataclass
class Referral:
    referral_id: str
    consumer_no: str
    division: str
    action: str
    action_requested: str
    grounds: str
    referred_by: str
    exchange_ref: str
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
        return list(json.loads(path.read_text()))
    except (json.JSONDecodeError, OSError):
        return []


def refer(consumer_no: str, action: str, grounds: str, referred_by: str = "",
          exchange_ref: str = "", action_requested: str = "") -> dict:
    """Enter the referral. Raises ValueError on an unknown consumer or action."""
    no = consumer_no.strip().upper()
    c = theft.BY_NO.get(no)
    if c is None:
        raise ValueError(f"No screened consumer {no}; a referral names a consumer the screening knows.")
    act = action.strip().upper().replace(" ", "_")
    if act not in LADDER:
        raise ValueError(f"action must be one of {', '.join(LADDER)}; got {action!r}")
    requested = (action_requested or act).strip().upper().replace(" ", "_")
    if requested not in LADDER:
        raise ValueError(f"action_requested must be one of {', '.join(LADDER)}; got {action_requested!r}")
    if not grounds.strip():
        raise ValueError("grounds are required: what on the record led to this action.")
    rows = _read()
    now = datetime.now(UTC)
    row = Referral(
        referral_id=f"REF-{now.strftime('%y%m%d')}-{len(rows) + 1:04d}",
        consumer_no=no, division=c.division, action=act, action_requested=requested,
        grounds=grounds.strip(), referred_by=referred_by.strip(), exchange_ref=exchange_ref.strip(),
        referred_at=now.isoformat(timespec="seconds"),
    )
    rows.append(asdict(row))
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=1))
    return {
        "referral": asdict(row),
        "action_meaning": MEANING[act],
        "came_down_from": requested if requested != act else None,
        "note": ("Entered in the vigilance queue. A referral is a decision to look, never a "
                 "finding of theft; what is found is found at the premises by an authorised "
                 "officer and recorded with recordInspectionOutcome."),
    }


def listing(division: str | None = None, limit: int = 25) -> dict:
    rows = _read()
    if division:
        rows = [r for r in rows if r["division"].lower() == division.lower()]
    rows.sort(key=lambda r: (r["referred_at"], r["referral_id"]), reverse=True)
    return {
        "matched": len(rows),
        "filters_applied": {"division": division or "all"},
        "referrals": rows[: max(1, min(limit, 100))],
        "ladder": LADDER,
        "action_meaning": MEANING,
    }
