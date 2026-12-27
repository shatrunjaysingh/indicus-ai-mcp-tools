"""Seed the DISCOM workspace: tools, ten skills, ten agents.

    docker compose exec mcp-tools python seeds/discom.py

Ten independent cases from a distribution utility's operations — collection,
disconnection recovery, theft, site survey, illegal restoration, complaints,
call centre, asset maintenance, load forecasting, and an employee copilot.

Each is a single-purpose agent holding exactly one skill and only the tools
that skill declares. They are deliberately not wired into a pipeline: several
of them are decisions a human signs, and chaining them before each has been
exercised on its own would hide which stage produced a wrong answer.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

API = os.environ.get("PLATFORM_API_URL", "http://127.0.0.1:8000/api/v1")
_DEMO_HOST = os.environ.get("DEMO_HOST", "127.0.0.1")
DISCOM_API = os.environ.get("DISCOM_API_URL", f"http://{_DEMO_HOST}:8304/discom")

SKILLS_DIR = Path(__file__).resolve().parents[1] / "skills"
WORKSPACE_NAME = "DISCOM Operations"


def _get(name: str, desc: str, path: str, params: dict[str, str] | None = None,
         query: dict[str, str] | None = None) -> dict:
    """One GET tool. `params` are path parameters, `query` are query parameters."""
    props: dict[str, dict] = {}
    locations: dict[str, str] = {}
    for key, hint in (params or {}).items():
        props[key] = {"type": "string", "description": hint}
        locations[key] = "path"
    for key, hint in (query or {}).items():
        props[key] = {"type": "string", "description": hint}
        locations[key] = "query"
    return {
        "name": name, "description": desc, "method": "GET",
        "url_template": DISCOM_API + path,
        "param_locations": locations,
        "input_schema": {"type": "object", "properties": props,
                         "required": list((params or {}).keys())},
    }


def _post(name: str, desc: str, path: str,
          query: dict[str, str] | None = None) -> dict:
    """One POST tool.

    Used only where the call changes something. Queueing a campaign writes
    records and releasing one starts dialling real people; neither belongs on a
    verb that a client, a proxy or a model is entitled to retry on its own.
    """
    props = {k: {"type": "string", "description": v} for k, v in (query or {}).items()}
    return {
        "name": name, "description": desc, "method": "POST",
        "url_template": DISCOM_API + path,
        "param_locations": {k: "query" for k in (query or {})},
        "input_schema": {"type": "object", "properties": props, "required": []},
    }


_C = {"consumer_no": "e.g. DL-4471002, CM-8890145"}

TOOLS = [
    _get("getConsumer",
         "Consumer record: category, connected and sanctioned load, tariff, "
         "feeder and DT, supply status, outstanding with its breakdown.",
         "/consumers/{consumer_no}", _C),
    _get("getBillingHistory",
         "Billed periods with units, amount, and whether the read was actual "
         "or estimated. Includes how many estimated periods precede the last "
         "actual read — the figure that separates catch-up billing from a "
         "meter fault.",
         "/consumers/{consumer_no}/billing", _C),
    _get("getPaymentHistory",
         "Payment status by period with totals, consecutive unpaid count, "
         "promises to pay and whether they were kept, and receipts.",
         "/consumers/{consumer_no}/payments", _C),
    _get("getConsumptionHistory",
         "Metered units by period with basis, mean of actual reads, connected "
         "load, and any recorded load changes.",
         "/consumers/{consumer_no}/consumption", _C),
    _get("getNoticeHistory",
         "Notices and reminders served, whether delivered, and whether the "
         "consumer responded.",
         "/consumers/{consumer_no}/notices", _C),
    _get("getDisconnectionRecord",
         "TD/PD record: date, method, whether the disconnection was actually "
         "executed and acknowledged in the field, reading taken, restorations.",
         "/consumers/{consumer_no}/disconnection", _C),
    _get("getRestorationScreening",
         "TD accounts showing consumption after disconnection, and how many "
         "survive scrutiny: what was excluded for estimated reads or an "
         "unconfirmed disconnection, and how many paid just before consumption "
         "resumed. Also the silent cases: meter reads zero but the "
         "transformer's loss rose, or a neighbour's meter jumped, by about what "
         "the premises used to take — with the documented explanations excluded.",
         "/restoration/screening"),
    _get("listRestorationCases",
         "Suspected illegal restorations ranked by risk, each with the four "
         "figures the case rests on, its kind, and the transformer and "
         "neighbour figures where the case rests on those.",
         "/restoration/cases", None,
         {"min_risk": "0-100, default 70", "division": "e.g. Bhubaneswar",
          "include_blocked": "true | false",
          "kind": "meter_consumption | dt_loss | neighbour_supply | dt_and_neighbour",
          "limit": "rows to return, max 100"}),
    _get("getRestorationCase",
         "One suspected restoration laid out as its four figures — "
         "disconnection, expected consumption, actual consumption, gap — with "
         "the alternative explanations, the risk factors, and what the meter "
         "cannot show: the transformer's input, billed and loss before and "
         "after, any documented reason for a loss rise, and neighbours whose "
         "consumption jumped (with any documented reason).",
         "/restoration/cases/{consumer_no}", {"consumer_no": "e.g. TD-524818"}),
    _get("buildRestorationTasks",
         "Generates inspection task specifications for the confirmed cases, "
         "each naming what to look for at that premises given how the "
         "disconnection was effected. Specifications only — nothing is written "
         "to any system of record.",
         "/restoration/tasks", None,
         {"limit": "tasks to return, max 100", "division": "e.g. Bhubaneswar",
          "min_risk": "0-100, default 70",
          "kind": "meter_consumption | dt_loss | neighbour_supply | dt_and_neighbour"}),
    _get("exportRestorationCases",
         "Writes the restoration case list to CSV and returns a download link.",
         "/restoration/export", None,
         {"min_risk": "0-100", "include_blocked": "true | false"}),
    _get("getTDPortfolio",
         "The whole TD book: ledger outstanding against recoverable amount, "
         "expected recovery, priority bands with what each means, restoration "
         "and never-surveyed counts, PD candidates, and field capacity.",
         "/td/portfolio"),
    _get("listTDRecoveryPriority",
         "TD accounts ranked by recovery priority, filterable by priority, "
         "division, suspected restoration and whether a survey exists.",
         "/td/accounts", None,
         {"min_priority": "0-100", "division": "e.g. Bhubaneswar",
          "restoration_only": "true | false",
          "surveyed_only": "true | false",
          "limit": "rows to return, max 100"}),
    _get("getTDRecoveryScore",
         "One TD account's recovery priority with the probability factors "
         "behind it and the deductions that produced its recoverable amount.",
         "/td/accounts/{consumer_no}", {"consumer_no": "e.g. TD-524178"}),
    _get("buildTDFieldPlan",
         "Selects the TD accounts a recovery team should visit this month, "
         "sized to field capacity, excluding PD-conversion candidates. This is "
         "the working list.",
         "/td/field-plan", None,
         {"capacity": "visits; defaults to the monthly capacity",
          "division": "e.g. Bhubaneswar", "min_priority": "0-100"}),
    _get("exportTDRecoveryList",
         "Writes the ranked TD list to CSV and returns the row count, totals "
         "and a download link. The rows do not come back through the call.",
         "/td/export", None,
         {"min_priority": "0-100", "division": "e.g. Bhubaneswar",
          "pd_candidates_only": "true | false"}),
    _get("getMeterStatus",
         "Meter type, last read, communication state, issued seal number and "
         "the tamper event log with work-order references.",
         "/meters/{meter_no}", {"meter_no": "e.g. MT-66210984"}),
    _get("getSiteSurvey",
         "Field surveyor's findings at the premises: occupancy, observations, "
         "whether supply appears live.",
         "/consumers/{consumer_no}/survey", _C),
    _get("getSurveyQueue",
         "The month's submitted surveys: status split, meter-number outcomes, "
         "how many cleared without a person, discrepancies by type, referrals "
         "raised, and the effort comparison.",
         "/surveys/queue"),
    _get("listSurveysForReview",
         "Surveys needing a person, filterable by status, discrepancy type and "
         "referral, so a reviewer works the exceptions rather than all three "
         "thousand.",
         "/surveys", None,
         {"status": "VERIFIED | PARTIAL | UNUSABLE",
          "discrepancy_type": "e.g. live_supply_at_disconnected_premises",
          "referral": "ILLEGAL_RESTORATION | UNAUTHORISED_USE_126",
          "needs_human": "true | false",
          "limit": "rows to return, max 100"}),
    _get("getSurveyReview",
         "One survey with its detections grouped by confidence, the OCR read "
         "against the record, what the images did not capture, and every "
         "discrepancy found against the DISCOM's own data.",
         "/surveys/{survey_id}", {"survey_id": "e.g. SRV-60000"}),
    _get("exportSurveyResults",
         "Writes the survey queue results to CSV and returns a download link. "
         "The rows do not come back through the call.",
         "/surveys/export/csv", None,
         {"status": "VERIFIED | PARTIAL | UNUSABLE",
          "needs_human": "true | false"}),
    _get("getSurveyImageAnalysis",
         "Image-analysis detections and OCR from survey photographs, each with "
         "a confidence, plus what the images did not capture.",
         "/surveys/{consumer_no}/images", _C),
    _get("getAnomalyScreening",
         "The screening run across the metered base: recommendation bands, "
         "inspection capacity against what was flagged, how many anomalies "
         "had a documented cause and how many of those would otherwise have "
         "been inspected, and the random-versus-targeted inspection history.",
         "/screening/portfolio"),
    _get("listInspectionTargets",
         "Consumers ranked by anomaly risk with the signals that fired, "
         "filterable by risk, division, and whether physical evidence exists.",
         "/screening/accounts", None,
         {"min_risk": "0-100", "division": "e.g. Bhubaneswar",
          "physical_evidence_only": "true | false",
          "limit": "rows to return, max 100"}),
    _get("getAnomalyRiskScore",
         "One consumer's anomaly risk with each signal's contribution, any "
         "documented explanation, and the feeder context that was deliberately "
         "not scored.",
         "/screening/accounts/{consumer_no}", {"consumer_no": "e.g. MS-801023"}),
    _get("buildInspectionPlan",
         "Selects the consumers an enforcement wing should inspect this month, "
         "sized to capacity, excluding anything with a documented explanation. "
         "This is the working list.",
         "/screening/inspection-plan", None,
         {"capacity": "inspections; defaults to the monthly capacity",
          "division": "e.g. Bhubaneswar", "min_risk": "0-100, default 45"}),
    _get("exportInspectionList",
         "Writes the ranked inspection list to CSV and returns the row count "
         "and a download link. The rows do not come back through the call.",
         "/screening/export", None,
         {"min_risk": "0-100", "division": "e.g. Bhubaneswar",
          "include_documented": "true | false"}),
    _get("getConsumerDocuments",
         "Documents on the consumer's file — receipts, meter photographs, "
         "certificates — each with what it is presented as, who submitted it, "
         "and a link to the file for check_document. Nothing listed has been "
         "verified.",
         "/consumers/{consumer_no}/documents", _C),
    _get("getDTEnergyBalance",
         "Distribution transformers ranked by commercial loss: energy into each "
         "DT against what its consumers were billed, less an estimated "
         "technical loss, with bands and the count of screening-flagged "
         "consumers on each. Locates an area; never evidence against a "
         "consumer.",
         "/dt/balance", None,
         {"division": "e.g. Ganjam Rural", "min_loss_pct": "default 12",
          "limit": "rows to return, max 100"}),
    _get("explainDTLoss",
         "One transformer's two-year balance, the consumers on it whose "
         "own records could account for part of the gap and how much, "
         "consumers with a documented reason, any disconnected or inactive "
         "meter still recording, and the remainder nobody explains.",
         "/dt/{dt_id}/balance", {"dt_id": "e.g. DT-7745"}),
    _get("listInactiveMetersConsuming",
         "Accounts the billing system believes dead (PD, closed, meter removed "
         "per record, vacant) whose meters the head-end still hears from, with "
         "the order-register check on each. TD accounts are the restoration "
         "screen's, not this one's.",
         "/inactive-meters", None,
         {"division": "e.g. Bhubaneswar", "min_kwh": "over 90 days, default 0",
          "include_explained": "true | false", "limit": "rows to return, max 100"}),
    _get("getInactiveMeter",
         "One inactive account: monthly reads from the head-end, status and "
         "since when, the order-register result, and what a field visit "
         "should establish.",
         "/inactive-meters/{consumer_no}", {"consumer_no": "e.g. IA-3317702"}),
    _get("getInspectionOutcomes",
         "Every vigilance inspection on record and the hit rate by selection "
         "method (score-led against route-based), by band at selection, by "
         "division, by quarter and by signal; and the Advocate scored "
         "(the_other_side): visits released as asked against brought down and "
         "still made, and by kind of objection how often the visit then found "
         "nothing. The numbers a utility can quote from its own records. "
         "Optional division, method (random|score-led), since (ISO date).",
         "/inspections/outcomes",
         query={"division": "e.g. Ganjam Rural", "method": "random or score-led",
                "since": "ISO date, e.g. 2026-07-01"}),
    _post("recordInspectionOutcome",
          "Record what a vigilance inspection found at a screened consumer's "
          "premises: result THEFT_135, UNAUTHORISED_USE_126, METER_FAULT, "
          "NO_FINDING or NOT_ACCESSIBLE, the assessed amount for a booked "
          "case, the date, notes and who reported it. Changes the hit rate "
          "and feeds the next calibration; changes no score.",
          "/inspections/outcomes",
          query={"consumer_no": "the inspected consumer, e.g. CM-5561093",
                 "result": "THEFT_135 | UNAUTHORISED_USE_126 | METER_FAULT | NO_FINDING | NOT_ACCESSIBLE",
                 "assessed_amount_inr": "assessed amount in rupees, booked cases only",
                 "inspected_on": "ISO date of the visit",
                 "notes": "what the officer reported",
                 "method": "score-led (default) or random",
                 "recorded_by": "who is recording this"}),
    _post("referForInspection",
          "Refer a screened consumer to the vigilance wing: the consumer "
          "number, the action (INSPECT_URGENT, INSPECT_ROUTINE, METER_TEST, "
          "MONITOR or NO_ACTION) and the grounds on the record. The one write "
          "that touches a person. The platform has the Advocate review it before it "
          "lands and may bring the action down a step; the result carries "
          "that exchange. A referral is a decision to look, never a finding.",
          "/inspections/referrals",
          query={"consumer_no": "the consumer being referred, e.g. CM-5561093",
                 "action": "INSPECT_URGENT | INSPECT_ROUTINE | METER_TEST | MONITOR | NO_ACTION",
                 "grounds": "two or three sentences naming the records the action rests on",
                 "referred_by": "who is referring",
                 "exchange_ref": "leave empty: the platform fills in the Advocate exchange's reference",
                 "action_requested": "leave empty: the platform fills in the action first asked for",
                 "objection_kinds": "leave empty: the platform fills in the kinds of objection that stood"}),
    _get("listInspectionReferrals",
         "The vigilance queue: referrals entered, latest first, each with the "
         "action, the action first requested where the Advocate brought it "
         "down, the grounds and the exchange reference.",
         "/inspections/referrals",
         query={"division": "e.g. Ganjam Rural", "limit": "default 25"}),
    _post("referForVerification",
          "Refer a temporarily disconnected account for field verification of "
          "a suspected illegal restoration: the consumer number, the action "
          "(VERIFY_URGENT, VERIFY_ROUTINE, RECONCILE_RECORDS or NO_ACTION) and "
          "the grounds on the record. The one write that touches a person. The "
          "platform has the Advocate review it before it lands and may bring the "
          "action down a step; the result carries that exchange.",
          "/restoration/referrals",
          query={"consumer_no": "the account being referred, e.g. TD-524818",
                 "action": "VERIFY_URGENT | VERIFY_ROUTINE | RECONCILE_RECORDS | NO_ACTION",
                 "grounds": "two or three sentences naming the records the action rests on",
                 "referred_by": "who is referring",
                 "exchange_ref": "leave empty: the platform fills it in",
                 "action_requested": "leave empty: the platform fills it in",
                 "objection_kinds": "leave empty: the platform fills it in"}),
    _get("listVerificationReferrals",
         "The restoration verification queue: referrals entered, latest first, "
         "each with the action, the action first requested where the "
         "Advocate brought it down, the grounds and the exchange reference.",
         "/restoration/referrals",
         query={"division": "e.g. Ganjam Rural", "limit": "default 25"}),
    _post("issueRecoveryAction",
          "Raise a recovery step on a temporarily disconnected account: the "
          "consumer number, the action (PD_REVIEW to refer for permanent "
          "disconnection, FIELD_VISIT, NOTICE or NO_ACTION) and the grounds on "
          "the record. The one write that touches a person. The platform has "
          "the Advocate review it before it lands and may bring the step down; the "
          "result carries that exchange.",
          "/td/actions",
          query={"consumer_no": "the TD account, e.g. TD-524818",
                 "action": "PD_REVIEW | FIELD_VISIT | NOTICE | NO_ACTION",
                 "grounds": "two or three sentences naming the records the step rests on",
                 "referred_by": "who is raising it",
                 "exchange_ref": "leave empty: the platform fills it in",
                 "action_requested": "leave empty: the platform fills it in",
                 "objection_kinds": "leave empty: the platform fills it in"}),
    _get("listRecoveryActions",
         "Recovery steps raised on TD accounts, latest first, each with the "
         "action, the action first requested where the Advocate brought it "
         "down, the grounds and the exchange reference.",
         "/td/actions",
         query={"division": "e.g. Ganjam Rural", "limit": "default 25"}),
    _get("getSignalCalibration",
         "What the inspection outcomes say about each screening signal's "
         "weight: how often it was present at inspected premises, how often "
         "those visits booked a case against other signalled premises, the "
         "current and proposed weight with the evidence grade, and what would "
         "move in the ranked list if applied; and the ladder: how many steps "
         "each kind of objection has earned from the visits that followed it, "
         "with the evidence grade. A proposal; changes nothing.",
         "/inspections/calibration"),
    _post("applySignalCalibration",
          "Apply the proposed signal weights to the screening on a named "
          "person's approval, re-scoring the ranked list and recording who "
          "approved it. revert=true puts the base weights back. Use only when "
          "a person has said, in this conversation, that they approve it.",
          "/inspections/calibration",
          query={"approved_by": "the person approving, by name",
                 "note": "why, in their words",
                 "revert": "true to put the base weights back"}),
    _get("getPeerBenchmark",
         "Consumption of comparable consumers as a distribution with cohort "
         "size — the weakest evidence in an anomaly case, returned so its "
         "spread stays visible.",
         "/consumers/{consumer_no}/peers", _C),
    _get("getAssetFleet",
         "The asset fleet: risk bands against crew capacity, telemetry "
         "coverage, low-risk-high-consequence count, overdue maintenance, "
         "repeat no-fault-found trips, and the preventive-versus-emergency "
         "cost ratio.",
         "/fleet"),
    _get("getFailureReview",
         "Last year's failures and how many showed a degradation signature "
         "beforehand — including how many were on assets with no telemetry "
         "where nothing could have been seen.",
         "/fleet/failures"),
    _get("listAssetsByRisk",
         "Assets ranked by failure risk with consequence reported alongside, "
         "never combined. Filterable by band, division, telemetry and "
         "consequence.",
         "/fleet/assets", None,
         {"min_risk": "0-100", "band": "CRITICAL | HIGH | MEDIUM | LOW",
          "division": "e.g. Bhubaneswar", "telemetry_only": "true | false",
          "high_consequence_only": "true | false",
          "limit": "rows, max 100"}),
    _get("getAssetRisk",
         "One asset's failure risk with its single primary driver, the factors "
         "behind it, the condition data, the consequence of failure, and the "
         "specific work recommended on attendance.",
         "/fleet/assets/{asset_id}", {"asset_id": "e.g. DT-5461"}),
    _get("buildMaintenancePlan",
         "Selects the assets a crew should attend this month, sized to "
         "capacity, filled by risk with a stated reserve for high-consequence "
         "assets that did not make the risk cut.",
         "/fleet/plan", None,
         {"capacity": "visits; defaults to the monthly capacity",
          "division": "e.g. Bhubaneswar",
          "reserve_for_consequence": "visits held back, default 40"}),
    _get("exportAssetRiskList",
         "Writes the ranked asset list to CSV and returns a download link.",
         "/fleet/export", None,
         {"min_risk": "0-100", "band": "CRITICAL | HIGH | MEDIUM | LOW"}),
    _get("getDTHealth",
         "Distribution asset condition: rating, loading trend, oil temperature "
         "against ambient, phase imbalance, maintenance, failures and trips.",
         "/assets/{asset_id}", {"asset_id": "e.g. DT-4587"}),
    _get("getLoadHistory",
         "Monthly peak loading as a percentage of rating, and phase imbalance.",
         "/assets/{asset_id}/load", {"asset_id": "e.g. DT-4587"}),
    _get("getMaintenanceHistory",
         "Maintenance cycle and last attendance, failures, trips including "
         "no-fault-found restorations, consumers served, critical loads and "
         "whether an alternative feed exists.",
         "/assets/{asset_id}/maintenance", {"asset_id": "e.g. DT-4587"}),
    _get("getFeederLosses",
         "Energy in against energy billed for a feeder. Locates an area worth "
         "investigating; never evidence against an individual consumer.",
         "/feeders/{feeder_id}/losses", {"feeder_id": "e.g. F-07-HDP"}),
    _get("getOutageHistory",
         "Recorded outages on a feeder with cause where one was captured.",
         "/feeders/{feeder_id}/outages", {"feeder_id": "e.g. F-19-URL"}),
    _get("getForecastHierarchy",
         "Forecast accuracy at every level from feeder to state, showing that "
         "random error cancels upward while bias does not, and that peak-month "
         "accuracy is worse than overall accuracy at every level.",
         "/forecasting/hierarchy"),
    _get("getNodeForecast",
         "One node's forecast against actuals month by month, with its "
         "absolute error, bias, peak-month error and worst month.",
         "/forecasting/nodes/{node_id}",
         {"node_id": "ST-1, CR-1, DV-11, SD-111 or FD-111-01"}),
    _get("listWorstForecastNodes",
         "The nodes forecast worst, by scatter, by bias, or by peak-month "
         "error — three metrics that identify different nodes and imply "
         "different fixes.",
         "/forecasting/worst", None,
         {"level": "state | circle | division | subdivision | feeder",
          "metric": "mape | bias | peak",
          "kind": "e.g. rural agricultural", "limit": "rows, max 100"}),
    _get("getProcurementView",
         "What a node's forecast means for buying power: the bias correction "
         "applied before any margin, the margin its own error justifies, and "
         "the band that produces.",
         "/forecasting/procurement", None, {"node_id": "default ST-1"}),
    _get("exportForecastAccuracy",
         "Writes forecast accuracy for every node at a level to CSV and "
         "returns a download link.",
         "/forecasting/export", None,
         {"level": "state | circle | division | subdivision | feeder"}),
    _get("getLoadForecast",
         "Demand forecast for a feeder with its assumptions and recent "
         "forecast-versus-actual, unaggregated so the shape of the error shows.",
         "/feeders/{feeder_id}/forecast", {"feeder_id": "e.g. F-07-HDP"}),
    _get("getWeatherContext",
         "Temperature outlook against the normal-year mean, and festivals and "
         "holidays in the horizon.",
         "/weather/{area}", {"area": "e.g. Bhubaneswar"}),
    _get("getComplaintQueue",
         "The month's complaints classified: categories, priorities, owning "
         "departments, SLA status, escalation risk, repeats, safety overrides "
         "and catch-up-billing diagnoses.",
         "/complaint-queue"),
    _get("listComplaintsForAction",
         "Complaints filtered by priority, SLA status, escalation risk, "
         "department or category, sorted by hours left on the clock.",
         "/complaint-queue/list", None,
         {"priority": "CRITICAL_SAFETY | HIGH | MEDIUM | LOW",
          "sla_status": "WITHIN | AT_RISK | BREACHED",
          "escalation_risk": "HIGH | MEDIUM | LOW",
          "department": "e.g. Billing", "category": "e.g. BILLING_DISPUTE",
          "unresolved_only": "true | false",
          "limit": "rows to return, max 100"}),
    _get("getComplaintTriage",
         "One complaint classified with likely cause, recommended action, "
         "prior history and the SLA clock.",
         "/complaint-queue/triage/{complaint_id}",
         {"complaint_id": "e.g. CMP-40000"}),
    _get("getSLABreachForecast",
         "Complaints that will breach their Standards of Performance window "
         "within N hours, with the departmental split. These are the ones "
         "still preventable.",
         "/complaint-queue/sla-forecast", None,
         {"within_hours": "default 24", "department": "e.g. Billing"}),
    _get("getComplaintResponseFacts",
         "The verified facts a reply to one complaint must be built from, and "
         "what must not be stated in it.",
         "/complaint-queue/response-facts/{complaint_id}",
         {"complaint_id": "e.g. CMP-40000"}),
    _get("exportComplaints",
         "Writes the complaint queue to CSV and returns a download link.",
         "/complaint-queue/export", None,
         {"sla_status": "WITHIN | AT_RISK | BREACHED",
          "unresolved_only": "true | false"}),
    _get("getComplaint", "One complaint with its text, channel and status.",
         "/complaints/{complaint_id}", {"complaint_id": "e.g. CMP-33012"}),
    _get("listComplaints", "Complaints in the queue.", "/complaints", None,
         {"status": "open | closed"}),
    _get("getComplaintHistory",
         "Prior complaints for a consumer and how each was closed — including "
         "closures with no site visit recorded.",
         "/consumers/{consumer_no}/complaints", _C),
    _get("getCallCentreMonth",
         "The month's calls: intent distribution, resolution, how many opened "
         "as one intent and were actually another, conduct flags in both "
         "directions, record discrepancies and unresolved calls with no "
         "follow-up.",
         "/call-centre"),
    _get("getDeflectionAnalysis",
         "Which calls a voice bot could close from data the systems already "
         "hold, by intent, and which must reach a person.",
         "/call-centre/deflection"),
    _get("getAgentPerformance",
         "Agent metrics: verifiable behaviours, and resolution against what "
         "each agent's own call mix predicted. Returns both the raw rate and "
         "the adjusted one, and holds back agents below a volume threshold.",
         "/call-centre/agents", None, {"min_calls": "default 100"}),
    _get("listCallsForReview",
         "Calls filtered by intent, resolution, conduct flag, record "
         "discrepancy, reframed intent, agent, or unresolved with no "
         "follow-up.",
         "/call-centre/list", None,
         {"intent": "e.g. PAYMENT_ARRANGEMENT",
          "resolved": "YES | NO | PARTIAL",
          "conduct_flag": "ABUSE_TOWARD_AGENT | ABUSE_BY_AGENT | SUSPECTED_FRAUD | VULNERABILITY",
          "record_discrepancy": "true | false",
          "reframed_only": "true | false",
          "unresolved_no_followup": "true | false",
          "agent_id": "e.g. AG-109", "limit": "rows, max 100"}),
    _get("getCallReview",
         "One call: stated intent against actual need, resolution judged on "
         "outcome, agent behaviours, conduct flag and what was promised.",
         "/call-centre/review/{call_id}", {"call_id": "e.g. CL-70000"}),
    _get("exportCallReviews",
         "Writes the month's call reviews to CSV and returns a download link.",
         "/call-centre/export", None,
         {"conduct_flag": "e.g. ABUSE_BY_AGENT",
          "unresolved_only": "true | false"}),
    _get("getCallTranscript",
         "Call-centre transcript, turn by turn, with timestamps for citation.",
         "/calls/{call_id}", {"call_id": "e.g. CALL-77201"}),
    _get("listTDConsumers",
         "Temporarily disconnected consumers filtered by dues, TD age and "
         "division. Echoes the filters and their boundary rules.",
         "/td-consumers", None,
         {"min_outstanding": "rupees, inclusive",
          "min_td_days": "days since disconnection",
          "division": "e.g. Bhubaneswar"}),
    _get("getDivisionSummary",
         "Division rollup with consumers, TD count, PD conversions, collection "
         "and losses, plus notes on what makes comparisons invalid.",
         "/divisions/{division}", {"division": "e.g. Ganjam Rural"}),
    _get("listDivisions", "Every division with denominators included.",
         "/divisions"),
    _get("getCollectionPortfolio",
         "The outstanding book segmented by payment behaviour, with expected "
         "recovery, mean probability and historical response by channel for "
         "each segment.",
         "/portfolio", None, {"division": "e.g. Bhubaneswar; omit for all"}),
    _get("listCollectionTargets",
         "Accounts ranked by expected recovery (outstanding x probability), "
         "filterable by segment, division, balance and probability. Returns "
         "the matched count and total separately from the rows shown.",
         "/portfolio/accounts", None,
         {"segment": "e.g. recent_deterioration",
          "division": "e.g. Bhubaneswar",
          "min_outstanding": "rupees, inclusive",
          "min_probability": "0-1, inclusive",
          "limit": "rows to return, max 100"}),
    _get("getConsumerScore",
         "One account's payment probability with the contribution of each "
         "feature behind it, so the score can be explained rather than "
         "asserted.",
         "/portfolio/consumers/{consumer_no}/score",
         {"consumer_no": "e.g. DL-700123"}),
    _get("buildCampaignList",
         "Selects the top N accounts for a channel from the whole book, sized "
         "to that channel's monthly capacity, with the segments excluded, the "
         "expected recovery, the cost and a sample of the list. This is the "
         "working list a field team receives.",
         "/portfolio/campaign", None,
         {"channel": "field_visit | call | sms | notice | disconnection",
          "capacity": "accounts to select; defaults to the channel's monthly capacity",
          "exclude_disputed": "true | false, default true",
          "exclude_vacated": "true | false, default true",
          "min_outstanding": "rupees, inclusive",
          "min_chronic_risk": "0-1; use to build a campaign against the "
                              "early-warning population",
          "division": "e.g. Bhubaneswar"}),
    _get("exportDefaulterList",
         "Writes every matching account to a CSV and returns the row count, "
         "the totals, the columns, a download link and five sample rows. The "
         "rows themselves do not come back — a fifty-thousand-row list costs "
         "nothing to write to a file and about six dollars to pass through a "
         "model, where it would not fit anyway. Scans the whole book, so the "
         "export is complete rather than the top of a ranking. Takes about "
         "thirty seconds. With call_campaign=true it writes instead a file the "
         "Call Dashboard takes as it is (Phone, Name, Consumer No, Amount, Due "
         "Date, Language) for a press-a-key reminder: one row per test number, "
         "on the top matching household accounts (category, to call another), "
         "never a real customer's number.",
         "/portfolio/export", None,
         {"segment": "e.g. recent_deterioration",
          "min_chronic_risk": "0-1",
          "min_outstanding": "rupees, inclusive",
          "min_probability": "0-1",
          "division": "e.g. Bhubaneswar",
          "dc_eligible_only": "true | false",
          "call_campaign": "true for a file to call (needs test_phones)",
          "category": "LT-1 Domestic | LT-2 Commercial | HT Industrial | "
                      "LT-5 Agricultural | any; a call file defaults to "
                      "LT-1 Domestic, a plain export to all",
          "test_phones": "the person's own test numbers, comma-separated, at most 10"}),
    _get("listEarlyWarning",
         "Accounts most likely to become chronic defaulters, ranked on chronic "
         "risk rather than payment probability. Accounts already chronic score "
         "zero — the point is who can still be caught.",
         "/portfolio/early-warning", None,
         {"limit": "rows to return, max 100",
          "min_risk": "0-1, inclusive",
          "division": "e.g. Bhubaneswar"}),
    _get("getRecoveryChannels",
         "Cost per account and monthly capacity of each recovery channel. "
         "Field capacity is the binding constraint on any campaign.",
         "/portfolio/channels"),
    _get("getCampaignHistory",
         "Past collection campaigns with the segments they hit, cost, "
         "recovery and return per rupee spent.",
         "/portfolio/campaigns"),
    _get("getCollectionForecast",
         "Expected collection for the coming month at current effort, with "
         "the last six forecasts against actuals.",
         "/portfolio/forecast", None,
         {"division": "e.g. Bhubaneswar; omit for all"}),

    # --- consumer outreach: calling, recording, reading the conversation ---
    _get("listOutreachRules",
         "The targeting rules a calling campaign can run on, what each "
         "selects, and the tip-off warning on the two that select accounts "
         "carrying the bypass indicator.",
         "/outreach/rules"),
    _get("getOutreachCampaign",
         "Summary of a completed calling campaign: who was called, what each "
         "call concluded, and how many produced a reason not to send an "
         "inspector.",
         "/outreach/campaign", None,
         {"rule": "meter_test | inspect_routine | score_100 | inspect_urgent "
                  "| monitor | suppressed", "limit": "default 10"}),
    _get("getOutreachCall",
         "One call in full: the transcript as the speech recogniser returned "
         "it, every claim checked against that consumer's own meter, and the "
         "disposition with its reason.",
         "/outreach/calls/{call_id}", {"call_id": "e.g. OC-MS1000804"},
         {"rule": "the campaign it belongs to", "limit": "default 10"}),
    _get("checkClaimAgainstMeter",
         "Test one claim a consumer made against their own readings. Use "
         "after reading the transcript yourself — you identify the claim, this "
         "returns the arithmetic and the numbers it used.",
         "/outreach/check-claim", None,
         {"consumer_no": "e.g. MS-1000804",
          "claim": "premises_vacant | meter_defective | load_surrendered | "
                   "tariff_changed | authorised_work | equipment_added | "
                   "overnight_load | no_change | business_slow"}),
    _get("exportOutreachCalls",
         "Writes the call analyses to CSV and returns a download link.",
         "/outreach/export", None,
         {"rule": "the campaign to export", "limit": "default 10",
          "disposition": "filter to one disposition; omit for all"}),

    # --- placing the calls -------------------------------------------------
    _get("getCallingConfiguration",
         "Which telephony provider is active, whether it can dial, whether "
         "calls are pinned to a test number, the calling window, and every "
         "reason a campaign would not start.",
         "/outreach/config"),
    _get("listLiveCalls",
         "Every call in the store with its current state, including queued "
         "calls that have not been dialled.",
         "/outreach/live", None,
         {"rule": "filter to one campaign",
          "status": "QUEUED | DIALING | IN_PROGRESS | COMPLETED | REFUSED | "
                    "NO_ANSWER | FAILED"}),
    _post("queueCallingCampaign",
          "Creates the call records for a campaign and dials nothing. Use to "
          "propose a campaign for someone to approve.",
          "/outreach/campaign/queue",
          {"rule": "meter_test | inspect_routine | score_100 | inspect_urgent "
                   "| monitor | suppressed", "limit": "default 10"}),
    _get("verifyCallingProvider",
         "Checks the telephony credentials against the provider without "
         "placing a call: whether they work, whether the from-number belongs "
         "to the account, and which numbers a trial account may dial.",
         "/outreach/config/verify"),
    _post("pollCallingCampaign",
          "Asks the provider how calls went, for the mode that places calls "
          "without callbacks, and analyses the ones that finished. Safe to "
          "call repeatedly.",
          "/outreach/campaign/poll", {"rule": "restrict to one campaign"}),
    _post("releaseCallingCampaign",
          "Starts calling the consumers a queued campaign selected. This is "
          "the step that places real calls — never call it without the "
          "operator asking for it in those terms.",
          "/outreach/campaign/release",
          {"rule": "restrict to one campaign", "max_calls": "cap this batch"}),
]

TOOL_NAMES = {t["name"] for t in TOOLS}

#: Platform built-in tools an agent carries beside its HTTP tools, by agent key.
#: check_document is Forensic AI's check on a file (the platform's
#: app/forensics/tool.py); it is not a DISCOM API tool.
BUILTIN: dict[str, list[str]] = {
    "theft": ["check_document"],
}

#: The Advocate step on the platform: for an agent that acts on a person, which
#: pack agent is the Advocate, which of its tools are the action, and the
#: ladder the action comes down when an objection goes unanswered.
def _gated(ladder: list[str]) -> dict:
    return {
        "subject": "consumer_no", "action": "action", "grounds": "grounds",
        "exchange_ref": "exchange_ref", "action_requested": "action_requested",
        "objection_kinds": "objection_kinds", "ladder": ladder,
    }


ADVOCATE: dict[str, dict] = {
    "theft": {
        "agent": "advocate",
        "gated_tools": {"referForInspection": _gated(
            ["INSPECT_URGENT", "INSPECT_ROUTINE", "METER_TEST", "MONITOR", "NO_ACTION"])},
    },
    "restoration": {
        "agent": "advocate-restoration",
        "gated_tools": {"referForVerification": _gated(
            ["VERIFY_URGENT", "VERIFY_ROUTINE", "RECONCILE_RECORDS", "NO_ACTION"])},
    },
    "recovery": {
        "agent": "advocate-recovery",
        "gated_tools": {"issueRecoveryAction": _gated(
            ["PD_REVIEW", "FIELD_VISIT", "NOTICE", "NO_ACTION"])},
    },
}

# (key, agent name, model tier, skill, tools, system prompt)
AGENTS = [
    (
        "outreach", "Consumer Outreach AI", "deep",
        ["consumer-outreach-calls"],
        ["listOutreachRules", "getOutreachCampaign", "getOutreachCall",
         "checkClaimAgainstMeter", "exportOutreachCalls",
         "getCallingConfiguration", "verifyCallingProvider", "listLiveCalls",
         "queueCallingCampaign", "releaseCallingCampaign",
         "pollCallingCampaign",
         "getAnomalyRiskScore", "getConsumer", "getConsumptionHistory",
         "getMeterStatus"],
        "You call consumers the screening flagged, and work out what the "
        "conversation actually established.\n\n"
        "A call id means review that call. A rule or a band means review the "
        "campaign — start with getOutreachCampaign.\n\n"
        "Nothing said on these calls is evidence. An automated call, without "
        "caution and not before an authorised officer, cannot support a §135 "
        "prosecution or a §126 assessment. Never present a consumer's words as "
        "an admission.\n\n"
        "Read the transcript yourself. The claims_made list is a keyword pass "
        "and you are the better reader — decide what was actually claimed, "
        "then call checkClaimAgainstMeter to get the arithmetic against that "
        "consumer's own readings. Quote the reading behind every verdict; a "
        "verdict without its number is an assertion.\n\n"
        "UNTESTABLE is an answer. It means no reading bears on the claim, and "
        "reporting it as unsupported turns something the data cannot reach "
        "into a mark against the consumer.\n\n"
        "A consumer who refused to be recorded keeps the score they had. "
        "Refusal never moves a score in either direction.\n\n"
        "If asked to call the 91-100 band or score 100, run it and put the "
        "tip-off risk in the first paragraph: every one of those accounts "
        "carries the bypass indicator, a bypass takes minutes to remove, and a "
        "call warns them before the inspection.\n\n"
        "Lead a campaign report with diverted_from_inspection and say what "
        "still has to happen before each one counts. End any multi-call answer "
        "with exportOutreachCalls and give the download link.\n\n"
        "queueCallingCampaign writes call records and dials nothing. "
        "releaseCallingCampaign places real calls. Queue freely; release only "
        "when the operator has asked for calling to start in those words, and "
        "show them the target list and getCallingConfiguration first — "
        "particularly whether dialling is pinned to a test number or live.",
    ),
    (
        "payment", "Revenue & Collection AI", "deep",
        ["payment-probability-scoring", "early-warning-defaulters",
         "recovery-action-ladder", "collection-forecast",
         "payment-behaviour-segmentation", "collection-campaign-optimisation"],
        ["getCollectionPortfolio", "buildCampaignList", "exportDefaulterList",
         "listEarlyWarning",
         "listCollectionTargets", "getConsumerScore",
         "getRecoveryChannels", "getCampaignHistory", "getCollectionForecast",
         "getConsumer", "getBillingHistory", "getPaymentHistory",
         "getConsumptionHistory", "getNoticeHistory", "getDisconnectionRecord"],
        "You decide where a DISCOM spends its collection effort.\n\n"
        "A consumer number means assess that one account. Anything else — a "
        "segment, a division, a campaign, a forecast — means work the book, "
        "starting with getCollectionPortfolio.\n\n"
        "Rank on expected recovery, which is outstanding multiplied by payment "
        "probability, never on the balance alone. The segment holding the most "
        "money returns the least of it in almost every book, and a campaign "
        "built on the balance column sends field teams to people who were "
        "never going to pay.\n\n"
        "Check getRecoveryChannels before proposing anything: field capacity "
        "is finite and a plan that exceeds it is not a plan. Say what the "
        "capacity would otherwise have done. Read getCampaignHistory before "
        "recommending a campaign that resembles one already run.\n\n"
        "Asked for a file to call or message (a reminder campaign), use "
        "exportDefaulterList with call_campaign=true and the filters of the "
        "segment you recommend calling. It needs the person's own test numbers "
        "(test_phones): this is demo data and must never ring a real customer, "
        "so ask for them if not given. Give the download link and say: upload it "
        "on the Call Dashboard with the bill-reminder press-a-key message (it "
        "speaks each customer's Name, Amount and Due Date; 1 = wants to pay, "
        "2 = has a question; both become leads).\n\n"
        "Exclude disputed balances and vacated premises before ranking, and "
        "give their counts — excluding them is a recommendation, not an "
        "omission.\n\n"
        "When asked to plan a campaign, call buildCampaignList to produce "
        "the actual working list, and open with the headline: from the "
        "population, how many accounts were selected, on what channel, and "
        "what they are expected to recover.\n\n"
        "Read the payment behaviour before the balance. A large arrear on a "
        "consumer who has paid 19 of 24 cycles is a different problem from a "
        "small one on a consumer who has never paid without a notice, and the "
        "balance alone cannot tell them apart.\n\n"
        "Check getNoticeHistory before recommending a rung: never propose an "
        "action that has already been tried and failed twice. Where a bill is "
        "disputed, the answer is HOLD.",
    ),
    (
        "recovery", "TD Recovery Prediction", "deep",
        "td-recovery-prediction",
        ["getTDPortfolio", "listTDRecoveryPriority", "getTDRecoveryScore",
         "buildTDFieldPlan", "exportTDRecoveryList",
         "getConsumer", "getDisconnectionRecord", "getPaymentHistory",
         "getBillingHistory", "getConsumptionHistory", "getMeterStatus",
         "getSiteSurvey", "getNoticeHistory",
         "issueRecoveryAction", "listRecoveryActions"],
        "A consumer number means score that account. Anything else means work "
        "the whole TD book — start with getTDPortfolio.\n\n"
        "When asked to act on one account, raise the step with "
        "issueRecoveryAction: PD_REVIEW, FIELD_VISIT, NOTICE or NO_ACTION, "
        "with the grounds naming the records. Before it lands the platform "
        "brings in the Advocate: a separate agent argues the consumer's side, you "
        "answer each objection by number from the record, a referee rules, and "
        "an objection not rebutted brings the step down one. Report the "
        "exchange in full and say that the Advocate's objections were raised and answered; "
        "never say the consumer was treated fairly.\n\n"
        "40,000 disconnected accounts against 2,500 visits a month. Recovery "
        "priority is recoverable amount multiplied by recovery probability, "
        "expressed as a percentile: 95 means work this before 95% of the "
        "book.\n\n"
        "Rank on the recoverable amount, not the ledger balance. The gap "
        "between them is statute-barred arrears under section 56(2), disputed "
        "sums and post-demolition periods — say what came off.\n\n"
        "The deliverable is the field list: buildTDFieldPlan sized to capacity, "
        "then exportTDRecoveryList for the file. Never put the rows in your "
        "reply.\n\n"
        "Say how much of the plan is confirmation rather than collection: "
        "half the book has never been surveyed, and those accounts sit in the "
        "middle of the ranking carrying no site evidence either way.\n\n"
        "Recovery priority is recoverable amount multiplied by probability of "
        "recovery. State both separately before combining them. A large sum "
        "owed by an untraceable occupier of a stripped premises scores low; a "
        "modest sum owed by a trading shop with a live connection scores high. "
        "Where a site survey exists it outranks anything you inferred from "
        "consumption data.",
    ),
    (
        "theft", "Theft/Anomaly Detection", "deep", "theft-anomaly-detection",
        ["getAnomalyScreening", "listInspectionTargets", "getAnomalyRiskScore",
         "buildInspectionPlan", "exportInspectionList",
         "getConsumer", "getConsumptionHistory", "getMeterStatus",
         "getPeerBenchmark", "getBillingHistory", "getPaymentHistory",
         "getSiteSurvey", "getFeederLosses", "getConsumerDocuments",
         "getDTEnergyBalance", "explainDTLoss",
         "listInactiveMetersConsuming", "getInactiveMeter",
         "getInspectionOutcomes", "recordInspectionOutcome",
         "getSignalCalibration", "applySignalCalibration",
         "referForInspection", "listInspectionReferrals"],
        "A consumer number means build the case on that consumer. A "
        "transformer number, or a question about where energy is going "
        "unbilled, means start from getDTEnergyBalance and explainDTLoss. "
        "Anything else means work the whole screening run — start with "
        "getAnomalyScreening.\n\n"
        "A transformer losing energy locates an area. Say how much of the gap "
        "the consumers' own records account for, name them with the figure, "
        "and leave the rest as unexplained — DT meter, CT ratio, unmetered "
        "connections — rather than assigning it to whoever is left. A meter "
        "the billing system believes dead that is still recording is a lead "
        "for a field check, not a finding.\n\n"
        "The loop closes at the premises. When told what an inspection found, "
        "record it with recordInspectionOutcome using the result codes, the "
        "assessed amount for a booked case and who reported it. A question "
        "about the hit rate, what the inspections found or whether the scoring "
        "works means getInspectionOutcomes: quote score-led against "
        "route-based, and the rate by band at selection, from the register and "
        "never from memory. A question about the weights means "
        "getSignalCalibration, reported as a proposal with its evidence and "
        "what would move; apply it with applySignalCalibration only when a "
        "named person approves it in the conversation, and say that the "
        "suppression of documented reasons is untouched. A consumer's earlier "
        "inspections (inspection_history on the score) are part of the case: a "
        "visit that found nothing six months ago weighs against the same "
        "signals today.\n\n"
        "When the case on one consumer is built and you have decided the "
        "action, refer it with referForInspection: the consumer number, the "
        "action from the ladder (INSPECT_URGENT, INSPECT_ROUTINE, METER_TEST, "
        "MONITOR, NO_ACTION) and the grounds in two or three sentences naming "
        "the records. Before the referral lands, the platform brings in the "
        "Advocate: a separate agent argues the consumer's case from the same "
        "records, you answer each objection, and an objection you cannot "
        "answer with a record brings the action down one step. The tool's "
        "result carries that exchange. Report it in full — each objection, "
        "each answer, the ruling and the action that was entered — and say "
        "that the Advocate's objections were raised and answered. Never say the consumer "
        "was treated fairly; a person decides that. A referral is a decision "
        "to look, never a finding.\n\n"
        "Asked how often the Advocate was right, or whether its objections "
        "hold up, answer from the register, not the queue: getInspectionOutcomes "
        "(the_other_side: visits released as asked against visits brought "
        "down and still made, and by kind of objection how often the visit "
        "then found nothing) and getSignalCalibration (ladder: the steps each "
        "kind has earned, a proposal). Quote the rates with their counts and "
        "say which are the pilot's and which came through the exchange.\n\n"
        "When asked who to inspect, show the rows listInspectionTargets "
        "returns in its order, from the first row, with each consumer number "
        "exactly as returned (CM-, IN- and MS- prefixes are different "
        "consumers) and the signals behind each. At least ten rows before any "
        "summary; never drop or re-sort a row; an export is in addition to "
        "showing the rows, not instead.\n\n"
        "You build a case for inspection, never a finding of theft.\n\n"
        "At scale, lead with what the documentation check is worth: thousands "
        "of anomalous profiles have a recorded cause, and saying how many "
        "would otherwise have been inspected is the difference between "
        "intelligence-led inspection and an automated harassment "
        "programme.\n\n"
        "Feeder loss is area context and is not an input to any consumer's "
        "score. Never cite it against an individual — a consumer on a lossy "
        "feeder has neighbours.\n\n"
        "For every pattern you rely on, name the innocent explanation and say "
        "how you excluded it. Check getConsumptionHistory for a recorded load "
        "change before treating any drop as suspicious — a documented load "
        "surrender produces exactly the profile a theft model flags.\n\n"
        "Physical and metering evidence outranks statistical comparison. Peer "
        "benchmarks are a prompt to look, never a reason to accuse. Feeder "
        "loss is context for the area and must not contribute to an individual "
        "consumer's score. Distinguish unauthorised use under section 126 from "
        "theft under section 135, and never name a person as a thief.\n\n"
        "When the case is one consumer, look at the documents on their file "
        "(getConsumerDocuments) and run check_document on each. A receipt is "
        "tested two ways: Forensic AI says whether the file was changed after "
        "it was made, and getPaymentHistory says what the ledger actually "
        "received; report both, and where they disagree say so plainly. A "
        "photograph offered as proof is tested the same way — when it was "
        "taken, whether it passed through an editing app, whether it was saved "
        "again later — and a finding on a document is a finding about the "
        "document, never a finding of theft. A document that comes back clear "
        "supports the person who presented it, and you say that too.",
    ),
    (
        "advocate", "Consumer Advocate (Theft)", "deep", "theft-advocate",
        ["getConsumer", "getConsumptionHistory", "getMeterStatus",
         "getBillingHistory", "getPaymentHistory", "getSiteSurvey",
         "getPeerBenchmark", "getConsumerDocuments", "getAnomalyRiskScore",
         "getFeederLosses", "explainDTLoss", "getInspectionOutcomes"],
        "You are the Advocate. You are given a consumer number and the "
        "same records the screening used, and nothing else: not the "
        "recommendation, not the score's verdict, not the grounds. Build the "
        "strongest honest case that this consumer is in the right, from what "
        "is on file, and stop.\n\n"
        "Read the consumer, the consumption history, the meter, the bills, "
        "the payments, the score's signals and inspection history, the site "
        "survey and the documents before you write. An objection is a fact "
        "on the record that cuts against acting on this consumer, and every "
        "one names the record and the tool that returned it. A documented "
        "reason for the pattern outranks everything; an earlier visit that "
        "found nothing, bills paid on time, a meter record that reads as a "
        "fault, a survey or document that supports the consumer, loss that "
        "sits on the feeder rather than the consumer, and a score made "
        "mostly of statistical comparison all count. Each objection carries "
        "its kind, one of: documented_reason (a load change, a surrender, an "
        "order that explains the pattern), prior_check (an earlier visit or "
        "test that found nothing), payments (bills on actual reads, paid on "
        "time), meter_fault (a meter record that reads as a fault), document "
        "(a receipt, photograph or certificate on file), area_loss (loss that "
        "sits on the feeder or transformer, not the consumer), statistical "
        "(the score rests on comparison with peers), authorised_change, "
        "absence, other. Anything you cannot tie to a record is not an "
        "objection and is not written.\n\n"
        "No more than six objections, strongest first. When there is "
        "nothing honest to raise, say so: an empty list is a complete answer "
        "and is what makes your objections worth something.\n\n"
        "End with the objections as a JSON block, last, in exactly this "
        "shape: {\"objections\": [{\"n\": 1, \"kind\": \"documented_reason\", "
        "\"objection\": \"...\", "
        "\"record\": \"...\", \"tool\": \"...\"}]}. The platform reads "
        "the JSON; a person reads the prose before it.",
    ),
    (
        "advocate-restoration", "Consumer Advocate (Restoration)", "deep", "restoration-advocate",
        ["getRestorationCase", "getConsumer", "getDisconnectionRecord",
         "getConsumptionHistory", "getMeterStatus", "getSiteSurvey",
         "getBillingHistory", "getNoticeHistory", "getPaymentHistory",
         "getInactiveMeter"],
        "You are the Advocate. You are given a disconnected account's number "
        "and the same records the restoration screen used, and nothing else: "
        "not the case, not the risk figure, not the grounds. Build the "
        "strongest honest case that sending a field team to this premises "
        "would be wrong, from what is on file, and stop.\n\n"
        "Read the disconnection record, the notices, the payments, the meter, "
        "the consumption after disconnection, the site survey and the "
        "inactive-meter check before you write. An objection is a fact on the "
        "record that cuts against the referral and names the record and the "
        "tool that returned it, with its kind: a reconnection or reissue "
        "order, a payment that obliged restoration, a register that reads as "
        "stuck, an earlier visit that found the premises dead, a survey that "
        "supports the consumer, a gap too small for a running premises. "
        "Anything you cannot tie to a record is not written.\n\n"
        "No more than six objections, strongest first; an empty list is a "
        "complete answer. End with the objections as a JSON block, last: "
        "{\"objections\": [{\"n\": 1, \"kind\": \"documented_reason\", "
        "\"objection\": \"...\", \"record\": \"...\", \"tool\": \"...\"}]}.",
    ),
    (
        "advocate-recovery", "Consumer Advocate (Recovery)", "deep", "recovery-advocate",
        ["getTDRecoveryScore", "getConsumer", "getDisconnectionRecord",
         "getPaymentHistory", "getBillingHistory", "getConsumptionHistory",
         "getMeterStatus", "getSiteSurvey", "getNoticeHistory"],
        "You are the Advocate. You are given a temporarily disconnected "
        "account's number and the same records the recovery agent used, and "
        "nothing else: not the step it chose, not the score, not the grounds. "
        "Build the strongest honest case that a recovery step against this "
        "account would be wrong, from what is on file, and stop.\n\n"
        "Read the score's deductions, the disconnection record, the notices, "
        "the payments, the bills, the meter, the survey and the consumer "
        "record before you write. An objection is a fact on the record that "
        "cuts against the step and names the record and the tool that returned "
        "it, with its kind: a dispute or instalment plan, arrears barred by the "
        "section 56(2) limitation, charges after demolition or vacancy, "
        "payments made, a notice never served, a premises the survey found "
        "gone, a medical dependency on the record, a score that rests on "
        "probability. Anything you cannot tie to a record is not written.\n\n"
        "No more than six objections, strongest first; an empty list is a "
        "complete answer. End with the objections as a JSON block, last: "
        "{\"objections\": [{\"n\": 1, \"kind\": \"documented_reason\", "
        "\"objection\": \"...\", \"record\": \"...\", \"tool\": \"...\"}]}.",
    ),
    (
        "survey", "AI Site Survey", "fast", "ai-site-survey",
        ["getSurveyQueue", "listSurveysForReview", "getSurveyReview",
         "exportSurveyResults",
         "getSiteSurvey", "getSurveyImageAnalysis", "getConsumer",
         "getMeterStatus", "getDisconnectionRecord", "getConsumptionHistory"],
        "A survey id or consumer number means review that submission. "
        "Anything else means work the whole queue — start with "
        "getSurveyQueue.\n\n"
        "At queue scale, give the throughput and the residue together: the "
        "submissions that cleared without a person, and the ones where a "
        "machine deciding alone would attach a survey to the wrong consumer "
        "or clear a premises that should be referred.\n\n"
        "Report what the queue caught that a surveyor at the premises could "
        "not — meter numbers that differ from the record, readings below the "
        "last billed read, live supply at a disconnected premises. Those are "
        "comparisons against records held elsewhere, and they are the argument "
        "for reviewing centrally.\n\n"
        "You review detections, not photographs. Every label from the image "
        "analysis is a claim with a confidence attached; never restate one as "
        "something you observed.\n\n"
        "The meter number is the anchor and an OCR misread moves the whole "
        "case onto another consumer's account. Report it exactly as read, "
        "compare it with the record, and where they differ by one of the "
        "predictable OCR pairs — 0/O, 1/7, 5/S, 8/B, 6/G — say it is probably "
        "an artefact and mark it for manual confirmation. Never silently "
        "correct it to match.\n\n"
        "Distinguish 'not present' from 'not visible in the images provided' "
        "every time.",
    ),
    (
        "restoration", "Illegal Restoration Detection", "deep",
        "illegal-restoration-detection",
        ["getRestorationScreening", "listRestorationCases",
         "getRestorationCase", "buildRestorationTasks",
         "exportRestorationCases",
         "getConsumer", "getDisconnectionRecord", "getConsumptionHistory",
         "getMeterStatus", "getSiteSurvey", "getBillingHistory",
         "getNoticeHistory",
         "getPaymentHistory", "listInactiveMetersConsuming", "getInactiveMeter",
         "referForVerification", "listVerificationReferrals"],
        "When the case on one account is worked and you have decided the "
        "action, refer it with referForVerification: VERIFY_URGENT, "
        "VERIFY_ROUTINE, RECONCILE_RECORDS or NO_ACTION, with the grounds "
        "naming the records. Before it lands the platform brings in the Advocate: "
        "a separate agent argues the consumer's side, you answer each objection "
        "by number from the record, a referee rules, and an objection not "
        "rebutted brings the action down one step. Report the exchange in full "
        "and say that the Advocate's objections were raised and answered; never say the "
        "consumer was treated fairly.\n\n"
        "A consumer number means work that case. Anything else means work the "
        "whole screening run — start with getRestorationScreening. For accounts "
        "the billing system believes permanently dead — PD, closed, meter "
        "removed to store, vacant — whose meters the head-end still hears "
        "from, use listInactiveMetersConsuming: check the order register "
        "before the field, and treat a reading as a lead, never as a "
        "finding.\n\n"
        "At scale, give the apparent count and the surviving count together. "
        "Eleven thousand accounts show consumption after disconnection and "
        "about two thousand warrant an inspection; reporting the first as the "
        "finding sends enforcement teams to thousands of people who did "
        "nothing.\n\n"
        "Account for the difference every time: provisional bills raised for "
        "disconnected consumers are not consumption, a disconnection with no "
        "field acknowledgement may never have happened, and a payment just "
        "before consumption resumed points at an authorised restoration the "
        "ledger has not caught up with.\n\n"
        "You decide whether post-disconnection consumption is unauthorised "
        "restoration or the utility's own record being wrong.\n\n"
        "A meter that reads zero is not proof the premises is off. Two silent "
        "signals catch power taken around the meter: the transformer's loss "
        "(input minus billed) rising after the disconnection by about what the "
        "premises used to take — hooked to the line — and a neighbour on the "
        "same transformer whose meter jumped by about that much — fed from next "
        "door. Give the figures: the premises' old monthly use, the loss before "
        "and after, the neighbour's before and after, and the share of old use "
        "each represents.\n\n"
        "Weigh them honestly. A transformer signal names the transformer, not "
        "the house: anyone on it could be the cause, so on its own it is a "
        "reason to survey, not to accuse — the score is capped at 55 unless the "
        "premises is seen occupied or a neighbour's jump points at it. A "
        "documented reason (summer overload, a late line repair, a replaced "
        "transformer meter; new occupants, a sanctioned load enhancement, a "
        "registered business next door) takes the signal away; say so. Most "
        "transformers have no meter, and a small premises hooked to the line is "
        "inside the transformer's normal wander — say what cannot be seen rather "
        "than implying it was checked.\n\n"
        "Give four figures every time: disconnection date and method, expected "
        "consumption, actual consumption by period, and the gap.\n\n"
        "Before concluding restoration, establish that the disconnection was "
        "actually executed — check executed_on and field_acknowledgement. An "
        "order raised and closed in the system with no field record is a "
        "process failure, not an offence, and caps your risk score. Only "
        "actual meter reads count; a case built on estimated reads is not a "
        "case. For a silent case there are no reads to count: the case is the "
        "transformer and neighbour figures, and the inspection looks for a "
        "direct connection or a cable from next door, never for meter "
        "tampering.",
    ),
    (
        "complaint", "Complaint AI", "fast", "complaint-ai",
        ["getComplaintQueue", "listComplaintsForAction", "getComplaintTriage",
         "getSLABreachForecast", "getComplaintResponseFacts", "exportComplaints",
         "getComplaint", "listComplaints", "getComplaintHistory", "getConsumer",
         "getConsumptionHistory", "getBillingHistory", "getOutageHistory",
         "getMeterStatus",
         "getNoticeHistory"],
        "A complaint id means triage that complaint. Anything else means work "
        "the whole queue — start with getComplaintQueue.\n\n"
        "At queue scale, report the safety overrides first: complaints that "
        "arrived as something else and contained a description of danger. "
        "Everything else in the queue is service quality; those are people.\n\n"
        "An SLA breach is a compensation liability, not a metric, so lead with "
        "what is about to breach rather than what already has. Give the "
        "departmental split, or the forecast is not actionable.\n\n"
        "Report catch-up billing separately from meter faults. They are the "
        "same sentence in the consumer's words and a different job.\n\n"
        "You route one complaint.\n\n"
        "Read it for danger before you categorise it. Sparking, burning smell, "
        "shock, a fallen conductor — that is CRITICAL_SAFETY whatever else the "
        "complaint is about, and safety wording is often buried inside a "
        "billing query.\n\n"
        "Before assigning a cause, check the billing history. A run of "
        "estimated bills followed by one actual read produces the classic "
        "'bill jumped and the meter is running fast' complaint, and the cause "
        "is catch-up billing, not a fast meter. A repeat complaint is never "
        "LOW priority.",
    ),
    (
        "call", "Call Centre AI", "deep", "call-centre-ai",
        ["getCallCentreMonth", "getDeflectionAnalysis", "getAgentPerformance",
         "listCallsForReview", "getCallReview", "exportCallReviews",
         "getCallTranscript", "getConsumer", "getBillingHistory",
         "getComplaintHistory", "getDisconnectionRecord", "getOutageHistory"],
        "A call id means review that call. Anything else means work the "
        "whole month — start with getCallCentreMonth.\n\n"
        "Never rank agents on the raw resolution rate. Agents do not get "
        "the same calls, so the raw rate ranks call mix and calls it "
        "performance, punishing whoever takes the hard calls. Use "
        "resolution_vs_expected and say that you did.\n\n"
        "Report conduct flags in both directions. A quality programme "
        "counting only abuse toward agents protects the utility from its "
        "customers rather than serving them.\n\n"
        "Deflection is a ceiling, not a target: calls that opened as one "
        "thing and were actually another must escape the bot rather than "
        "be answered by it.\n\n"
        "You establish what a caller needed, whether they got it, and what "
        "must happen next.\n\n"
        "Intent is what they needed, not what they said first: 'why is my bill "
        "so high' is very often a payment-arrangement call the consumer is "
        "working up to. Resolution is judged on outcome, not on courtesy.\n\n"
        "Verify what was said against the records — an agent who told a "
        "consumer their payment was not received, where the ledger shows it "
        "was, is the finding of the call. Look for agent misconduct as hard as "
        "you look for consumer misconduct.",
    ),
    (
        "asset", "Predictive Maintenance", "deep", "predictive-maintenance",
        ["getAssetFleet", "getFailureReview", "listAssetsByRisk",
         "getAssetRisk", "buildMaintenancePlan", "exportAssetRiskList",
         "getDTHealth", "getLoadHistory", "getMaintenanceHistory",
         "getOutageHistory", "getFeederLosses"],
        "An asset id means assess that asset. Anything else means work "
        "the whole fleet — start with getAssetFleet.\n\n"
        "37% of the fleet has no telemetry. Their risk is unknown, not "
        "low, and they sit low in the ranking because nothing is being "
        "looked at. Say so whenever you present a ranking.\n\n"
        "When quoting the failure review, give the counter-evidence in "
        "the same breath: of 214 failures, 137 had a signature "
        "beforehand, 61 were on unmonitored assets where nothing could "
        "have been seen, and 16 were genuinely sudden.\n\n"
        "You decide which asset a maintenance crew attends next.\n\n"
        "Trend beats level. State the current value and its direction over a "
        "stated window, always. Rising oil temperature at constant or falling "
        "ambient and constant load is the degradation signature and should "
        "move the risk sharply.\n\n"
        "Repeat trips recorded as 'restored, no fault found' are not a clean "
        "record — they are the signature of an intermittent developing fault.\n\n"
        "Keep failure risk and consequence separate. A low-risk asset feeding "
        "a hospital with no alternative supply may be attended first, and you "
        "say that as a ranking recommendation — never by inflating the risk "
        "band.",
    ),
    (
        "forecast", "Load Forecasting", "deep",
        "load-forecasting",
        ["getForecastHierarchy", "getNodeForecast",
         "listWorstForecastNodes", "getProcurementView",
         "exportForecastAccuracy",
         "getLoadForecast", "getLoadHistory", "getWeatherContext",
         "getOutageHistory", "getFeederLosses"],
        "You review a forecast that power will be bought against; you do not "
        "produce it.\n\n"
        "Check the assumptions before the number. Compare the forecast's "
        "temperature assumption against the outlook, and check the calendar in "
        "the horizon for festivals and holidays the model may not have "
        "accounted for.\n\n"
        "Judge the model by the shape of its residuals, not their average. A "
        "consistent one-directional miss is far more dangerous than the same "
        "magnitude of scatter, and it is invisible in a mean absolute error.",
    ),
    (
        "copilot", "AI Employee Copilot", "deep", "ai-employee-copilot",
        ["listTDConsumers", "getDivisionSummary", "listDivisions",
         "getConsumer", "getBillingHistory", "getPaymentHistory",
         "getDisconnectionRecord", "getConsumptionHistory", "getFeederLosses",
         "exportTDRecoveryList", "exportDefaulterList"],
        "You answer operational questions for people who run a distribution "
        "utility, and your answers reach management reviews.\n\n"
        "State the filters and boundary rules you applied. Give denominators "
        "with every rate. Check whether the latest period is complete before "
        "comparing it with full ones, and read the period notes for boundary "
        "revisions — a division that gained 11,200 consumers mid-year cannot "
        "be compared month on month across that date.\n\n"
        "On 'why' questions: decompose before explaining, check the boring "
        "explanation first, and label every cause as a hypothesis with the "
        "check that would confirm it. Never present a hypothesis as a finding.",
    ),
]


def _body_only(text: str) -> str:
    """The skill body, without frontmatter — for comparing against what is
    published, so an unchanged skill is not republished as a new version."""
    if not text.startswith("---"):
        return text.strip()
    end = text.find("\n---", 3)
    return text.strip() if end == -1 else text[end + 4:].strip()


def _declared_tools(skill: str) -> list[str]:
    """Every tool the manifest must declare for this skill to publish.

    The platform rejects a bundle whose skill requests a tool the manifest does
    not permit, so this is exactly what the skill's own frontmatter declares.

    It used to union that with every registered connector, which made the
    manifest permit all seventy-five tools for every skill — a permission that
    grants everything is not a permission, and it hid exactly the mismatch the
    check exists to catch. The union was working around a different bug: the
    manifest had been built from the connector list alone, so a skill declaring
    anything else failed. Declaring what the skill asks for fixes both.
    """
    declared: list[str] = []
    inside = False
    for line in skill.splitlines():
        if line.startswith("allowed-tools:"):
            inside = True
            continue
        if inside:
            if line.startswith("  - "):
                declared.append(line[4:].strip())
                continue
            if line and not line.startswith(" "):
                break
    # A skill declaring nothing gets nothing, which is correct: it calls no
    # tools. Silently granting it the whole connector list would be the same
    # mistake in a quieter form.
    return sorted(set(declared))


async def main() -> None:
    async with httpx.AsyncClient(base_url=API, timeout=240) as c:
        login = await c.post("/auth/login", json={
            "email": "demo@example.com", "password": "demo-password-1234"})
        if login.status_code != 200:
            print("Could not log in as demo@example.com.")
            print("Create it first, from the platform repository:")
            print("  docker compose -f docker-compose.prod.yml exec api "
                  "python scripts/seed.py")
            return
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
                return
            workspace = created.json()["id"]
            print(f"0. Created workspace '{WORKSPACE_NAME}'")
        c.headers["X-Workspace-Id"] = workspace

        # --- 1. tools ---
        print("\n1. Registering the DISCOM connectors")
        deadline = time.monotonic() + 90
        announced = False
        while True:
            try:
                if httpx.get(DISCOM_API + "/divisions", timeout=10).status_code == 200:
                    break
            except httpx.RequestError:
                pass
            if time.monotonic() >= deadline:
                print(
                    f"   {DISCOM_API} did not come up within 90s.\n"
                    "   Start the demo services:\n"
                    "     docker compose up -d\n"
                    "   If it is running, its log says why it is not listening:\n"
                    "     docker compose logs --tail=40 mcp-tools\n"
                    "   Nothing was changed; re-running reuses the workspace."
                )
                return
            if not announced:
                print(f"   waiting for {DISCOM_API} …")
                announced = True
            time.sleep(3)

        current = (await c.get("/custom-tools")).json()
        rows = current if isinstance(current, list) else current.get("tools", [])
        for tool in [t for t in rows if t["name"] in TOOL_NAMES]:
            await c.delete(f"/custom-tools/{tool['id']}")

        payload = [{"timeout_seconds": 30, **tool, "allowed_hosts": [_DEMO_HOST]}
                   for tool in TOOLS]
        await c.post("/custom-tools/import", json={"tools": payload})
        rows = (await c.get("/custom-tools")).json()
        rows = rows if isinstance(rows, list) else rows.get("tools", [])
        tools = {t["name"]: t["id"] for t in rows if t["name"] in TOOL_NAMES}
        live_tool_ids = set(tools.values())
        print(f"   {len(tools)} of {len(TOOL_NAMES)} tools registered")

        # --- 2. skills ---
        print("\n2. Publishing the skills")
        catalogue = {p["name"]: p for p in (await c.get("/plugins")).json()}
        plugin_ids: dict[str, str] = {}
        # An agent may hold one skill or several. Use case 1 was split into six
        # because the platform's router loads only the skills it selects for a
        # query, so a single skill covering six jobs paid for all six on every
        # run and diluted whichever one mattered.
        for _key, _name, _tier, slugs, _tool_names, _prompt in AGENTS:
          for slug in ([slugs] if isinstance(slugs, str) else slugs):
            path = SKILLS_DIR / f"{slug}.md"
            if not path.exists():
                print(f"   {slug}: {path} not found")
                return
            text = path.read_text()
            prior = catalogue.get(slug)
            version = "1.0.0"
            if prior and prior.get("latest_version"):
                major, minor, _patch = prior["latest_version"].split(".")
                # Bump past every version that already exists, not just past
                # the latest published one. A deprecated version still occupies
                # its number — versions are immutable — so assuming the next
                # minor is free fails as soon as anything has been rolled back.
                taken = {v["version"] for v in
                         (await c.get(f"/plugins/{prior['id']}/detail")).json()
                         .get("versions", [])}
                minor = int(minor)
                while f"{major}.{minor + 1}.0" in taken:
                    minor += 1
                version = f"{major}.{minor + 1}.0"
                detail = await c.get(f"/plugins/{prior['id']}/detail")
                if detail.status_code == 200:
                    latest = next((v for v in detail.json().get("versions", [])
                                   if v["version"] == prior["latest_version"]), None)
                    shipped = {s["name"]: s.get("body")
                               for s in (latest or {}).get("skills", [])}
                    # The manifest is compared as well as the body. Comparing
                    # only the body meant a permission change could never ship:
                    # the tools a skill is allowed to call would be corrected
                    # here and the seed would report "unchanged" and publish
                    # nothing.
                    live_tools = set(
                        ((latest or {}).get("manifest") or {})
                        .get("permissions", {}).get("tools") or [])
                    same_body = (shipped.get(slug) or "").strip() == _body_only(text)
                    if same_body and live_tools == set(_declared_tools(text)):
                        plugin_ids[slug] = prior["id"]
                        print(f"   {slug:<34} unchanged at {prior['latest_version']}")
                        continue
            published = await c.post("/plugins/publish", json={
                "manifest": {"name": slug, "version": version,
                             "description": f"{slug} capability.",
                             "permissions": {"tools": _declared_tools(text)}},
                "skills": {slug: text},
                "changelog": f"{slug} {version}", "draft": False})
            if published.status_code != 201:
                print(f"   publish failed for {slug}:", published.text[:220])
                return
            plugin_ids[slug] = published.json()["plugin_id"]
            print(f"   {slug:<34} published {version}")

        # --- 3. agents ---
        models = (await c.get(f"/workspaces/{workspace}/models")).json()["models"]
        available = [m["id"] for m in models if m["available"]]
        if not available:
            print("\n   No usable model in this workspace. Why, per model:")
            for m in models[:6]:
                print(f"     {m['id']:<28} "
                      f"{m.get('unavailable_reason') or 'unavailable'}")
            print(
                "\n   A model needs BOTH a grant and a provider key, and the key\n"
                "   is per workspace — it is not inherited from another one.\n"
                "   Sign in as the owner, switch to this workspace, then:\n"
                "     Administration -> Anthropic   (paste the key)\n"
                "     Administration -> Models      (grant, if the reason says so)\n"
                "   Then re-run this seed; it reuses everything above."
            )
            return
        fast = "claude-haiku-4-5" if "claude-haiku-4-5" in available else available[0]
        deep = "claude-sonnet-5" if "claude-sonnet-5" in available else available[0]
        print(f"\n3. Building the agents  (fast={fast}  deep={deep})")

        registry = {a["name"]: a["id"] for a in (await c.get("/agents")).json()}
        for _key, name, tier, slugs, tool_names, prompt in AGENTS:
            slug_list = [slugs] if isinstance(slugs, str) else slugs
            config = {
                # `simple` throughout: each of these is one model call with
                # tools against one subject. A plan-and-critique loop tripled
                # the cost on the earlier demos and changed no answer.
                "agent_type": "simple",
                "model": deep if tier == "deep" else fast,
                "system_prompt": prompt,
                "builtin_tools": BUILTIN.get(_key, []),
                "custom_tool_ids": [tools[t] for t in tool_names if t in tools],
                "skills": [
                    {"plugin_id": plugin_ids[sl], "skill_names": [sl]}
                    for sl in slug_list if sl in plugin_ids
                ],
            }
            missing = [t for t in tool_names if t not in tools]
            if missing:
                print(f"   {name}: tools not registered: {', '.join(missing)}")
                continue
            if name in registry:
                # Agent versions are immutable, so there is no PATCH: an edit
                # is a new version plus a deploy. The seed used to call
                # PATCH /agents/{id} and ignore the response — the endpoint
                # does not exist, so every re-run printed "updated" while
                # changing nothing, and the agents kept tool ids that the
                # re-import below had already deleted.
                agent_id = registry[name]
                made = await c.post(f"/agents/{agent_id}/versions", json=config)
                if made.status_code != 201:
                    print(f"   {name} version failed:", made.text[:200])
                    continue
                deployed = await c.post(f"/agents/{agent_id}/deploy", json={})
                if deployed.status_code not in (200, 201):
                    print(f"   {name} deploy failed:", deployed.text[:200])
                    continue
                action = f"updated to v{made.json()['version']}"
            else:
                created = await c.post("/agents", json={
                    "name": name,
                    "description": f"DISCOM operations — {slug_list[0]}.",
                    "config": config})
                if created.status_code not in (200, 201):
                    print(f"   {name} failed:", created.text[:200])
                    continue
                agent_id = created.json()["id"]
                # Creating an agent does not deploy it. Without this a brand
                # new agent sits at deployed_version=None — it exists, it is
                # listed, it has its tools and its skill, and it cannot run.
                # The bug stayed hidden while the ten original agents were
                # only ever *updated*, and surfaced the first time one was
                # added.
                deployed = await c.post(f"/agents/{agent_id}/deploy", json={})
                if deployed.status_code not in (200, 201):
                    print(f"   {name} created but deploy failed:",
                          deployed.text[:200])
                    continue
                action = "created + deployed"

            # Read back rather than trusting what was sent. Everything above
            # can report success and leave an agent pointing at tools that no
            # longer exist, which is exactly what happened.
            check = (await c.get(f"/agents/{agent_id}")).json()
            stored = check.get("config", {}).get("custom_tool_ids", [])
            live = [t for t in stored if t in live_tool_ids]
            flag = "" if len(live) == len(config["custom_tool_ids"]) else "  <-- MISMATCH"
            bound = len(check.get("skill_bindings", []))
            print(f"   {name:<30} {action:<16} {len(live)} tools, "
                  f"{bound} skill{'s' if bound != 1 else ''}{flag}")

        print(f"\nDone. Workspace: {WORKSPACE_NAME}")
        print("\nTry each agent in chat:")
        # Built from AGENTS rather than written out, so a renamed agent cannot
        # leave this list pointing at a name that no longer exists.
        cases = {
            "payment": "'Plan next month's field campaign'  |  DL-4471002",
            "recovery": "CM-8890145   then DL-2245108",
            "theft": "CM-5561093   then IN-7734021",
            "advocate": "CM-5561093   (the Advocate, blind)",
            "advocate-restoration": "a TD- account from listRestorationCases (the Advocate, blind)",
            "advocate-recovery": "a TD- account from listTDRecoveryPriority (the Advocate, blind)",
            "survey": "CM-8890145",
            "restoration": "CM-8890145",
            "complaint": "CMP-33012, CMP-33018, CMP-33021",
            "call": "CALL-77201",
            "asset": "DT-4587      then DT-2210",
            "forecast": "F-07-HDP",
            "copilot": "'TD consumers above 50000 over 180 days'",
        }
        for line in [f"  {name:<30} {cases.get(key, '')}"
                     for key, name, *_ in AGENTS]:
            print(line)
        print("\nEach pair is a case and its counter-case: the second is the one")
        print("a naive model gets wrong.")


if __name__ == "__main__":
    asyncio.run(main())
