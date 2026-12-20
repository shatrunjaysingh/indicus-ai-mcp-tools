# indicus-ai-mcp-tools

Demo services for the IndicusAI platform, served two ways at once:

- **REST**, at `/soc`, `/utility`, `/payer`, `/iam` — registered as built-in
  custom HTTP tools, one tool per endpoint
- **MCP**, at `/mcp` — one connector carrying every tool on the server

Both surfaces call the same functions over the same fixtures. That is the
point: a demo comparing built-in tools against MCP proves nothing if the two
run on different data, because any difference could be blamed on the data.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/uvicorn mcp_server:app --port 8304
curl -s localhost:8304/health | python3 -m json.tool
```

Or `docker compose up -d`, which joins the platform's network so the platform
reaches it as `http://mcp-tools:8304`.

## Adding a tool

One edit:

```python
@app.get("/widgets/{widget_id}", operation_id="getWidget",
         summary="Fetch one widget")
def get_widget(widget_id: str) -> dict:
    """What the model reads to decide whether to call this."""
    ...
```

It is now a REST endpoint **and** an MCP tool called `soc_getWidget`. Nothing
else to register — `mcp_server` walks the routes and every one carrying an
`operation_id` becomes a tool. A route without one is skipped, which is how the
audio download stays out of the tool list.

Three things the wrapper handles, each learned by hitting it:

- **Names are `{service}_{operationId}`.** MCP names are flat across a server
  while operation_ids are unique only per service. SOC and IAM both define
  `getIdentity`; unprefixed, the second silently replaced the first and an
  agent asking for a SOC identity got IAM's answer.
- **`HTTPException` becomes a value, not a protocol error.** Over REST a 404
  *is* the response; over MCP there are no status codes, so an uncaught one
  reads as a broken server. `{"error": "No alert ALT-9999.", "status": 404}` is
  a fact the model can act on.
- **Annotations are resolved eagerly.** `from __future__ import annotations`
  makes them strings, which pydantic resolves through the handler's own module
  globals — not something a wrapper can inherit.

### A new service

Write the FastAPI app in `services/`, then add it to `SERVICES` in
`mcp_server.py`. That is the whole procedure.

## Onboarding these tools into IndicusAI

