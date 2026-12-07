# ruff: noqa: E501 — the guide page is prose and markup, one piece per line.
"""Dental AI's sample practice, published (served at /recover on docs.indicus-ai.com).

Bright Smile Dental is fictional: two offices, five fictional payers, 90 days of
remittances with known problems planted (services/recover_sample.py), each payer's
own clinical policies, and six claim images for the X-ray check. A prospect or a
tester downloads the files here and loads them into Dental AI, or reads what each
one should produce. Nothing here is real and nothing here changes anything.

For people: /recover/guide (the test-data guide) and /recover/docs (this API).
For agents: every route below with an operation_id is also an MCP tool on this
server, named recover_{operationId} (recover_listClaims, recover_getClaim…).
These read the *sample* practice; the platform's own Dental AI tools
(recover_summary, recover_payer_policies…) read a workspace's live findings.

    GET /recover/practice                  the practice, its totals, what Dental AI should find
    GET /recover/payers                    payers, contracts, remittance channel
    GET /recover/payers/{key}/fee-schedule contracted fee per CDT code
    GET /recover/claims                    claims, filtered by payer, code, problem, status
    GET /recover/claims/{claim}            one claim's lines, adjustments, remarks, expected finding
    GET /recover/problems                  the planted problems and their expected amounts
    GET /recover/policies                  each payer's clinical policies, by payer or code
    GET /recover/images                    sample images and the X-ray check result each should get
    GET /recover/remittances               the remittance files and where to download them

Downloads (not tools): /recover/manifest.json, /recover/files/{name}, /recover/images/{name}.
"""

from __future__ import annotations

import functools
import json
import threading
from html import escape as e
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

try:
    from services import recover_sample as S
except ImportError:  # run from services/ as a script directory
    import recover_sample as S

app = FastAPI(title="Dental AI sample practice: Bright Smile Dental (demo)", description=__doc__, version="1.0.0",
              openapi_tags=[{"name": "Practice"}, {"name": "Claims and remittances"},
                            {"name": "Payer policies"}, {"name": "X-ray check"}])

_lock = threading.Lock()


def folder() -> Path:
    """The generated sample (data/ is not committed, and is read-only on a deployment)."""
    with _lock:
        return S.ready(S.OUT)


def manifest() -> dict:
    return json.loads((folder() / "manifest.json").read_text())


def _file(folder: Path, name: str, allowed: set[str]) -> FileResponse:
    if name not in allowed:
        raise HTTPException(404, "No such sample file.")
    path = folder / name
    if not path.is_file():
        raise HTTPException(404, "No such sample file.")
    media = {".835": "text/plain", ".csv": "text/csv", ".json": "application/json",
             ".jpg": "image/jpeg", ".png": "image/png"}.get(path.suffix, "application/octet-stream")
    return FileResponse(path, media_type=media, filename=name)


@app.get("/manifest.json", include_in_schema=False)
def get_manifest() -> JSONResponse:
    return JSONResponse(manifest())


@app.get("/files/{name}", include_in_schema=False)
def get_file(name: str) -> FileResponse:
    m = manifest()
    allowed = {f["file"] for f in m["files"]} | {"policies.json", "manifest.json"}
    allowed |= {p["contract"]["fee_schedule"] for p in m["payers"] if p["contract"]}
    return _file(folder(), name, allowed)


@app.get("/images/{name}", include_in_schema=False)
def get_image(name: str) -> FileResponse:
    m = manifest()
    return _file(folder() / "images", name, {i["file"] for i in m.get("images", [])})


# --- the API (each route with an operation_id is also an MCP tool) -------------------------------

STATUS = {"1": "paid", "4": "denied"}


@functools.lru_cache(maxsize=1)
def _practice() -> tuple[list, dict]:
    """Every claim of the sample, built in memory (deterministic), with its remittance file."""
    pr = S.build(S.DEFAULT_END)
    for cl in pr.claims:
        payer = S.PAYERS[cl.payer]
        cl.file = (f"remit_{cl.payer}_paper_eobs.csv" if payer.channel == "paper"
                   else f"{cl.payer}_{cl.pay_date:%Y-%m-%d}.835")
    return pr.claims, {cl.pcn: cl for cl in pr.claims}


