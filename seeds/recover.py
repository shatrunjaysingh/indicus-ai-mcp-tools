"""Seed the Dental AI demo: Bright Smile Dental's payers, contracts, fee schedules, 90 days of
remittances, the payers' own policies, and six claim images run through the X-ray check.

    docker compose exec mcp-tools python seeds/recover.py      # on a deployment
    .venv/bin/python seeds/recover.py                          # on a laptop

Everything goes in through the platform's Dental AI API as demo@example.com, the
way a billing team would put it in: payers, a contract per payer with its
effective dates, each contract's fee schedule, then the remittances (X12 835s,
and one spreadsheet of paper EOBs). Dental AI assesses each line as it arrives.

The files come from services/recover_sample.py and live in data/recover/
(gitignored, like every generated fixture here). If that folder has no
manifest.json the seed writes it first, with the generator's defaults.

Safe to re-run: payers and contracts are found by name before anything is
created, a fee schedule re-uploaded replaces itself, and the platform recognises
a remittance file it has already taken in.

Dental AI is sold separately and is off for a new organisation. If it is off, this
stops and says so; turning it on is a platform administrator's decision.

    PLATFORM_API_URL     the platform being seeded (default http://127.0.0.1:8000/api/v1)
    RECOVER_WORKSPACE    the workspace name (default "Recover — Bright Smile Dental")
    SEED_EMAIL           who signs in (default demo@example.com); the workspace is
    SEED_PASSWORD        created in that account's organisation, so a client demo can
                         be built under your own login, named for the client
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import date
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

API = os.environ.get("PLATFORM_API_URL", "http://127.0.0.1:8000/api/v1")
WORKSPACE_NAME = os.environ.get("RECOVER_WORKSPACE", "Recover — Bright Smile Dental")
DATA = Path(__file__).resolve().parents[1] / "data" / "recover"
DEMO_EMAIL = os.environ.get("SEED_EMAIL", "demo@example.com")
DEMO_PASSWORD = os.environ.get("SEED_PASSWORD", "demo-password-1234")


def _usd(cents: int | None) -> str:
    return "—" if cents is None else f"${cents / 100:,.2f}"


def _manifest() -> dict:
    global DATA
    from services import recover_sample

    have = DATA
    DATA = recover_sample.ready(DATA)
    if DATA != have:
        print(f"   {have} is incomplete and read-only; using the sample written to {DATA}")
    return json.loads((DATA / "manifest.json").read_text())


def _feature_off(resp: httpx.Response) -> bool:
    if resp.status_code != 403:
        return False
    try:
        detail = str(resp.json().get("detail", ""))
    except ValueError:
        detail = resp.text
    return "not enabled" in detail.lower()


def _feature_message() -> None:
    print(
        "\n   Dental AI is not enabled for the demo organisation.\n"
        "   It is sold separately and is off for every organisation until it is switched on.\n"
        f"   A platform administrator must turn the Dental AI feature on for the organisation\n"
        f"   {DEMO_EMAIL} belongs to: Administration -> Features -> that organisation ->\n"
        "   Dental AI: On (or PUT /entitlements/organizations/{id} {\"features\": {\"recover\": true}}\n"
        "   as a platform administrator). Then re-run this seed. Nothing was changed apart from\n"
        "   the workspace, which a re-run reuses."
    )


async def _policies(c: httpx.AsyncClient, payer_ids: dict[str, str]) -> bool:
    """Each payer's policies from policies.json, found by payer and title before anything is made."""
    have = await c.get("/recover/policies")
    if have.status_code == 404:
        return False
    known = {(p["payer_id"], p["title"]): p for p in have.json()["policies"]}
    for pol in json.loads((DATA / "policies.json").read_text()):
        payer_id = payer_ids.get(pol["payer_key"])
        if not payer_id:
            continue
        body = {k: pol[k] for k in ("title", "reference", "codes", "criteria", "excerpt",
                                    "effective_from", "reviewed_on")}
        if pol.get("source_url"):
            body["source_url"] = pol["source_url"]
        found = known.get((payer_id, pol["title"]))
        if found:
            r = await c.patch(f"/recover/policies/{found['id']}", json=body)
            action = "reused, updated"
        else:
            r = await c.post("/recover/policies", json={**body, "payer_id": payer_id})
            action = "created"
        if r.status_code not in (200, 201):
            print(f"   {pol['payer']}: {pol['title']}: {r.status_code} {r.text[:200]}")
            continue
        stale = "  (check again: last checked over a year ago)" if r.json().get("stale") else ""
        print(f"   {pol['payer']:<32} {pol['reference']:<11} {pol['title']:<40} {action}{stale}")
    return True


