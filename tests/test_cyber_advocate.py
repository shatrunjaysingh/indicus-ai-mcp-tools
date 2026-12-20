"""The cyber pack's Employee Advocate: the account actions carry the platform's
exchange, and the pack declares a ladder of tools."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))
sys.path.insert(0, str(ROOT / "seeds"))
sys.path.insert(0, str(ROOT))

import cyber as seed  # noqa: E402
from cyber_api import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def test_disable_user_records_the_exchange_when_the_platform_puts_it() -> None:
    client = TestClient(app)
    r = client.post("/response/disable-user", json={
        "username": "s.joshi", "reason": "Leaver still signing in.",
        "exchange_ref": "EX-1", "action_requested": "disableUser", "objection_kinds": "prior_check"})
    assert r.status_code == 200, r.text
    assert r.json()["detail"]["exchange_ref"] == "EX-1" and r.json()["detail"]["objection_kinds"] == ["prior_check"]
    plain = client.post("/response/revoke-sessions", json={"username": "s.joshi", "reason": "x"}).json()
    assert "exchange_ref" not in plain["detail"]


def test_the_employee_advocate_is_the_acting_agents_reads_and_the_ladder_is_tools() -> None:
    by = {a[0]: a for a in seed.AGENTS}
    methods = {t["name"]: t["method"] for t in seed.TOOLS}
    advocate = by["advocate"]
    assert all(methods[n] == "GET" for n in advocate[4])
    for key, adv in seed.ADVOCATE.items():
        assert adv["agent"] == "advocate" and set(advocate[4]) <= set(by[key][4]), key
        g = adv["gated_tools"]["disableUser"]
        assert g["action"] is None and g["ladder"] == ["disableUser", "revokeSessions", "NO_ACTION"]
        assert all(rung == "NO_ACTION" or methods[rung] == "POST" for rung in g["ladder"])
        assert "other side" in by[key][5].lower()
    skill = (ROOT / "skills" / "cyber-employee-advocate.md").read_text()
    assert "not the proposed action" in " ".join(skill.split())