def _payer_key(payer: str) -> str:
    """A payer by key (summit), payer code (SCD01) or any part of its name."""
    want = payer.strip().lower()
    for key, p in S.PAYERS.items():
        if want in (key, p.code.lower()) or want in p.name.lower():
            return key
    raise HTTPException(404, f"No payer {payer!r}. Payers: {', '.join(S.PAYERS)}.")


def _line(ln, i: int) -> dict:
    return {
        "line": i, "code": ln.code, "billed_cents": ln.billed, "allowed_cents": ln.allowed,
        "paid_cents": ln.paid, "patient_share_cents": ln.patient_share,
        "adjustments": [{"group": g, "reason": rc, "amount_cents": a} for g, rc, a in ln.adjustments],
        "remarks": ln.remarks, "expected_finding": ln.expected_kind,
        "expected_recoverable_cents": ln.expected_cents, "planted_problem": ln.case or None,
        **({"note": ln.note} if ln.note else {}),
    }


def _claim_head(cl) -> dict:
    return {
        "claim": cl.pcn, "payer_claim": cl.payer_claim, "payer": S.PAYERS[cl.payer].name,
        "payer_key": cl.payer, "patient": f"{cl.patient.first} {cl.patient.last}",
        "member_id": cl.patient.member_id, "location": cl.location, "provider": cl.provider,
        "service_date": cl.dos.isoformat(), "paid_date": cl.pay_date.isoformat(),
        "status": STATUS.get(cl.status, cl.status), "codes": [ln.code for ln in cl.lines],
        "billed_cents": cl.billed, "paid_cents": cl.paid,
        "problems": sorted({ln.case for ln in cl.lines if ln.case}), "remittance_file": cl.file,
    }


@app.get("/practice", operation_id="getPractice", tags=["Practice"],
         summary="The sample practice, its 90 days in totals, and what Dental AI should find")
def get_practice() -> dict:
    """Bright Smile Dental (fictional): offices, providers, service dates, claim and line
    counts, billed and paid, and the recoverable amounts Dental AI's leak audit should report."""
    m = manifest()
    return {"about": m["about"], "practice": m["practice"], "service_dates": m["service_dates"],
            "totals": m["totals"], "expected_findings": m["expected_findings"]}


@app.get("/payers", operation_id="listPayers", tags=["Practice"],
         summary="Payers, their contracts, appeal windows and how they send remittances")
def list_payers() -> dict:
    """Five fictional payers. Four have a contract and a fee schedule; Copperleaf has none,
    so its lines should be held by Dental AI until a contract is added."""
    return {"payers": manifest()["payers"]}


@app.get("/payers/{payer}/fee-schedule", operation_id="getFeeSchedule", tags=["Practice"],
         summary="A payer's contracted fee per CDT code, with the practice's own charge")
def get_fee_schedule(payer: str) -> dict:
    """`payer` is a key (summit), a payer code (SCD01) or part of the name."""
    key = _payer_key(payer)
    if key not in S.CONTRACTED:
        raise HTTPException(404, f"{S.PAYERS[key].name} has no contract or fee schedule on file.")
    rows = [{"code": code, "contracted_cents": S.fee(key, code), "billed_cents": S.c(S.BILLED[code])}
            for code in S.FEES]
    return {"payer": S.PAYERS[key].name, "contract": S.PAYERS[key].contract, "fees": rows}


@app.get("/claims", operation_id="listClaims", tags=["Claims and remittances"],
         summary="Claims, filtered by payer, procedure code, planted problem or status")
