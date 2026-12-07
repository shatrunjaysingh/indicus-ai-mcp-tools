"""Self-check for services/recover_sample.py.

    python3 tests/test_recover_sample.py        # no dependencies
    python3 -m pytest tests/test_recover_sample.py   # the same checks, if pytest is installed

Three checks:

1. The generator is deterministic: two runs write the same bytes.
2. The arithmetic balances, read back from the files with a small reader here:
   every service line's billed = paid + its adjustments, each claim's totals are
   the sum of its lines, each 835's BPR total is the sum of its claim payments,
   SE counts its segments, the ISA is fixed-width. The paper-EOB spreadsheet
   balances too, except the planted short payment, by exactly its amount.
3. When the platform's Recover engine is on disk (RECOVER_PLATFORM_BACKEND, or a
   sibling checkout named agentic-platform-recover or agentic-platform), every
   file is read with the platform's own 835 and spreadsheet readers, priced
   against the fee schedules, and assessed by its variance engine: every planted
   line must come out as the manifest says (kind and amount), every other line
   paid correctly, and the leased-network lines must carry the hint naming
   Keystone's contract. Skipped, with a message, when the engine is not found.
"""

from __future__ import annotations

import csv
import io
import os
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services import recover_sample

_CACHE: dict[str, tuple[Path, dict]] = {}


def _generated() -> tuple[Path, dict]:
    if "data" not in _CACHE:
        out = Path(tempfile.mkdtemp(prefix="recover-sample-"))
        _CACHE["data"] = (out, recover_sample.generate(out))
    return _CACHE["data"]


def _cents(text: str) -> int:
    return int((Decimal(text or "0") * 100).to_integral_value())


# --- 1 ---------------------------------------------------------------------------------------


def test_deterministic() -> None:
    first, _ = _generated()
    second = Path(tempfile.mkdtemp(prefix="recover-sample-"))
    recover_sample.generate(second)
    names = sorted(str(p.relative_to(first)) for p in first.rglob("*") if p.is_file())
    assert names == sorted(str(p.relative_to(second)) for p in second.rglob("*") if p.is_file())
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


# --- 2 ---------------------------------------------------------------------------------------


def _segments(text: str) -> list[list[str]]:
    isa = text[text.find("ISA"):]
    assert len(isa) >= 106 and isa[3] == "*" and isa[104] == ":" and isa[105] == "~", "ISA width"
    return [s.strip().split("*") for s in text.split("~") if s.strip()]


def test_835s_balance() -> None:
    out, manifest = _generated()
    files = sorted(out.glob("*.835"))
    assert files and len(files) == sum(1 for f in manifest["files"] if f["kind"] == "x835")
    lines_seen = 0
    for path in files:
        segs = _segments(path.read_text())
        tags = [s[0] for s in segs]
        assert tags[:3] == ["ISA", "GS", "ST"] and tags[-3:] == ["SE", "GE", "IEA"], path.name
        st, se = tags.index("ST"), tags.index("SE")
        assert int(segs[se][1]) == se - st + 1, f"{path.name}: SE count"
        bpr_total = _cents(segs[tags.index("BPR")][2])
        claims: list[dict] = []
        line: dict | None = None
        for seg in segs:
            if seg[0] == "CLP":
                claims.append({"id": seg[1], "billed": _cents(seg[3]), "paid": _cents(seg[4]),
                               "pr": _cents(seg[5]), "lines": []})
                line = None
            elif seg[0] == "SVC":
                line = {"billed": _cents(seg[2]), "paid": _cents(seg[3]), "adj": 0, "pr": 0}
                claims[-1]["lines"].append(line)
            elif seg[0] == "CAS" and line is not None:
                for i in range(2, len(seg), 3):
                    if seg[i]:
                        amount = _cents(seg[i + 1])
                        line["adj"] += amount
                        if seg[1] == "PR":
                            line["pr"] += amount
        for cl in claims:
            where = f"{path.name} {cl['id']}"
            assert cl["lines"], where
            for ln in cl["lines"]:
                assert ln["billed"] == ln["paid"] + ln["adj"], f"{where}: line does not balance"
                lines_seen += 1
            assert cl["billed"] == sum(ln["billed"] for ln in cl["lines"]), f"{where}: CLP03"
            assert cl["paid"] == sum(ln["paid"] for ln in cl["lines"]), f"{where}: CLP04"
            assert cl["pr"] == sum(ln["pr"] for ln in cl["lines"]), f"{where}: CLP05"
        assert bpr_total == sum(cl["paid"] for cl in claims), f"{path.name}: BPR total"
    assert lines_seen > 300