async def _images(c: httpx.AsyncClient, manifest: dict, payer_ids: dict[str, str]) -> bool:
    """Each sample image checked in order: the copy of bw_19.jpg is caught because bw_19.jpg
    was checked first. The X-ray check keeps fingerprints, not pictures."""
    have = await c.get("/recover/images", params={"limit": 500})
    if have.status_code == 404:
        return False
    # Checked once per workspace: checked again, every one of them is an image already sent.
    done = {i["file_name"] for i in have.json()["images"]}
    if any(img["file"] in done for img in manifest.get("images", [])):
        print("   the sample images were checked before; see Dental AI → X-ray check → Recent checks")
        return True
    by_name = {p["name"]: p["key"] for p in manifest["payers"]}
    for img in manifest.get("images", []):
        path = DATA / "images" / img["file"]
        if not path.is_file():
            print(f"   {img['file']}: missing (re-run services/recover_sample.py)")
            continue
        media = "image/png" if path.suffix == ".png" else "image/jpeg"
        form = {"kind": img["kind"], "code": img["code"], "tooth": img["tooth"],
                "claim_ref": img["claim_ref"], "service_date": img["service_date"],
                "payer_id": payer_ids.get(by_name.get(img["payer"], ""), ""), "review": "false"}
        r = await c.post("/recover/images/check", data=form,
                         files={"file": (path.name, path.read_bytes(), media)})
        if r.status_code == 404:
            return False
        if r.status_code != 201:
            print(f"   {img['file']}: {r.status_code} {r.text[:200]}")
            continue
        got = r.json()
        codes = {x["code"] for x in got["checks"]}
        ok = got["verdict"] == img["expect"] and (not img["check"] or img["check"] in codes)
        print(f"   {img['file']:<22} {got['verdict']:<6} {'as expected' if ok else 'expected ' + img['expect'] + ' ' + img['check']}")
    return True