def list_claims(payer: str | None = None, code: str | None = None,
                problem: str | None = Query(None, description="A planted problem, e.g. srp_attachment"),
                status: str | None = Query(None, description="paid or denied"),
                limit: int = Query(50, ge=1, le=500)) -> dict:
    """Newest service date first. Each claim lists its codes, totals, any planted problem
    and the remittance file it arrived in. Use getClaim for its lines."""
    claims, _ = _practice()
    key = _payer_key(payer) if payer else None
    out = [cl for cl in claims
           if (not key or cl.payer == key)
           and (not code or any(ln.code == code.strip().upper() for ln in cl.lines))
           and (not problem or any(ln.case == problem for ln in cl.lines))
           and (not status or STATUS.get(cl.status) == status)]
    out.sort(key=lambda cl: (cl.dos, cl.pcn), reverse=True)
    return {"count": len(out), "claims": [_claim_head(cl) for cl in out[:limit]]}


@app.get("/claims/{claim}", operation_id="getClaim", tags=["Claims and remittances"],
         summary="One claim: every line with its adjustments, remarks and expected finding")
def get_claim(claim: str) -> dict:
    """`claim` is the practice's claim number (BSDEL00222) or the payer's (SCD2631700221)."""
    _, by_pcn = _practice()
    want = claim.strip().upper()
    cl = by_pcn.get(want) or next((c for c in by_pcn.values() if c.payer_claim.upper() == want), None)
    if cl is None:
        raise HTTPException(404, f"No claim {claim!r}.")
    return {**_claim_head(cl), "lines": [_line(ln, i) for i, ln in enumerate(cl.lines, start=1)]}


@app.get("/problems", operation_id="listPlantedProblems", tags=["Claims and remittances"],
         summary="The problems planted in the remittances and what Dental AI should find for each")
def list_planted_problems() -> dict:
    """Each problem with its payers, the finding kind, the number of lines and claims, and
    the expected amount. getClaim on any listed claim shows the lines."""
    cases = [{k: v for k, v in cs.items() if k != "items"}
             | {"claims_affected": sorted({i["patient_control"] for i in cs["items"]})}
             for cs in manifest()["cases"]]
    return {"problems": cases}


@app.get("/policies", operation_id="listPayerPolicies", tags=["Payer policies"],
         summary="Each payer's own clinical policy, by payer or procedure code")
def list_payer_policies(payer: str | None = None, code: str | None = None) -> dict:
    """The policy's exact words, the codes it covers, its criteria, effective date and when it
    was last checked. Invented for these invented payers. One is over a year past its check."""
    pols = json.loads((folder() / "policies.json").read_text())
    key = _payer_key(payer) if payer else None
    want = code.strip().upper() if code else None
    stale = set(manifest()["policies"]["stale"])
    out = [{**p, "stale": f"{p['payer']}: {p['title']}" in stale} for p in pols
           if (not key or p["payer_key"] == key) and (not want or want in p["codes"])]
    return {"count": len(out), "policies": out}


@app.get("/images", operation_id="listSampleImages", tags=["X-ray check"],
         summary="Sample claim images and the X-ray check result each should get")
def list_sample_images() -> dict:
    """Six synthetic images (not anyone's teeth), in the order to check them, each with the
    claim, code, tooth and date of service to enter and the verdict Dental AI should give."""
    return {"images": [{**i, "download": f"/recover/images/{i['file']}"} for i in manifest()["images"]]}


@app.get("/remittances", operation_id="listRemittanceFiles", tags=["Claims and remittances"],
         summary="The remittance files (X12 835 and a paper-EOB spreadsheet) and their totals")
def list_remittance_files() -> dict:
    """Each file with its payer, claim count and amount paid, and where to download it."""
    return {"files": [{**f, "download": f"/recover/files/{f['file']}"} for f in manifest()["files"]]}


def _usd(cents: int | None) -> str:
    return "—" if cents is None else f"${cents / 100:,.2f}"