What a tool is on that platform, the three ways one gets there, and how to
build both demos' agents and pipelines in the UI:
[demo-data-setup.md](https://github.com/shatrunjaysingh/IndicusAI/blob/main/demo-data-setup.md), in the platform
repository — that side of it is all IndicusAI, and this repository only
supplies the endpoints.

## Testing the DISCOM agents

[discom-agent-tests.md](https://github.com/shatrunjaysingh/IndicusAI/blob/main/discom-agent-tests.md), in the platform
repository — the walkthrough is done in that UI, and sits with the other
platform documents. It takes all ten through the browser one input at a time,
with what a correct answer contains and the wrong answer each case is designed
to catch.

The expected figures in it come from `services/discom_data.py` here, so a
change to a fixture means a change to that document.

Two consumers also have documents on file (`getConsumerDocuments`): a receipt
and a meter photograph each, in `fixtures/discom-documents`, written once by
`seeds/make_discom_documents.py`. CM-5561093's were doctored the way people
doctor them (an amount typed over in an online editor, a photo recycled
through an editing app); IN-7734021's are genuine. The platform's Theft/Anomaly
agent hands each to Forensic AI's `check_document`; the six-scene demo built on
this is `docs/DISCOM-FRAUD-DEMO.md` in the platform repository.

The transformer energy balance (`getDTEnergyBalance`, `explainDTLoss`) and the
inactive-meter check (`listInactiveMetersConsuming`, `getInactiveMeter`) are
`services/discom_dt.py` and `services/discom_inactive.py`. DT-7745 over
Sunrise Cold Storage loses a quarter of what it carries and Sunrise's own drop
explains two thirds of it; DT-9001 over Deccan Polymers is balanced because its
input fell with the billing; DT-4587 in Hadapsar carries a disconnected
consumer recording again (CM-8890145) and a meter recorded as in store that is
reporting from the field (IA-3317702).

The inspection outcome register (`getInspectionOutcomes`, `recordInspectionOutcome`, `getSignalCalibration`, `applySignalCalibration`) is `services/discom_outcomes.py`: every inspection in the three quarters the screening quotes, generated visit by visit so the quarter totals match, with the score and signals at selection and what the officer found. From it, the hit rate by method, band, division and signal, and a calibration of the signal weights that is a proposal until a named person applies it (no weight moves more than a quarter, peer deviation only down, small counts leave a weight alone, suppression untouched). Outcomes recorded through the API are kept under `SAMPLE_STATE_DIR`.

The referral (`referForInspection`, `listInspectionReferrals`; `services/discom_referrals.py`)
is the one write in the theft tools that touches a person: a consumer enters the vigilance
queue with an action from the ladder and the grounds. The platform's Advocate step runs
before it lands, and the pack carries what it needs: the **Consumer Advocate (Theft)**
agent (`skills/theft-advocate.md`, read tools only, blind to the case) and, on the theft
agent, `ADVOCATE` in `seeds/discom.py`: which tool is the action, its subject, action and
grounds fields, and the ladder the action comes down when an objection goes unanswered.
`seeds/export_discom_pack.py` writes that as the agent's `advocate` block and refuses an
Advocate whose tools are not the acting agent's own reads.

The same shape covers the other agents that act on a person: Illegal Restoration's
`referForVerification` and TD Recovery's `issueRecoveryAction` (each with its own
Advocate and ladder, `services/discom_referrals.py` holds all three kinds), and the
CyberSecurity pack's `disableUser` on the Containment and Identity agents, argued by
an Employee Advocate (`skills/cyber-employee-advocate.md`, `ADVOCATE` in
`seeds/cyber.py`) and brought down a ladder of tools. Every Advocate tags its
objections with a kind; the referral carries the kinds that stood; the outcome
register links a visit to the referral before it and scores each kind by what the
visit found (`the_other_side` on `getInspectionOutcomes`, `ladder` on
`getSignalCalibration`).

## Seeding a demo

`seeds/` builds the workspace, skills, agents and pipeline in the platform.
They log in as `demo@example.com`, so `scripts/seed.py` in the platform repo
runs first.

**On a deployment**, run them inside the container — it already has the code
and its dependencies, and the compose file sets both hostnames:

```bash
docker compose exec mcp-tools python seeds/soc.py
docker compose exec mcp-tools python seeds/utility.py
```

**On a laptop**, where the platform and these services are both on localhost:

```bash
.venv/bin/python seeds/soc.py
.venv/bin/python seeds/utility.py
```

Two hostnames decide where a seed points, and both default to `127.0.0.1`,
which is correct only on a laptop — inside a container it *is* the container:

- `PLATFORM_API_URL` — the platform being seeded, `http://api:8000/api/v1`
  over the compose network
- `DEMO_HOST` — what goes into the registered tool URLs and their
  `allowed_hosts` pin, `mcp-tools` over the compose network

## The recordings

`services/generate_visit_recordings.py` uses macOS `say` and **cannot run on
Linux**. Generate on a Mac, copy `data/recordings/` to the deployment. `data/`
is gitignored — the fixtures are derived, not source.

Only the utility demo needs them, and only to run a visit end to end; seeding
works without.


## Sample client back offices: /shop, /miso, /power, /service, /lender, /insurer, /clinic, /crm

Three pretend businesses for the chat bot's **data connectors**: an online store
(Kettle & Co), an electricity utility (Brightline Power), and an appliance and
battery service company (FixRight Service). A connector is built and tested
against these exactly as against a real client's API, so no client is needed,
and no customer data is ever uploaded to IndicusAI.

| Business | Reads | Changes |
|---|---|---|
| `/shop` | customer by mobile, orders, one order | cancel, return, change address (refused in the wrong state) |
| `/miso` | the same API as `/shop`, with Miso's 300 orders (`IDS-240001` … `IDS-240300`, on `+919000…` test numbers) | the same |
| `/power` | accounts by mobile, bills, payment link, outage at the account's address, complaints | raise a complaint |
| `/service` | products with warranty, warranty by serial, service requests | book a visit, move a visit |

`/shop` (and `/miso`) also cover cash on delivery and delivery problems: `GET /orders/cod-pending`,
`POST /orders/{id}/confirm`, `GET /orders/{id}/tracking`, `GET /orders/ndr`, `POST /orders/{id}/delivery`
(reattempt), `GET /orders/{id}/refund`. `/power` has `GET /bills/due` for bill reminders.

**Delivery partners** (`/miso`), for the help line's "the customer is not answering" flow: a rider at
the door rings the help line; the bot finds them by the mobile they ring from
(`GET /delivery-partners?phone=`), lists their deliveries in hand (`GET /delivery-partners/{id}/deliveries`:
order, customer, mobile, address, amount to collect), and after the line has called the customer
either records the attempt (`POST /orders/{id}/attempt`, outcome `customer_unreachable`,
`address_not_found`, `refused` or `delivered`) or cancels the order (`POST /orders/{id}/cancel` now
also works while out for delivery: the parcel returns to the seller). Miso's partner is Ravi Kumar
(`MS-P001`), who always holds three deliveries (re-assigned after a reset). Set `DEMO_PARTNER_PHONE`
(the partner's real mobile) and `DEMO_CUSTOMER_PHONE` (the customer's) in `.env` and restart
`mcp-tools`: the partner is then found by that mobile, and the first delivery is on the customer's.
Or, without touching the box, `PATCH /miso/delivery-partners/MS-P001` with `{"phone": …, "customer_phone": …}`
(the Swagger page's *Try it out* works, with the sample key); the change is kept across restarts.

**Agent catalog businesses** — what IndicusAI's catalog agents run against, through its standard actions:

| Business | What it offers |
|---|---|
| `/lender` Sahyog Finance | loans by mobile, dues list (by dpd), payment links with a payable page, payment status, promises to pay, disputes, KYC status and re-KYC list, video-KYC slots and booking |
| `/insurer` Suraksha Insurance | policies by mobile, renewals due, renewal quote with a payment link, call disposition |
| `/clinic` CarePoint Clinics | services, free slots, book / reschedule / cancel, a patient's appointments, upcoming appointments for reminders |
| `/crm` LeadDesk CRM | leads (new list, create, update, callbacks), tickets (unassigned list, create, update), feedback and the survey list |

Every route, field name and seeded record, for writing mapping presets:
[docs/SAMPLE-CATALOG-SYSTEMS.md](docs/SAMPLE-CATALOG-SYSTEMS.md).

- **Auth:** `X-Api-Key: sample-client-key` (set `SAMPLE_CLIENT_API_KEY`). It is declared
  as an API-key security scheme, so an OpenAPI import treats it as a stored credential.
- **Specs:** `/<name>/openapi.json` for each, e.g. `/shop/openapi.json`, `/lender/openapi.json`.
- **MCP:** every route is also a tool named `<name>_<operationId>`, e.g. `lender_listDueAccounts`.
- **Test people** (shared): `+919000000999` Asha Rao (Bengaluru, en-IN),
  `+919000000111` Ravi Sen (Kolkata, which has a power cut today, en-IN), `+919000000222` Meera Iyer
  (Chennai, ta-IN), `+919000000333` Arjun Mehta (Mumbai, hi-IN); and in the newer seeds
  `+919000000444` Sunita Sharma (hi-IN), `+919000000555` Karthik Subramanian (ta-IN),
  `+919000000666` Pooja Verma (hi-IN).
- **Data** is synthetic and dated relative to today. `/power` and `/service` changes last until
  a restart.
- **Changing the catalog businesses' data** (`/lender`, `/insurer`, `/clinic`, `/crm`): under
  **Test data** on each Swagger page, add a record on your own mobile, change any record,
  `POST /reset`. Saved in `state/<name>.json` like the stores'.
- **Links a customer opens** (`/lender/pay/<id>`, `/insurer/pay/<id>`, re-KYC, video-KYC join)
  need no key and are https on the host the API was called at; over MCP, `SAMPLE_PUBLIC_URL`
  (or `PUBLIC_BASE_URL`). Locally, open the same path over http.
- **Changing the stores' data for a test** (`/shop`, `/miso`): on the Swagger page
  (`/miso/docs`, `/shop/docs`), **Authorize** with the key, then under **Test data**:
  `PATCH /orders/{order_id}` changes any field you give — a new `phone` / `customer_name`
  moves the order to that customer; `POST /orders` adds one; `POST /reset` undoes every
  change. Changes (and the bot's cancels, returns and address changes) are saved in
  `state/<store>.json` and survive a restart until a reset. On the server the port is only
  on the box: `ssh -N -L 8304:127.0.0.1:8304 <server>` and open `localhost:8304/miso/docs`.

```bash
curl -s -H "X-Api-Key: sample-client-key" "localhost:8304/power/accounts?phone=9000000999"
```
