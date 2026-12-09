# Client demo — Dental AI (insurance underpayments and denials)

The five-minute version, against the seeded **Recover — Bright Smile Dental**
workspace. Read this one while presenting. The audience is a practice owner or
a billing lead. The point to land is that Dental AI reads every remittance line
against the contract, shows its arithmetic, and tells you which fights are worth
having.

Every figure below comes from the default sample (`services/recover_sample.py`,
payments up to 2026-12-04). `data/recover/manifest.json` lists every planted
case with the finding Dental AI should reach. If the numbers on screen differ,
the manifest is right and the workspace has extra data in it.

---

## Preflight

Do these in order. The second one is the one that catches people out.

```bash
curl -s localhost:8000/health                       # API up
.venv/bin/python seeds/recover.py                   # idempotent; safe to re-run
curl -s -o /dev/null -w '%{http_code}\n' localhost:5173   # UI
```

The seed must end with **`matches manifest.json`** under step 5, then list ten
payer policies (step 6) and six images *as expected* (step 7; on a re-run it says
they were checked before). If it stops
with *"Dental AI is not enabled for the demo organisation"*, the feature is off.
Dental AI is sold separately and is off for every organisation by default. A
platform administrator turns it on under **Administration → Features →** the
demo organisation **→ Dental AI: On**, and then you re-run the seed. Do not work
around this before a client demo. The switch is part of what you are selling.

The seed signs in as `demo@example.com`. Where that account does not exist or
has another password (a production box), sign in as yourself and the workspace
lands in your own organisation, named for the client:

```bash
docker compose exec -e DEMO_HOST=mcp-tools -e SEED_EMAIL=you@example.com -e SEED_PASSWORD='…' \
  -e RECOVER_WORKSPACE="Dental AI — Client name demo" mcp-tools python seeds/recover.py
```

The seed also marks the workspace **test data only** (Dental AI → Settings →
Compliance): every patient in it is made up, so no BAA is needed. That card is worth
showing a buyer. In a real practice's workspace nothing with patient information can be
uploaded, and no AI can see it, until the practice's signed BAA is recorded there.

Log in as `demo@example.com` and switch to **Recover — Bright Smile Dental**.
**Dental AI → Work queue** should show **35 open findings, $7,390.44**.

What the seed loaded (all of it fictional):

| | |
|---|---|
| Practice | Bright Smile Dental, two offices (Elm Street, Lakeside), three dentists |
| Payers | Summit Crest Dental PPO, Harborline Dental Plan, Keystone Value Dental Network (all send X12 835s), Bayview Benefit Administrators (paper EOBs, keyed into a spreadsheet), Copperleaf Health Plans (no contract on file) |
| Remittances | 41 835 files (one per payer per payment week) and 1 remittance spreadsheet. Service dates are 2026-08-30 to 2026-11-27, payments up to 2026-12-04 |
| Lines | 238 claims, 413 service lines, $102,415.00 billed, $42,438.96 paid |

---

## The run

### 1 · The work queue (20 seconds)

Open **Work queue**. The queue is sorted by expected recovery: the amount times
how likely that kind of finding is to come back. The three implant
authorization denials sit at the top ($1,680.00, $1,680.00 and $1,590.00).
Mention them and move on: *"large, and fixable with a retro-authorization."*
The story is further down.

### 2 · Leased-network underpayment → the evidence screen (90 seconds)

Search **`HLD2631500219`**: Harborline, root canal D3330, 2026-11-11.