@app.get("/guide", include_in_schema=False)
def guide() -> HTMLResponse:
    """The sample practice for people: who it is, what to load, and what Dental AI should find."""
    m = manifest()
    policies = json.loads((folder() / "policies.json").read_text())
    p = m["practice"]
    t, x = m["totals"], m["expected_findings"]
    payers = "".join(
        f"<tr><td><b>{e(q['name'])}</b><br><span class=m>{e(q['payer_code'])}</span></td><td>{e(q['remittances'])}</td>"
        f"<td>{e(q['contract']['name']) if q['contract'] else '<i>none on file</i>'}</td>"
        f"<td>{'<a href=files/' + e(q['contract']['fee_schedule']) + '><code>' + e(q['contract']['fee_schedule']) + '</code></a>' if q['contract'] else '—'}</td></tr>"
        for q in m["payers"]
    )
    files = " ".join(f"<a href=files/{e(f['file'])}><code>{e(f['file'])}</code></a>" for f in m["files"])
    cases = "".join(
        f"<tr><td><b>{e(cs['case'].replace('_', ' '))}</b><br>{e(cs['description'])}</td><td>{e(', '.join(cs['payers']))}</td>"
        f"<td>{e(cs['expected_kind'])}</td><td class=r>{cs['lines']}</td><td class=r>{_usd(cs['expected_cents'])}</td></tr>"
        for cs in m["cases"]
    )
    stale = set(m["policies"]["stale"])
    pols = "".join(
        f"<tr><td>{e(q['payer'])}</td><td><b>{e(q['title'])}</b> <span class=m>({e(q['reference'])})</span><br>"
        f"<span class=q>“{e(q['excerpt'])}”</span></td><td>{e(', '.join(q['codes']))}</td>"
        f"<td>{e(q['answers'].replace('_', ' ')) or 'before you send'}</td>"
        f"<td>{e(q['reviewed_on'])}{' <b class=w>check again</b>' if q['payer'] + ': ' + q['title'] in stale else ''}</td></tr>"
        for q in policies
    )
    verdict = {"ready": "Ready to send", "fix": "Fix before sending", "risk": "A payer's review would flag this"}
    imgs = "".join(
        f"<tr><td><a href=images/{e(i['file'])}><img src=images/{e(i['file'])} alt='' loading=lazy></a></td>"
        f"<td><a href=images/{e(i['file'])}><code>{e(i['file'])}</code></a><br>{e(i['story'])}</td>"
        f"<td>{e(i['code'])} · tooth {e(i['tooth'])}<br>claim {e(i['claim_ref'])}<br>served {e(i['service_date'])}<br>{e(i['payer'])}</td>"
        f"<td><b class={e(i['expect'])}>{e(verdict[i['expect']])}</b>{'<br><span class=m>' + e(i['check'].replace('_', ' ')) + '</span>' if i['check'] else ''}</td></tr>"
        for i in m.get("images", [])
    )
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dental AI test data — Bright Smile Dental (demo)</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:1080px;margin:2rem auto;padding:0 1rem;color:#1d2433}}h1{{font-size:1.5rem}}h2{{margin-top:2.2rem;font-size:1.15rem}}
table{{border-collapse:collapse;width:100%}}td,th{{border-top:1px solid #e3e6ec;padding:.5rem;vertical-align:top;text-align:left}}th{{font-weight:600;font-size:.85rem;color:#5b6370}}
code{{font-size:.85em;background:#f3f4f7;padding:1px 4px;border-radius:3px}}a{{color:#2856c6}}.note{{background:#fff7e0;border:1px solid #f0d58a;padding:.6rem .8rem;border-radius:6px}}
.r{{text-align:right;white-space:nowrap}}.m{{color:#5b6370;font-size:.85rem}}.q{{color:#3b4252;font-style:italic;font-size:.9rem}}.w{{color:#a15c00;font-size:.8rem}}
img{{width:120px;height:90px;object-fit:cover;border-radius:4px;background:#111}}b.ready{{color:#1f7a3f}}b.fix{{color:#a15c00}}b.risk{{color:#b3261e}}
.files code{{display:inline-block;margin:2px 0}}ol li{{margin:.3rem 0}}.wrap{{overflow-x:auto}}</style></head><body>
<p><a href="../datasets">← All demo data</a> · <a href="docs">API reference</a></p>
<h1>Dental AI test data: Bright Smile Dental</h1>
<p>{e(p['name'])} is a fictional dental group with two offices ({e(' and '.join(p['locations']))}) and three dentists, billing five fictional payers.
Service dates {e(m['service_dates']['from'])} to {e(m['service_dates']['to'])}: {t['claims']} claims, {t['lines']} procedure lines, billed {_usd(t['billed_cents'])}, paid {_usd(t['paid_cents'])}.
Known problems are planted in the remittances, and Dental AI should find {_usd(x['recoverable_cents'])} recoverable: {_usd(x['underpaid_cents'])} underpaid, {_usd(x['denied_cents'])} denied, {_usd(x['reduced_cents'])} reduced.</p>
<p class="note">Everything here is invented: every patient, payer, member id, NPI (they start 1999) and tax id (99-9999901, never issued). The payer policies are written for these invented payers and are not any insurer's wording.
In Dental AI, mark the workspace as test data only (Settings → Compliance) so these files go in without a BAA.</p>

<h2>Payers, contracts and fee schedules</h2><div class=wrap><table><tr><th>Payer</th><th>Sends</th><th>Contract</th><th>Fee schedule</th></tr>{payers}</table></div>

<h2>Remittances</h2><p class=files>{files}</p>
<p>Load them in Dental AI → Imports. Everything not listed below is paid exactly at contract.</p>

<h2>What Dental AI should find</h2><div class=wrap><table><tr><th>Planted problem</th><th>Payers</th><th>Finding</th><th class=r>Lines</th><th class=r>Amount</th></tr>{cases}</table></div>
<p class=m>Every line, with its claim, adjustments and expected amount, is in <a href=manifest.json><code>manifest.json</code></a>.</p>

<h2>Payer policies</h2>
<p>Each payer's own clinical policy for the procedures it denies or reduces, as a billing team would copy it from the payer's provider manual (<a href=files/policies.json><code>policies.json</code></a>).
Enter them in Dental AI → Payer policies. An appeal for a denied or reduced line then quotes the payer's words and lists its criteria; Before you send and the X-ray check hold a claim to them.
One is more than a year past its last check, to show <i>check again</i>.</p>
<div class=wrap><table><tr><th>Payer</th><th>Policy</th><th>Codes</th><th>Answers</th><th>Checked</th></tr>{pols}</table></div>

<h2>Claim images for the X-ray check</h2>
<p>Six made-up images (synthetic patterns, not anyone's teeth), each planted to show one thing a payer's image review flags. In Dental AI → X-ray check, check them in this order with the details shown: the copy is caught only after the original has been checked.</p>
<div class=wrap><table><tr><th></th><th>Image</th><th>Check it as</th><th>Dental AI should say</th></tr>{imgs}</table></div>

<h2>Try it</h2><ol>
<li>In IndicusAI, open Dental AI and mark the workspace as test data only (Settings → Compliance).</li>
<li>Add the four contracted payers with their contracts and fee schedules (Payers, Contracts), then upload every remittance (Imports).</li>
<li>Reports → Leak audit for the last 120 days: the totals above.</li>
<li>Enter the payer policies, then in the Work queue draft an appeal for an SRP denial: the letter quotes the payer's policy CP-112.</li>
<li>Run the six images through the X-ray check.</li>
</ol>
<p>Agents can read all of this too: every lookup in the <a href="docs">API reference</a> is also an MCP tool on this server (<code>recover_listClaims</code>, <code>recover_getClaim</code>, <code>recover_listPayerPolicies</code>…).</p>
<p class=m>On a platform deployment the seed does all of this in one go: <code>python seeds/recover.py</code> (indicus-ai-mcp-tools), as demo@example.com.</p>
</body></html>"""
    return HTMLResponse(page)