async def main() -> int:
    manifest = _manifest()
    async with httpx.AsyncClient(base_url=API, timeout=120) as c:
        login = await c.post("/auth/login", json={
            "email": DEMO_EMAIL, "password": DEMO_PASSWORD})
        if login.status_code != 200:
            print(f"Could not log in as {DEMO_EMAIL} ({login.status_code}).")
            print("Sign in as yourself instead: SEED_EMAIL=you@example.com SEED_PASSWORD=... ,")
            print("or create the demo account from the platform repository:")
            print("  docker compose -f docker-compose.prod.yml exec api python scripts/seed.py")
            return 1
        auth = login.json()
        c.headers.update({"Authorization": f"Bearer {auth['access_token']}"})
        c.headers["X-Workspace-Id"] = auth["default_workspace_id"]

        # --- 0. workspace ---
        existing = (await c.get("/workspaces")).json()
        found = next((w for w in existing if w["name"] == WORKSPACE_NAME), None)
        if found:
            workspace = found["id"]
            print(f"0. Reusing workspace '{WORKSPACE_NAME}'")
        else:
            created = await c.post("/workspaces", json={"name": WORKSPACE_NAME})
            if created.status_code not in (200, 201):
                print("   could not create the workspace:", created.text[:200])
                return 1
            workspace = created.json()["id"]
            print(f"0. Created workspace '{WORKSPACE_NAME}'")
        c.headers["X-Workspace-Id"] = workspace

        probe = await c.get("/recover/settings")
        if _feature_off(probe):
            _feature_message()
            return 2
        if probe.status_code != 200:
            print(f"   /recover/settings answered {probe.status_code}: {probe.text[:300]}")
            return 1

        # Every patient here is made up: mark the workspace as test data only, which
        # is what lets patient-data imports in without a BAA (Dental AI → Settings
        # → Compliance). A real practice records its BAA instead.
        marked = await c.put("/recover/compliance", json={"test_data_only": True})
        if marked.status_code == 200:
            print("   Marked as test data only (synthetic patients; no BAA needed)")
        elif marked.status_code != 404:  # an older platform without compliance
            print(f"   could not mark the workspace as test data: {marked.text[:200]}")
            return 1

        # --- 1. payers ---
        print("\n1. Payers")
        payers = {p["name"]: p for p in (await c.get("/recover/payers")).json()["payers"]}
        by_code = {p["payer_code"].upper(): p for p in payers.values() if p.get("payer_code")}
        payer_ids: dict[str, str] = {}
        for p in manifest["payers"]:
            if not p["contract"]:
                # No agreement with this one: it arrives with its first remittance, and its
                # lines wait for a contract. That is the point of it.
                continue
            have = payers.get(p["name"]) or by_code.get(p["payer_code"].upper())
            if have:
                payer_ids[p["key"]] = have["id"]
                print(f"   {p['name']:<34} reused")
                continue
            made = await c.post("/recover/payers", json={
                "name": p["name"], "payer_code": p["payer_code"], "aliases": [p["name"].upper()],
                "appeal_window_days": p["appeal_window_days"],
                "corrected_claim_window_days": p["appeal_window_days"],
                "channels": p["channels"], "notes": f"Remittances: {p['remittances']}."})
            if _feature_off(made):
                _feature_message()
                return 2
            if made.status_code != 201:
                print(f"   {p['name']}: {made.status_code} {made.text[:200]}")
                return 1
            payer_ids[p["key"]] = made.json()["id"]
            print(f"   {p['name']:<34} created")

        # --- 2. contracts and fee schedules ---
        print("\n2. Contracts and fee schedules")
        contracts = {k["name"]: k for k in (await c.get("/recover/contracts")).json()["contracts"]}
        for p in manifest["payers"]:
            k = p["contract"]
            if not k:
                continue
            want = {"effective_from": k["effective_from"], "effective_to": k["effective_to"]}
            have = contracts.get(k["name"])
            if have:
                contract_id = have["id"]
                if any(str(have.get(f) or "") != v for f, v in want.items()):
                    await c.patch(f"/recover/contracts/{contract_id}", json=want)
                    action = "reused, dates updated"
                else:
                    action = "reused"
            else:
                made = await c.post("/recover/contracts", json={
                    "payer_id": payer_ids[p["key"]], "name": k["name"], "network": k["network"],
                    "status": "active", **want})
                if made.status_code != 201:
                    print(f"   {k['name']}: {made.status_code} {made.text[:200]}")
                    return 1
                contract_id = made.json()["id"]
                action = "created"
            fees = DATA / k["fee_schedule"]
            up = await c.post(f"/recover/contracts/{contract_id}/fees",
                              files={"file": (fees.name, fees.read_bytes(), "text/csv")},
                              data={"replace": "true"})
            if up.status_code != 200:
                print(f"   {k['name']}: fee upload {up.status_code} {up.text[:200]}")
                return 1
            counts = up.json()["import"].get("counts", {})
            print(f"   {k['name']:<44} {action}; {k['effective_from']} to {k['effective_to']}; fees "
                  f"+{counts.get('added', 0)} ~{counts.get('updated', 0)} -{counts.get('removed', 0)}")

        # --- 3. remittances ---
        print("\n3. Remittances")
        totals = {"new": 0, "duplicate": 0, "lines": 0}
        for f in manifest["files"]:
            path = DATA / f["file"]
            media = "text/csv" if f["kind"] == "remit_csv" else "text/plain"
            up = await c.post("/recover/imports", files={"file": (path.name, path.read_bytes(), media)})
            if up.status_code != 201:
                print(f"   {path.name}: {up.status_code} {up.text[:200]}")
                return 1
            imp = up.json()["import"]
            if imp.get("status") == "duplicate":
                totals["duplicate"] += 1
                continue
            totals["new"] += 1
            totals["lines"] += int((imp.get("counts") or {}).get("lines", 0))
            if imp.get("errors"):
                print(f"   {path.name}: {len(imp['errors'])} rows not read: {imp['errors'][:3]}")
        print(f"   {totals['new']} files taken in ({totals['lines']} lines), "
              f"{totals['duplicate']} already there")

        # --- 4. Dental AI's agents and skills ---
        print("\n4. Dental AI setup")
        setup = await c.post("/recover/setup")
        if setup.status_code == 200:
            body = setup.json()
            made = body.get("created") or []
            print(f"   agents: {', '.join((body.get('agents') or {}).keys()) or 'none'}"
                  f"{'; created ' + ', '.join(made) if made else '; already in place'}")
        else:
            print(f"   setup answered {setup.status_code}: {setup.text[:200]}  (the queue works without it)")

        # --- 5. leak audit ---
        first_paid = min(date.fromisoformat(i["paid_date"]) for cs in manifest["cases"] for i in cs["items"])
        days = max(120, (date.today() - first_paid).days + 14)
        audit = await c.get("/recover/reports/leak-audit", params={"days": days})
        if audit.status_code != 200:
            print(f"\n   leak audit answered {audit.status_code}: {audit.text[:200]}")
            return 1
        a = audit.json()
        e = manifest["expected_findings"]
        print(f"\n5. Leak audit, last {days} days")
        print(f"   lines {a['lines']}   billed {_usd(a['billed_cents'])}   paid {_usd(a['paid_cents'])}")
        print(f"   by kind: {', '.join(f'{k} {v}' for k, v in sorted(a['by_kind'].items()))}")
        rows = [("underpaid", a["underpaid_cents"], e["underpaid_cents"]),
                ("denied", a["denied_cents"], e["denied_cents"]),
                ("reduced", a["reduced_cents"], e["reduced_cents"]),
                ("recoverable", a["recoverable_cents"], e["recoverable_cents"])]
        for label, got, want in rows:
            flag = "" if got == want else f"   <-- manifest expects {_usd(want)}"
            print(f"   {label:<12} {_usd(got):>11}{flag}")
        print(f"   likely to come back {_usd(a['likely_recovery_cents'])}; "
              f"annualised {_usd(a['annualised_cents'])}")
        for g in a.get("gaps", []):
            print(f"   held: {g['lines']} line(s) missing {g['missing']}")
        if all(got == want for _, got, want in rows):
            print("   matches manifest.json")
        else:
            print("   differs from manifest.json: another import in this workspace, a changed tolerance,\n"
                  "   or a finding someone already worked. Seed into a fresh RECOVER_WORKSPACE to compare.")

        # --- 6. payer policies (answered with the payer's own words) ---
        print("\n6. Payer policies")
        if not await _policies(c, payer_ids):
            print("   this platform has no payer policies yet (an older Dental AI); skipped")

        # --- 7. X-ray check: the sample images, as a billing coordinator would check them ---
        print("\n7. X-ray check")
        if not await _images(c, manifest, payer_ids):
            print("   this platform has no X-ray check yet (an older Dental AI); skipped")

        print(f"\nDone. Workspace: {WORKSPACE_NAME}. Script: docs/DEMO-RECOVER.md")
        return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