def test_paper_eobs_balance_except_the_short_payment() -> None:
    out, manifest = _generated()
    short = {(i["patient_control"], i["line"]): i["expected_cents"]
             for cs in manifest["cases"] if cs["case"] == "short_payment" for i in cs["items"]}
    assert short
    seen: dict[str, int] = {}
    found_short = 0
    for row in csv.DictReader(io.StringIO((out / "remit_bayview_paper_eobs.csv").read_text())):
        seen[row["Account"]] = seen.get(row["Account"], 0) + 1
        key = (row["Account"], seen[row["Account"]])
        adjs = [part.strip() for part in row["Adjustments"].split(";") if part.strip()]
        amounts = {a.split(":")[0]: _cents(a.split(":")[1]) for a in adjs}
        gap = _cents(row["Billed"]) - _cents(row["Paid"]) - sum(amounts.values())
        pr = sum(v for k, v in amounts.items() if k.startswith("PR-"))
        assert _cents(row["Patient Resp"]) == pr, key
        if key in short:
            assert gap == short[key], f"{key}: the short payment should be off by exactly its amount"
            found_short += 1
        else:
            assert gap == 0, f"{key}: does not balance"
    assert found_short == len(short)


def test_manifest_totals() -> None:
    _, m = _generated()
    by_kind = m["totals"]["lines_by_expected_kind"]
    assert sum(by_kind.values()) == m["totals"]["lines"]
    assert 350 <= m["totals"]["lines"] <= 450
    e = m["expected_findings"]
    assert e["recoverable_cents"] == e["underpaid_cents"] + e["denied_cents"] + e["reduced_cents"]
    for cs in m["cases"]:
        assert cs["lines"] > 0, cs["case"]
    names = " ".join(p["name"] for p in m["payers"]).lower()
    for real in ("delta", "metlife", "cigna", "aetna", "guardian", "united", "blue cross", "bcbs"):
        assert real not in names, real


# --- 3 ---------------------------------------------------------------------------------------


def _backend() -> Path | None:
    env = os.environ.get("RECOVER_PLATFORM_BACKEND")
    candidates = [Path(env)] if env else []
    candidates += [ROOT.parent / "agentic-platform-recover" / "backend",
                   ROOT.parent / "agentic-platform" / "backend"]
    for path in candidates:
        if (path / "app" / "recover" / "x835.py").is_file():
            return path
    return None


