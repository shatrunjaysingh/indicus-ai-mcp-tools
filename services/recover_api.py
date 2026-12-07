# ruff: noqa: E501 — the guide page is prose and markup, one piece per line.
"""Dental AI's sample practice, published (served at /recover on docs.indicus-ai.com).

Bright Smile Dental is fictional: two offices, five fictional payers, 90 days of
remittances with known problems planted (services/recover_sample.py), each payer's
own clinical policies, and six claim images for the X-ray check. A prospect or a
tester downloads the files here and loads them into Dental AI, or reads what each
one should produce. Nothing here is real and nothing here changes anything.

    GET /recover/guide            the test-data guide, for people
    GET /recover/manifest.json    every file, every planted problem and what Dental AI should find
    GET /recover/files/{name}     a remittance (835 or spreadsheet), a fee schedule, policies.json
    GET /recover/images/{name}    a sample claim image
"""

from __future__ import annotations

import json
import threading
from html import escape as e
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

try:
    from services import recover_sample as S
except ImportError:  # run from services/ as a script directory
    import recover_sample as S

app = FastAPI(title="Bright Smile Dental: Dental AI sample practice (demo)", description=__doc__, version="1.0.0")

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
<p><a href="../datasets">← All demo data</a></p>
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
<p class=m>On a platform deployment the seed does all of this in one go: <code>python seeds/recover.py</code> (indicus-ai-mcp-tools), as demo@example.com.</p>
</body></html>"""
    return HTMLResponse(page)