- Harborline's contract fee is **$846.00** (`Harborline Select participating
  agreement`, from `fees_harbor.csv`). Harborline allowed **$702.00**. The
  difference is **$144.00**.
- The evidence screen gives the calculation as data rather than as an opinion:
  billed, allowed (and where that figure came from, *AMT\*B6 on the 835*), the
  patient's share, the contractual write-off and the formula.
- **The payoff is the hint line:** *"Priced as if under 'Keystone Value network
  agreement' ($702.00): the claim may have gone through a leased network."*
  Harborline did not short-pay at random. It priced this claim on another
  network's (lower) schedule. Nobody told Dental AI to compare against other
  contracts.

Filter the queue to Harborline: **5 claims, 11 lines, $422.00**, every one
priced at Keystone's fee. A biller reading EOBs one at a time does not see
that pattern.

Optional, if they are owners: Summit Crest allowed every crown (D2740/D2750) in
**October** 7% under contract. That is 5 crowns and $314.44 (e.g.
`SCD2627500213`, $905.00 contracted, $841.65 allowed). There is no hint line
this time, because no other contract has that price. It is just Summit paying
less for a month.

### 3 · SRP denial → appeal with attachments (90 seconds)

Search **`SCD2631700221`**: Summit Crest, scaling and root planing, two
quadrants of D4341, 2026-11-13, **$208.00 each, $416.00 in all**.

- The payer gave reason **CO-252** (an attachment is required) and remark **N706**
  (documentation missing). For SRP, the missing document is the periodontal
  charting.
- Dental AI's recommendation is **Correct and resubmit**, 60% likely, with the
  attachment checklist already filled in: *the documentation the remark code
  asks for*, *radiographs or images*, *clinical narrative*, and (from N706)
  *the documentation the claim was missing*.
- Select both lines and draft a **corrected claim**. **Fill in the provider**
  (e.g. *Dr. Anika Rao, Bright Smile Dental*). If you leave it blank, the letter
  is signed `[provider name]`, and approval stops on that placeholder before it
  gets to the attachments. The letter is written from the facts alone, with no
  model involved. It names the claim, dates, codes, the reason codes and the
  $416.00 in dispute, so it can be sent even with AI switched off.
- **The letter quotes Summit Crest's own policy.** Under the codes it reads *"Your
  policy Periodontal scaling and root planing (SCD-CP-112) … applies to D4341. It
  states: …"* and lists the policy's three criteria. Say: *"The payer's software
  reviews your claim against its clinical policy. Dental AI answers in the payer's
  own words."* The policy came from **Dental AI → Payer policies**, where the seed
  entered it as a billing team copies it from a provider manual. Harborline's SRP
  policy there is marked **check again**: it was last checked over a year ago.
  A policy is quoted only for a denial or a reduction, never for a fee
  underpayment, which the contract answers.
- Click **Approve** with nothing attached. **It refuses**: *"Attach these, or
  waive them knowingly: …"*, followed by the four items. Approval checks the
  checklist: each item has to be attached, or waived knowingly by a named
  person. Attach the charting, radiographs and narrative, then approve. Only a
  person can approve or record sending. An API key is refused.

> Naming tip: the checklist matches an attachment by the first two words of the
> item, so use these names (rehearsed, they pass): *"The documentation —
> periodontal charting 11/13"* (this covers both "the documentation" items),
> *"Radiographs or images — FMX"* and *"Clinical narrative"*. A file called just
> "Radiographs" does **not** satisfy the item. Otherwise waive the item
> explicitly.

There are three more SRP denials (two Harborline, one Keystone): 7 lines and
$1,248.00 in all.

### 4 · The frequency reduction Dental AI will not fight (30 seconds)

Search **`KVN2629600231`**: Keystone, prophylaxis D1110, 2026-10-23, **$64.00**,
reason **CO-119** (the plan's frequency limit was reached).

Dental AI classifies this as **reduced**, not underpaid. The arithmetic is right:
the allowed amount matches the contract, and the plan's limit explains why
nothing was paid. The recommendation is **A person reviews it**, not an appeal,
at **15%** likelihood, and the only useful attachment is *"history showing the
limit was not reached"*. That is why the four Keystone prophylaxis lines sit at
the bottom of the queue. Billing staff assume software appeals everything. This
shows it does not.

### 5 · The leak audit (40 seconds)

**Reports → Leak audit.** Over the 90 days:

| | |
|---|---|
| Recoverable | **$7,390.44**: underpaid $776.44, denied $6,198.00, reduced $416.00 |
| Likely to come back | **$3,446.35** (each finding weighted by how likely its kind is to be won) |
| Lines | 373 paid correctly, 17 underpaid, 10 denied, 8 reduced, **5 held** |

Point at the gaps section. The **5 Copperleaf lines are held**, under *"missing a
contract with Copperleaf Health Plans"*. Dental AI does not guess what an
unknown contract would have paid. It names the missing input and waits. Adding
the contract reprices those lines.

The annualised figure depends on the window the report uses. Quote the
recoverable figure.

### 6 · The payer scorecard (30 seconds)

**Payers → Scorecards.**

- **Harborline**: 9.2% of lines underpaid ($422.00), all leased-network pricing.
  This is the payer to call.
- **Summit Crest**: 4.7% of lines underpaid (October's crowns) and $3,776.00
  denied (two implants, one SRP).
- **Keystone**: almost clean on price. Its reductions are frequency limits,
  which are the plan working as written.

From a payer, **Renegotiation letter** drafts a fee-review request from the
practice's own payment history.

### 7 · The X-ray check (40 seconds)

**Dental AI → X-ray check → Recent checks.** The seed checked six made-up images
(synthetic patterns, not anyone's teeth) the way a payer's image review would:

| Image | Result | Why |
|---|---|---|
| `bw_19.jpg` | Ready to send | Readable, dated before treatment, unedited |
| `bw_19_copy.jpg` | **Would be flagged** | The same picture as `bw_19.jpg`, sent with another patient's SRP claim |
| `pa_14_edited.jpg` | **Would be flagged** | Saved by Photoshop after it was taken |
| `fmx_2024.jpg` | Fix before sending | Taken in March 2024, over 12 months before treatment |
| `pano_screenshot.png` | Fix before sending | A 380 × 260 screenshot |
| `intraoral_photo.jpg` | Fix before sending | A colour photo sent as the radiograph |

Click the copy's row: *"Identical to an image checked earlier for claim
BSDEL00213, tooth 19 …"* Say: *"Payers now run this on every attachment. You find out before
you send, not from the denial."* Dental AI keeps the fingerprint, not the image.
To show it live, download `bw_19.jpg` from docs.indicus-ai.com/recover/guide and
check it again with any other claim number.

---

## What AI does, and only when a person asks

Everything above was rules and arithmetic. No model was called. Out of the box
the workspace runs with `ai_mode = rules`, and the automatic switches
(explain-on-find, draft-on-find) are off.

A person can ask for three things, each a single model call that shows its cost
on the finding's or the appeal's timeline:

1. **Explain** on a finding. The *Recovery Analyst* agent explains it in plain
   words for a front-desk person, using only the finding's facts.
2. **Rewrite with AI** on a draft. The *Recovery Appeal Writer* agent polishes
   the letter and drafts the **clinical narrative** from chart notes the person
   pastes in. Where the notes do not say enough, it writes
   `[CLINICIAN TO COMPLETE: …]`, and **approval is blocked** until a clinician
   fills it in. It never changes a code or adds a clinical fact.
3. **Renegotiation letter** with AI on a payer.

The rules the model cannot override are in code, not in the editable skill:
never invent an amount, a date, a code or a clinical finding, and never suggest
recoding. The two agents are created by the seed's `POST /recover/setup` and
need a model key in this workspace. Without one, these three buttons say so and
everything else still works.

---

## What is planted (the cheat sheet)

| Case | Payer | Lines | Dental AI says | Amount | Look at |
|---|---|---|---|---|---|
| Leased network | Harborline | 11 (5 claims) | underpaid, hint names Keystone | $422.00 | `HLD2631500219` |
| Crowns 7% low in October | Summit Crest | 5 | underpaid | $314.44 | `SCD2627500213` |
| Short payment, no reason | Bayview (paper EOB) | 1 | underpaid (short payment) | $40.00 | `BBA2627100236` |
| SRP, CO-252 + N706 | Summit, Harborline, Keystone | 7 (4 claims) | denied, correct and resubmit | $1,248.00 | `SCD2631700221` |
| Implant, CO-197 | Summit, Harborline | 3 | denied, appeal | $4,950.00 | `SCD2631500225` |
| Prophylaxis, CO-119 | Keystone | 4 | reduced, a person reviews | $256.00 | `KVN2629600231` |
| D2391 paid as D2140, CO-169 | Bayview, Keystone | 4 | reduced, appeal | $160.00 | `BBA2625000233` |
| No contract | Copperleaf | 5 (2 claims) | held, names the missing contract | — | `CHP2632000237` |

Everything else (373 lines) is paid exactly at contract, with CO-45
write-offs and PR-1/2/3 patient shares.

---

## If it breaks in front of them

| Symptom | Cause | Say / do |
|---|---|---|
| Dental AI missing from the menu, or a 403 | Feature off for the organisation | Not live. Turning it on is an administrator's job, and you can say so: *"it is licensed per organisation."* |
| Queue shows more than 35, or other totals | The workspace has other imports | Seed a clean one: `RECOVER_WORKSPACE="Recover — demo 2" .venv/bin/python seeds/recover.py` |
| Explain / AI buttons answer with an error | No model key in this workspace | *"That is the AI part being optional."* Carry on with the plain letter. |
| Deadlines show as passed | Data is older than the payers' appeal windows | Regenerate with today's dates (below) into a fresh workspace. |

## The clearinghouse connection, tested against a demo clearinghouse

Dental AI → Settings → Clearinghouse pulls remittances from the practice's clearinghouse
by itself. To show it (or test it) without a real clearinghouse, `docker-compose.yml`
has `demo-clearinghouse`: an SFTP server with the sample practice's 42 remittance files
in its outbound folder, delivered the way Office Ally and most clearinghouses deliver
835s.

```bash
cd ~/indicus-ai-mcp-tools
docker compose exec mcp-tools python services/recover_sample.py --out /app/state/recover-sftp
sudo chmod -R a+rX state/recover-sftp
docker compose up -d demo-clearinghouse
```

Then, once (a platform administrator): Settings → Deployment → `egress_private_hosts` =
`mcp-tools,demo-clearinghouse`, so the platform may reach a host on its own network.

In a **test-data-only** workspace with the four contracts and fee schedules loaded (or an
empty one, to watch lines be held): Dental AI → Settings → Clearinghouse →

| Field | Value |
|---|---|
| Clearinghouse | SFTP folder |
| Host | `demo-clearinghouse` |
| Port | 22 |
| User name | `practice` |
| Password | `bright-smile-835` (or `DEMO_SFTP_PASSWORD` in `.env`) |
| Folder | `/outbound` |
| File names | `*.835, remit_*.csv` — the folder also holds the fee-schedule CSVs, which are not remittances |
| NPIs | `1999999901` (the sample practice's; leave empty to take everything) |

*Save clearinghouse* → *Check connection* (the server's key is pinned) → *Pull now*: 42
remittances taken, the Work queue fills. *Pull now* again: 0 taken, 42 already in. From
then on it pulls every six hours by itself, and Imports shows source *clearinghouse*.

## Fresh dates for a later demo

The sample counts back from its last payment date. For a demo months from now:

```bash
.venv/bin/python services/recover_sample.py --end 2027-03-05   # a recent Friday
RECOVER_WORKSPACE="Recover — Bright Smile Dental (Mar)" .venv/bin/python seeds/recover.py
```

The planted cases stay the same. Claim numbers and dates move, so read them from
the new `data/recover/manifest.json`. Do not re-seed new dates into the old
workspace: the files differ, so they would import as new remittances alongside
the old ones.

## Self-check

```bash
python3 tests/test_recover_sample.py
```

This checks the balancing rules (billed = paid + adjustments, claim and BPR
totals) and that the output is deterministic. When the platform repository sits
beside this one (`../agentic-platform-recover` or `../agentic-platform`, or set
`RECOVER_PLATFORM_BACKEND`), it also runs every line through the platform's own
835 reader and variance engine and checks each one against the manifest.