def test_platform_engine_agrees(report=print) -> None:
    backend = _backend()
    if backend is None:
        report("SKIP  the platform's Recover engine was not found (set RECOVER_PLATFORM_BACKEND)")
        return
    sys.path.insert(0, str(backend))
    from app.recover import csvio, pricing, variance, x835

    out, m = _generated()
    contracts: list[pricing.Contract] = []
    payer_ids: dict[str, str] = {}
    for p in m["payers"]:
        payer_ids[p["payer_code"]] = payer_ids[p["name"]] = p["key"]
        if not p["contract"]:
            continue
        sheet = csvio.fee_schedule((out / p["contract"]["fee_schedule"]).read_text())
        assert not sheet.errors
        terms = tuple(pricing.FeeTerm(f"{p['key']}-{r['code']}", r["code_system"], r["code"], r["kind"],
                                      r["modifiers"], r["amount_cents"], r["percent_bp"], r["reference"])
                      for r in sheet.rows)
        k = p["contract"]
        contracts.append(pricing.Contract(p["key"], p["key"], k["name"], k["effective_from"],
                                          k["effective_to"], k["network"], terms=terms))

    rows = []  # (payer key, pcn, line no, variance.Line)
    for path in sorted(out.glob("*.835")):
        for r in x835.parse(path.read_text()):
            payer = payer_ids[r.payer_id]
            for cl in r.claims:
                for i, ln in enumerate(cl.lines, start=1):
                    rows.append((payer, cl.patient_control_number, i, variance.Line(
                        ln.code_system, ln.code, ln.modifiers, ln.units, ln.billed_cents, ln.paid_cents,
                        ln.allowed_cents, [a.as_dict() for a in ln.adjustments], cl.status,
                        ln.service_date, ln.remarks)))
    sheet = csvio.remittance_lines((out / "remit_bayview_paper_eobs.csv").read_text())
    assert not sheet.errors, sheet.errors
    seen: dict[str, int] = {}
    for r in sheet.rows:
        pcn = r["patient_control"]
        seen[pcn] = seen.get(pcn, 0) + 1
        status = "4" if r["status"].lower() in ("denied", "4") else ""
        rows.append((payer_ids[r["payer"]], pcn, seen[pcn], variance.Line(
            r["code_system"], r["code"], r["modifiers"], r["units"], r["billed_cents"], r["paid_cents"],
            r["allowed_cents"], r["adjustments"], status, r["service_date"], r["remarks"])))
    assert len(rows) == m["totals"]["lines"], "every line was read"

    planted = {(i["patient_control"], i["line"]): (cs["case"], i)
               for cs in m["cases"] for i in cs["items"]}
    money = {"underpaid": 0, "denied": 0, "reduced": 0}
    for payer, pcn, n, line in rows:
        contract = pricing.contract_for(contracts, payer, line.service_date)
        expected = pricing.expected_allowed(
            contract, payer_label=payer, code=line.code, modifiers=line.modifiers, units=line.units,
            billed_cents=line.billed_cents, service_date=line.service_date)
        got = variance.assess(line, expected)
        case, item = planted.get((pcn, n), ("", {"expected_kind": "paid_correctly", "expected_cents": 0}))
        where = f"{pcn} line {n} {line.code} ({case or 'ordinary'})"
        assert got.kind == item["expected_kind"], f"{where}: engine says {got.kind}"
        if got.kind != "paid_correctly":
            assert got.recoverable_cents == item["expected_cents"], (
                f"{where}: engine {got.recoverable_cents}, manifest {item['expected_cents']}")
        if got.kind in money:
            money[got.kind] += got.recoverable_cents or 0
        if case == "leased_network":
            others = [(c.name, pricing.expected_allowed(
                c, payer_label="", code=line.code, modifiers="", units=1, billed_cents=line.billed_cents,
                service_date=line.service_date)) for c in contracts if c is not contract]
            hint = variance.network_hint(got.allowed_cents, others)
            assert "Keystone" in hint, f"{where}: no leased-network hint ({hint!r})"
    e = m["expected_findings"]
    assert money == {"underpaid": e["underpaid_cents"], "denied": e["denied_cents"],
                     "reduced": e["reduced_cents"]}, money
    report(f"ok    the platform engine ({backend}) agrees on all {len(rows)} lines")


# --- 4: payer policies and the X-ray check's images ------------------------------------------


def test_every_clinical_denial_has_the_payers_policy() -> None:
    import json

    out, m = _generated()
    policies = json.loads((out / "policies.json").read_text())
    assert m["policies"]["count"] == len(policies)
    have = {(p["payer"], code) for p in policies for code in p["codes"]}
    for cs in m["cases"]:
        if cs["expected_kind"] not in ("denied", "reduced"):
            continue
        for it in cs["items"]:
            payer = next(pp["name"] for pp in m["payers"] if it["file"].startswith(pp["key"] + "_")
                         or it["file"] == f"remit_{pp['key']}_paper_eobs.csv")
            assert (payer, it["code"]) in have, (cs["case"], payer, it["code"])
    refs = [p["reference"] for p in policies]
    assert len(refs) == len(set(refs)), "references are unique"
    assert m["policies"]["stale"] == ["Harborline Dental Plan: Periodontal scaling and root planing"]


def test_sample_images_are_present_and_planted_on_real_claims() -> None:
    out, m = _generated()
    claims = {it["patient_control"] for cs in m["cases"] for it in cs["items"]}
    assert len(m["images"]) == 6
    for img in m["images"]:
        assert (out / "images" / img["file"]).is_file(), img["file"]
        assert img["claim_ref"] in claims, img
    assert (out / "images" / "bw_19.jpg").read_bytes() == (out / "images" / "bw_19_copy.jpg").read_bytes()


def test_platform_xray_check_agrees(report=print) -> None:
    from datetime import date

    backend = _backend()
    try:
        if backend is None:
            raise ImportError
        import PIL  # noqa: F401  the X-ray check reads pictures with Pillow

        sys.path.insert(0, str(backend))
        from app.recover import imaging
    except ImportError:
        report("SKIP  the platform's X-ray check was not found (or Pillow is missing)")
        return
    out, m = _generated()
    prior: list[dict] = []
    for img in m["images"]:
        got = imaging.check((out / "images" / img["file"]).read_bytes(), kind=img["kind"], code=img["code"],
                            tooth=img["tooth"], claim_ref=img["claim_ref"],
                            service_date=date.fromisoformat(img["service_date"]), prior=prior)
        codes = {c["code"] for c in got["checks"]}
        assert got["verdict"] == img["expect"], (img["file"], got["verdict"], codes)
        assert not img["check"] or img["check"] in codes, (img["file"], codes)
        prior.append({"id": img["file"], "sha256": got["sha256"], "dhash": got["dhash"],
                      "claim_ref": img["claim_ref"], "tooth": img["tooth"], "created_at": ""})
    report(f"ok    the platform's X-ray check agrees on all {len(m['images'])} sample images")


def test_guide_page() -> None:
    try:
        from fastapi.testclient import TestClient
    except ImportError:
        print("SKIP  FastAPI is not installed")
        return
    from services import recover_api

    out, _ = _generated()
    old = recover_sample.OUT
    recover_api.S.OUT = out
    try:
        c = TestClient(recover_api.app)
        page = c.get("/guide").text
        for want in ("Bright Smile Dental", "Payer policies", "check again", "bw_19_copy.jpg", "$7,390.44"):
            assert want in page, want
        assert c.get("/images/bw_19.jpg").headers["content-type"] == "image/jpeg"
        assert c.get("/files/policies.json").status_code == 200
        assert c.get("/files/..%2Fmanifest.json").status_code == 404
        assert c.get("/images/secret.jpg").status_code == 404
    finally:
        recover_api.S.OUT = old


def test_api_agrees_with_the_manifest() -> None:
    try:
        from fastapi.testclient import TestClient
    except ImportError:
        print("SKIP  FastAPI is not installed")
        return
    from services import recover_api

    out, m = _generated()
    old = recover_sample.OUT
    recover_api.S.OUT = out
    try:
        c = TestClient(recover_api.app)
        assert c.get("/claims", params={"limit": 500}).json()["count"] == m["totals"]["claims"]
        for cs in m["cases"]:
            for it in cs["items"]:
                claim = c.get(f"/claims/{it['patient_control']}").json()
                ln = claim["lines"][it["line"] - 1]
                assert claim["remittance_file"] == it["file"], it
                assert (ln["code"], ln["expected_finding"], ln["expected_recoverable_cents"]) == (
                    it["code"], it["expected_kind"], it["expected_cents"]), it
        ops = {o["operationId"] for p in c.get("/openapi.json").json()["paths"].values() for o in p.values()}
        assert {"listClaims", "getClaim", "listPayerPolicies", "listSampleImages"} <= ops
    finally:
        recover_api.S.OUT = old


def main() -> int:
    failed = 0
    for name, fn in sorted((n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)):
        try:
            fn()
            print(f"PASS  {name}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL  {name}: {exc}")
    print("all checks passed" if not failed else f"{failed} check(s) failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
