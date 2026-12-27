"""Stand-in DISCOM systems: billing, metering, network, complaints, calls.

One service standing in for what would be several systems of record at a real
distribution utility — CRM, billing, MDM, GIS, the complaint system and the
call centre. Every route carries an `operation_id`, so each is both a REST tool
and an MCP tool; see mcp_server.py.

Read-only by design. Every one of these tools feeds a judgement that can end
with someone's supply disconnected or a prosecution, and a demo where an agent
can also *write* to the systems of record is a demo of something nobody should
deploy. The exceptions are deliberate and narrow: queueing an outreach
campaign, recording what a vigilance inspection found (a field report, not an
action against anyone), and applying a signal calibration a named person
approved.
"""

from __future__ import annotations

import discom_data as data
import discom_documents as documents
import discom_portfolio as portfolio
import discom_td as td
import discom_assets as assets
import discom_calls as calls
import discom_forecast as forecasting
import discom_complaints as complaints
import discom_survey as survey
import discom_theft as theft
import discom_dt as dt
import discom_inactive as inactive
import discom_outcomes as outcomes
import discom_referrals as referrals
import discom_master as master
import csv
import os
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse

# Where this deployment is reachable from a browser, so an export link can be
# handed to someone rather than being a path they have to assemble. Caddy routes
# /discom/exports/* to this service; see deploy/caddy/Caddyfile in the platform
# repository.
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "http://localhost:8304").rstrip("/")

app = FastAPI(
    title="DISCOM systems (demo)",
    description=__doc__,
    version="1.0.0",
)


def _consumer(consumer_no: str) -> dict:
    row = data.CONSUMERS.get(consumer_no.upper())
    if row is None:
        raise HTTPException(404, f"No consumer {consumer_no}.")
    return row


# --- consumer and billing --------------------------------------------------

@app.get("/master/consumers", operation_id="listConsumerMaster",
         summary="The consumer master for mapping: number, name, address, pincode, DT, feeder, reader GPS")
def list_consumer_master(division: str | None = None, offset: int = 0, limit: int = 100) -> dict:
    """Consumers as the billing system holds them, a page at a time (at most
    500): the address as the meter reader wrote it, the pincode, the feeder and
    distribution transformer that supply the premises, and the reader's GPS at
    the meter where the handheld recorded one. Odisha divisions: Bhubaneswar,
    Cuttack, Khordha Rural, Berhampur, Ganjam Rural. `planted` marks records
    that are wrong on purpose (wrong_pincode, moved, vague, wrong_dt) so a demo can show
    they were caught."""
    return master.page(division, offset, limit)


@app.get("/master/transformers", operation_id="listTransformers",
         summary="Distribution transformers with their GIS position, feeder and capacity")
def list_transformers(division: str | None = None) -> dict:
    """Every distribution transformer (DT) the consumer master refers to, where
    the GIS has it (lat, lng), the feeder it hangs off and its capacity. Put
    beside the readers' GPS in the consumer master, it shows consumers indexed
    to a DT far from their meter."""
    return master.transformers(division)


@app.get("/consumers/{consumer_no}", operation_id="getConsumer",
         summary="Consumer record: category, load, tariff, location, status")
def get_consumer(consumer_no: str) -> dict:
    """Identity, connected and sanctioned load, category, feeder and DT, supply
    status, and the current outstanding balance."""
    row = dict(_consumer(consumer_no))
    row["arrear_breakdown"] = data.ARREARS.get(row["consumer_no"], [])
    row["load_changes"] = data.LOAD_CHANGES.get(row["consumer_no"], [])
    return row


@app.get("/consumers/{consumer_no}/billing", operation_id="getBillingHistory",
         summary="Billed amounts by period, and whether each was actual or estimated")
def get_billing(consumer_no: str) -> dict:
    """Every billed period with units, basis and amount.

    `basis` matters more than the amount: a run of `estimated` periods followed
    by an `actual` read produces a large catch-up bill that looks to the
    consumer like a fault, and is the most common cause of a "meter running
    fast" complaint.
    """
    row = _consumer(consumer_no)
    bills = data.billing_for(row["consumer_no"])
    estimated = [b for b in bills if b["basis"] == "estimated"]
    return {
        "consumer_no": row["consumer_no"],
        "periods": bills,
        "estimated_period_count": len(estimated),
        "consecutive_estimated_before_last_actual": _run_of_estimates(bills),
        "outstanding": row["outstanding"],
        "arrear_breakdown": data.ARREARS.get(row["consumer_no"], []),
    }


def _run_of_estimates(bills: list[dict]) -> int:
    """How many estimated periods immediately precede the last actual read.

    Stated rather than left to be counted off the list: this single number
    separates a catch-up bill from a metering fault, and an agent that has to
    derive it by eye gets it wrong on a 24-row table.
    """
    run = 0
    for bill in reversed(bills):
        if bill["basis"] == "actual":
            break
    for bill in reversed(bills[:-1] if bills else []):
        if bill["basis"] == "estimated":
            run += 1
        else:
            break
    return run


@app.get("/consumers/{consumer_no}/payments", operation_id="getPaymentHistory",
         summary="Payment record by period, promises to pay, and receipts")
def get_payments(consumer_no: str) -> dict:
    """Per-period payment status, with counts already totalled.

    The counts are the point. Payment *behaviour* decides the recovery action,
    and a consumer who pays late every month is a different case from one who
    has stopped paying, though both show a balance.
    """
    row = _consumer(consumer_no)
    records = data.PAYMENTS.get(row["consumer_no"], [])
    counts = {s: sum(1 for r in records if r["status"] == s)
              for s in ("paid_on_time", "paid_late", "unpaid")}
    trailing = 0
    for rec in reversed(records):
        if rec["status"] == "unpaid":
            trailing += 1
        else:
            break
    return {
        "consumer_no": row["consumer_no"],
        "periods": records,
        "counts": counts,
        "consecutive_unpaid_now": trailing,
        "promises_to_pay": data.PROMISES.get(row["consumer_no"], []),
        "receipts": data.PAYMENT_RECEIPTS.get(row["consumer_no"], []),
    }


@app.get("/consumers/{consumer_no}/consumption", operation_id="getConsumptionHistory",
         summary="Metered consumption by period, actual or estimated")
def get_consumption(consumer_no: str) -> dict:
    """Units by period. Read `basis` before drawing any conclusion from a
    change: estimated periods carry no information about actual usage."""
    row = _consumer(consumer_no)
    series = data.CONSUMPTION[row["consumer_no"]]
    actual = [r["units"] for r in series if r["basis"] == "actual"]
    return {
        "consumer_no": row["consumer_no"],
        "periods": series,
        "mean_actual_units": round(sum(actual) / len(actual), 1) if actual else 0,
        "connected_load_kw": row["connected_load_kw"],
        "sanctioned_load_kw": row["sanctioned_load_kw"],
        "load_changes": data.LOAD_CHANGES.get(row["consumer_no"], []),
    }


@app.get("/consumers/{consumer_no}/notices", operation_id="getNoticeHistory",
         summary="Notices and reminders served, and whether they were delivered")
def get_notices(consumer_no: str) -> dict:
    """What recovery action has already been tried, and what it achieved.

    An undelivered notice is not a served notice, and a recovery step that has
    already failed twice should not be recommended a third time.
    """
    row = _consumer(consumer_no)
    return {"consumer_no": row["consumer_no"],
            "notices": data.NOTICES.get(row["consumer_no"], [])}


# --- disconnection and metering --------------------------------------------

@app.get("/consumers/{consumer_no}/disconnection", operation_id="getDisconnectionRecord",
         summary="Disconnection record: date, method, execution, restorations")
def get_disconnection(consumer_no: str) -> dict:
    """The TD/PD record.

    `executed_on` and `field_acknowledgement` decide whether a disconnection
    actually happened. An order raised and closed in the system with neither is
    not evidence that supply was cut, and every illegal-restoration case rests
    on that distinction.
    """
    row = _consumer(consumer_no)
    rec = data.DISCONNECTIONS.get(row["consumer_no"])
    if rec is None:
        return {"consumer_no": row["consumer_no"], "status": row["supply_status"],
                "disconnection_record": None}
    return rec


@app.get("/meters/{meter_no}", operation_id="getMeterStatus",
         summary="Meter record: type, last read, communication, tamper events")
def get_meter(meter_no: str) -> dict:
    """Meter identity and health, with the tamper log.

    A tamper event with no matching work order is evidence; one with a work
    order is maintenance. The log records both and does not distinguish them
    for you.
    """
    row = data.METERS.get(meter_no.upper())
    if row is None:
        raise HTTPException(404, f"No meter {meter_no}.")
    return row


@app.get("/consumers/{consumer_no}/survey", operation_id="getSiteSurvey",
         summary="Field site survey findings for a premises")
def get_survey(consumer_no: str) -> dict:
    """What a surveyor recorded at the premises. Where a survey and a desk
    inference disagree, the survey is the evidence."""
    row = _consumer(consumer_no)
    survey = data.SURVEYS.get(row["consumer_no"])
    if survey is None:
        return {"consumer_no": row["consumer_no"], "survey": None,
                "note": "No site survey on record for this consumer."}
    return survey


@app.get("/surveys/{consumer_no}/images", operation_id="getSurveyImageAnalysis",
         summary="Image-analysis detections and OCR from survey photographs")
def get_survey_images(consumer_no: str) -> dict:
    """Detections and OCR from the survey photographs.

    These are another system's *claims*, each with a confidence, not
    observations. `not_captured` is as important as the detections: a seal that
    was not photographed is not a missing seal.
    """
    row = _consumer(consumer_no)
    analysis = data.SURVEY_IMAGES.get(row["consumer_no"])
    if analysis is None:
        return {"consumer_no": row["consumer_no"], "analysis": None,
                "note": "No survey imagery analysed for this consumer."}
    return analysis


@app.get("/consumers/{consumer_no}/documents", operation_id="getConsumerDocuments",
         summary="Documents on the consumer's file: receipts, photographs, certificates")
def get_documents(consumer_no: str) -> dict:
    """What has been submitted on this consumer's file, by the consumer or by
    field staff, each with what it is *presented as* and a link to the file.

    Nothing here is verified. A receipt is a claim that a payment was made; a
    photograph is a claim about what was seen and when. The platform's
    `check_document` tool examines a file for signs it was changed after it
    was made; the ledger (getPaymentHistory) says what was actually received.
    """
    row = _consumer(consumer_no)
    return documents.for_consumer(row["consumer_no"])


@app.get("/documents/{name}", include_in_schema=False)
def download_document(name: str) -> FileResponse:
    """Serve a document on file. Not a tool — the link getConsumerDocuments returns."""
    path = documents.path_of(name)
    if path is None:
        raise HTTPException(404, f"No document {name}.")
    return FileResponse(path, media_type=documents.media_type(name), filename=name)


@app.get("/consumers/{consumer_no}/peers", operation_id="getPeerBenchmark",
         summary="Consumption of comparable consumers, as a distribution")
def get_peers(consumer_no: str) -> dict:
    """The subject against its cohort.

    Returned as a distribution rather than a single average on purpose. Peers
    are never exactly comparable, and a benchmark quoted as one number invites
    a weak signal to be treated as a strong one.
    """
    row = _consumer(consumer_no)
    peers = data.PEERS.get(row["consumer_no"])
    if peers is None:
        return {"consumer_no": row["consumer_no"], "benchmark": None,
                "note": "No comparable cohort established for this consumer."}
    return peers


# --- network ---------------------------------------------------------------

@app.get("/assets/{asset_id}", operation_id="getDTHealth",
         summary="Distribution asset condition: loading, thermal, maintenance, failures")
def get_asset(asset_id: str) -> dict:
    """Condition and history for a DT or transformer.

    Trends are returned as series, not as current values, because the rate of
    change is the signal and the level is only context.
    """
    row = data.ASSETS.get(asset_id.upper())
    if row is None:
        raise HTTPException(404, f"No asset {asset_id}.")
    return row


@app.get("/assets/{asset_id}/load", operation_id="getLoadHistory",
         summary="Loading history for an asset or feeder")
def get_load(asset_id: str) -> dict:
    """Monthly peak loading as a percentage of rating."""
    row = data.ASSETS.get(asset_id.upper())
    if row is None:
        raise HTTPException(404, f"No asset {asset_id}.")
    return {"asset_id": row["asset_id"], "rating_kva": row["rating_kva"],
            "load_pct_trend": row["load_pct_trend"],
            "phase_imbalance_pct": row["phase_imbalance_pct"]}


@app.get("/assets/{asset_id}/maintenance", operation_id="getMaintenanceHistory",
         summary="Maintenance, failures and trips for an asset")
def get_maintenance(asset_id: str) -> dict:
    """Maintenance cycle, last attendance, failures and trips.

    A trip recorded as "restored, no fault found" is not a clean record —
    repeats of it are the classic signature of an intermittent developing
    fault, and they are returned here rather than filtered out.
    """
    row = data.ASSETS.get(asset_id.upper())
    if row is None:
        raise HTTPException(404, f"No asset {asset_id}.")
    return {"asset_id": row["asset_id"],
            "last_maintenance": row["last_maintenance"],
            "maintenance_cycle_months": row["maintenance_cycle_months"],
            "installed": row["installed"],
            "failures": row["failures"], "trips": row["trips"],
            "consumers_served": row["consumers_served"],
            "critical_loads": row["critical_loads"],
            "alternative_feed": row["alternative_feed"]}


@app.get("/feeders/{feeder_id}/losses", operation_id="getFeederLosses",
         summary="Energy in against energy billed for a feeder")
def get_feeder_losses(feeder_id: str) -> dict:
    """Feeder-level loss.

    Loss locates an area worth investigating. It is never evidence against any
    particular consumer on the feeder, and must not contribute to an individual
    consumer's anomaly score.
    """
    row = data.FEEDERS.get(feeder_id.upper())
    if row is None:
        raise HTTPException(404, f"No feeder {feeder_id}.")
    return row


@app.get("/feeders/{feeder_id}/outages", operation_id="getOutageHistory",
         summary="Recorded outages on a feeder")
def get_outages(feeder_id: str) -> dict:
    """Outages, with cause where one was recorded."""
    key = feeder_id.upper()
    if key not in data.FEEDERS:
        raise HTTPException(404, f"No feeder {feeder_id}.")
    return {"feeder_id": key, "outages": data.OUTAGES.get(key, [])}


@app.get("/feeders/{feeder_id}/forecast", operation_id="getLoadForecast",
         summary="Demand forecast for a feeder, with assumptions and track record")
def get_forecast(feeder_id: str) -> dict:
    """The forecast, what it assumed, and how recent forecasts performed.

    `recent_accuracy` is returned unaggregated so the *shape* of the error is
    visible. A consistent one-directional miss is a different problem from
    scatter of the same magnitude, and a mean absolute error hides which one
    you have.
    """
    row = data.FORECASTS.get(feeder_id.upper())
    if row is None:
        raise HTTPException(404, f"No forecast for {feeder_id}.")
    return row


@app.get("/weather/{area}", operation_id="getWeatherContext",
         summary="Temperature outlook and calendar events for an area")
def get_weather(area: str) -> dict:
    """Temperature against the normal-year mean, plus festivals and holidays in
    the horizon — the two assumptions most likely to break a demand forecast."""
    row = data.WEATHER.get(area)
    if row is None:
        raise HTTPException(404, f"No weather context for {area}.")
    return row


# --- complaints and calls --------------------------------------------------

@app.get("/complaints/{complaint_id}", operation_id="getComplaint",
         summary="One complaint with its text and channel")
def get_complaint(complaint_id: str) -> dict:
    """The complaint as the consumer wrote it. Read it for danger before
    categorising it: safety wording is often buried inside a billing query."""
    row = data.COMPLAINTS.get(complaint_id.upper())
    if row is None:
        raise HTTPException(404, f"No complaint {complaint_id}.")
    return row


@app.get("/complaints", operation_id="listComplaints",
         summary="Open complaints in the queue")
def list_complaints(status: str | None = None) -> dict:
    """Complaints, optionally filtered by status."""
    rows = [c for c in data.COMPLAINTS.values()
            if status is None or c["status"] == status]
    return {"count": len(rows), "complaints": rows}


@app.get("/consumers/{consumer_no}/complaints", operation_id="getComplaintHistory",
         summary="Prior complaints for a consumer, and how each was closed")
def get_complaint_history(consumer_no: str) -> dict:
    """Prior complaints.

    How a complaint was *closed* matters as much as that it was: repeated
    closures with no site visit recorded are the pattern behind most
    escalations to a regulator.
    """
    row = _consumer(consumer_no)
    prior = data.COMPLAINT_HISTORY.get(row["consumer_no"], [])
    return {"consumer_no": row["consumer_no"], "prior_complaints": prior,
            "count": len(prior)}


@app.get("/calls/{call_id}", operation_id="getCallTranscript",
         summary="Call-centre transcript with speaker attribution and timestamps")
def get_call(call_id: str) -> dict:
    """A transcribed call, turn by turn, with timestamps for citation."""
    row = data.CALLS.get(call_id.upper())
    if row is None:
        raise HTTPException(404, f"No call {call_id}.")
    return row


# --- management ------------------------------------------------------------

@app.get("/td-consumers", operation_id="listTDConsumers",
         summary="Temporarily disconnected consumers, filterable by dues and TD age")
def list_td(min_outstanding: float = 0, min_td_days: int = 0,
            division: str | None = None) -> dict:
    """TD consumers matching the filters.

    `filters_applied` is echoed back deliberately. Boundary choices — whether
    the threshold is inclusive, what the day count runs from — change these
    numbers materially, and a caller who cannot see them cannot check the
    answer.
    """
    rows = []
    for consumer_no, rec in data.DISCONNECTIONS.items():
        consumer = data.CONSUMERS[consumer_no]
        if consumer["outstanding"] < min_outstanding:
            continue
        if rec["td_days"] < min_td_days:
            continue
        if division and consumer["division"] != division:
            continue
        rows.append({"consumer_no": consumer_no, "name": consumer["name"],
                     "division": consumer["division"],
                     "outstanding": consumer["outstanding"],
                     "td_days": rec["td_days"], "td_date": rec["td_date"]})
    rows.sort(key=lambda r: r["outstanding"], reverse=True)
    return {
        "count": len(rows),
        "filters_applied": {
            "min_outstanding": min_outstanding,
            "min_outstanding_boundary": "inclusive (>=)",
            "min_td_days": min_td_days,
            "min_td_days_measured_from": "date of disconnection",
            "division": division or "all",
        },
        "consumers": rows,
    }


@app.get("/divisions/{division}", operation_id="getDivisionSummary",
         summary="Division rollup: consumers, TD, conversions, collection, losses")
def get_division(division: str) -> dict:
    """Division-level figures.

    `period_note` carries the things that make a month-on-month comparison
    invalid — a provisional partial month, a boundary revision. Read it before
    comparing anything, because those explain more apparent movements than any
    change in performance.
    """
    row = data.DIVISIONS.get(division)
    if row is None:
        raise HTTPException(
            404, f"No division {division}. Known: {', '.join(data.DIVISIONS)}.")
    return row


@app.get("/divisions", operation_id="listDivisions",
         summary="All divisions with their headline figures")
def list_divisions() -> dict:
    """Every division. Denominators are included so a ranking cannot be built
    on rates alone."""
    return {"count": len(data.DIVISIONS),
            "divisions": list(data.DIVISIONS.values())}


# --- the collection portfolio ----------------------------------------------
# Use case 1 is a book-level problem: score everyone, segment, size a campaign,
# forecast the month. These tools do the scoring and the arithmetic; what they
# deliberately do not do is choose. Which segments to work, on what channel, at
# what capacity, and what to leave alone is the judgement, and it is the
# agent's.

@app.get("/portfolio", operation_id="getCollectionPortfolio",
         summary="The whole outstanding book: totals and behavioural segments, scored")
def get_portfolio() -> dict:
    """Every outstanding consumer, segmented, with expected recovery per segment.

    `expected_recovery` is outstanding x payment probability. Ranking on it
    rather than on the balance is the entire point: the segment holding the
    most money is not the segment that yields the most, and a campaign built on
    the balance column works the accounts least likely to pay.
    """
    totals = portfolio.SEGMENT_TOTALS
    accounts = sum(v["accounts"] for v in totals.values())
    segments = []
    for name, meta in portfolio.SEGMENTS.items():
        v = totals.get(name)
        if not v or not v["accounts"]:
            continue
        segments.append({
            "segment": name, "label": meta["label"],
            "definition": meta["definition"],
            "accounts": v["accounts"],
            "outstanding": round(v["outstanding"], 2),
            "expected_recovery": round(v["expected"], 2),
            "mean_payment_probability": round(v["p_sum"] / v["accounts"], 3),
            "mean_outstanding": round(v["outstanding"] / v["accounts"], 2),
            "historical_response_by_channel": meta["response"],
            "note": meta["note"],
        })
    segments.sort(key=lambda x: x["expected_recovery"], reverse=True)
    return {
        "population": accounts,
        "total_outstanding": round(sum(v["outstanding"] for v in totals.values()), 2),
        "total_expected_recovery": round(sum(v["expected"] for v in totals.values()), 2),
        "segments": segments,
        "by_division": {
            d: {"accounts": v["accounts"],
                "outstanding": round(v["outstanding"], 2),
                "expected_recovery": round(v["expected"], 2)}
            for d, v in portfolio.DIVISION_TOTALS.items()
        },
        "scoring_note": (
            "Payment probability comes from a scoring model run over the whole "
            "book. It is not produced by the agent. getConsumerScore returns "
            "the features behind any individual score."
        ),
    }


@app.get("/portfolio/campaign", operation_id="buildCampaignList",
         summary="Select the top N accounts for a channel, and size the campaign")
def build_campaign(channel: str = "field_visit", capacity: int = 0,
                   exclude_disputed: bool = True,
                   exclude_vacated: bool = True,
                   min_outstanding: float = 0,
                   min_chronic_risk: float = 0,
                   division: str | None = None) -> dict:
    """The working list: the highest expected-recovery accounts a channel can
    reach, with what the selection is worth.

    This is the deliverable — from the whole book, the N accounts a field team
    should actually visit. The selection is done here rather than by the agent
    because it is a ranking over a million rows; what the agent decides is the
    channel, the capacity, and what to exclude, which is where the judgement
    is.

    Excluded groups are counted rather than silently dropped. A campaign that
    does not say what it left out cannot be reviewed.
    """
    spec = portfolio.CHANNELS.get(channel)
    if spec is None:
        raise HTTPException(
            404, f"Unknown channel {channel}. "
                 f"Known: {', '.join(portfolio.CHANNELS)}.")
    cap = capacity if capacity > 0 else spec["capacity_per_month"]
    if cap > spec["capacity_per_month"]:
        raise HTTPException(
            400,
            f"{channel} capacity is {spec['capacity_per_month']:,} per month; "
            f"{cap:,} was requested. A campaign that exceeds the capacity is "
            f"not executable.")

    excluded = {}
    if exclude_disputed:
        excluded["disputed"] = portfolio.SEGMENT_TOTALS["disputed"]["accounts"]
    if exclude_vacated:
        excluded["gone_away"] = portfolio.SEGMENT_TOTALS["gone_away"]["accounts"]

    source = portfolio.AT_RISK if min_chronic_risk > 0 else portfolio.TOP
    pool = [
        a for a in source
        if a.outstanding >= min_outstanding
        # Disconnection is the one channel with a legal precondition. A
        # high-value account with no served notice is not a target, however far
        # up the ranking it sits.
        and (channel != "disconnection" or a.dc_eligible)
        # So an early-warning population can be turned straight into a
        # campaign. Identifying who is about to become chronic is only worth
        # anything if it produces a list somebody works.
        and a.chronic_risk >= min_chronic_risk
        and (division is None or a.division == division)
        and not (exclude_disputed and a.segment == "disputed")
        and not (exclude_vacated and a.segment == "gone_away")
    ]
    selected = pool[:cap]
    exp = sum(a.expected_recovery for a in selected)
    due = sum(a.outstanding for a in selected)
    cost = len(selected) * spec["cost_per_account"]

    from collections import Counter
    mix = Counter(a.segment for a in selected)
    blocked = Counter(
        a.dc_blocked_by for a in source
        if channel == "disconnection" and not a.dc_eligible)

    return {
        "population": sum(v["accounts"] for v in portfolio.SEGMENT_TOTALS.values()),
        "selected": len(selected),
        "channel": channel,
        "capacity_used": f"{len(selected):,} of {spec['capacity_per_month']:,}",
        "selection_criteria": {
            "ranked_by": "expected_recovery = outstanding x payment_probability",
            "min_outstanding": min_outstanding,
            "min_chronic_risk": min_chronic_risk,
            "division": division or "all",
            "excluded_segments": excluded or "none",
        },
        "outstanding_selected": round(due, 2),
        "expected_recovery": round(exp, 2),
        "campaign_cost": round(cost, 2),
        "return_per_rupee_cost": round(exp / cost, 1) if cost else None,
        "segment_mix": dict(mix.most_common()),
        "disconnection_ineligible": dict(blocked.most_common()) or None,
        "sample": [
            {"consumer_no": a.consumer_no, "division": a.division,
             "segment": a.segment, "outstanding": a.outstanding,
             "payment_probability": a.payment_probability,
             "expected_recovery": a.expected_recovery}
            for a in selected[:10]
        ],
        "note": (
            f"Ranked list of {len(selected):,} accounts. The full list is "
            f"exported to the field system; the sample above is the top ten."
        ),
    }


@app.get("/portfolio/accounts", operation_id="listCollectionTargets",
         summary="Accounts ranked by expected recovery, filterable for a campaign")
def list_targets(segment: str | None = None, division: str | None = None,
                 min_outstanding: float = 0, min_probability: float = 0,
                 limit: int = 20) -> dict:
    """The ranked working list for a campaign, highest expected recovery first.

    `limit` caps what is returned, not what was matched: `matched` is the size
    of the real target list and is the number a campaign is sized against.
    Returning the whole book to a language model would be both useless and
    expensive.
    """
    rows = [
        a for a in portfolio.TOP
        if (segment is None or a.segment == segment)
        and (division is None or a.division == division)
        and a.outstanding >= min_outstanding
        and a.payment_probability >= min_probability
    ]
    rows.sort(key=lambda a: a.expected_recovery, reverse=True)
    shown = rows[: max(1, min(limit, 100))]
    return {
        "matched": len(rows),
        "returned": len(shown),
        "matched_outstanding": round(sum(a.outstanding for a in rows), 2),
        "matched_expected_recovery": round(sum(a.expected_recovery for a in rows), 2),
        "filters_applied": {
            "segment": segment or "all", "division": division or "all",
            "min_outstanding": min_outstanding,
            "min_probability": min_probability,
            "boundaries": "both minimums are inclusive (>=)",
            "ranked_by": "expected_recovery = outstanding x payment_probability",
        },
        "accounts": [
            {"consumer_no": a.consumer_no, "division": a.division,
             "category": a.category, "segment": a.segment,
             "outstanding": a.outstanding,
             "payment_probability": a.payment_probability,
             "expected_recovery": a.expected_recovery,
             "unpaid_cycles": a.unpaid_cycles,
             "notices_ignored": a.notices_ignored}
            for a in shown
        ],
    }


@app.get("/portfolio/consumers/{consumer_no}/score", operation_id="getConsumerScore",
         summary="One account's payment probability and the features behind it")
def get_score(consumer_no: str) -> dict:
    """The score with its inputs.

    Returned with the contribution of each feature so a score can be explained
    to the person acting on it. A collection review's first question is always
    why this account and not that one, and a probability with no derivation
    cannot answer it.
    """
    acc = portfolio.BY_NO.get(consumer_no.upper())
    if acc is None:
        raise HTTPException(
            404, f"No account {consumer_no} in the collection book.")
    return {
        "consumer_no": acc.consumer_no, "division": acc.division,
        "category": acc.category, "segment": acc.segment,
        "segment_label": portfolio.SEGMENTS[acc.segment]["label"],
        "outstanding": acc.outstanding,
        "payment_probability": acc.payment_probability,
        "expected_recovery": acc.expected_recovery,
        "feature_contributions": acc.features,
        "inputs": {
            "unpaid_cycles": acc.unpaid_cycles,
            "days_since_last_payment": acc.days_since_last_payment,
            "on_time_ratio": acc.on_time_ratio,
            "notices_ignored": acc.notices_ignored,
            "broken_promises": acc.broken_promises,
            "connection_age_months": acc.connection_age_months,
            "has_open_dispute": acc.has_open_dispute,
            "consumption_last_period": acc.consumption_last_period,
        },
    }


@app.get("/portfolio/early-warning", operation_id="listEarlyWarning",
         summary="Accounts most likely to become chronic defaulters, ranked")
def list_early_warning(limit: int = 20, min_risk: float = 0.5,
                       division: str | None = None) -> dict:
    """Accounts heading for chronic default, before they get there.

    Ranked on chronic risk, not on payment probability — they answer different
    questions. Payment probability is about collecting this month; chronic risk
    is about whether this account is still collectable next year. An account
    can be low risk and unlikely to pay now, or high risk and paying today.

    Accounts already chronic score zero. The point is who can still be caught.
    """
    rows = [
        a for a in portfolio.AT_RISK
        if a.chronic_risk >= min_risk
        and (division is None or a.division == division)
    ]
    rows.sort(key=lambda a: a.chronic_risk, reverse=True)
    totals = portfolio.SEGMENT_TOTALS
    return {
        "population_at_risk": sum(v["at_risk"] for v in totals.values()),
        "population_at_risk_outstanding": round(
            sum(v["at_risk_outstanding"] for v in totals.values()), 2),
        "at_risk_threshold": portfolio.AT_RISK_THRESHOLD,
        "matched_in_working_list": len(rows),
        "note": ("population_at_risk counts the whole book above the threshold. "
                 "The rows below are the highest-risk accounts from the "
                 "materialised working list, ranked. Raise `limit` for a longer "
                 "list, or call buildCampaignList with min_chronic_risk to size "
                 "an intervention against this population and get the full "
                 "selection with its cost and expected recovery."),
        "accounts": [
            {"consumer_no": a.consumer_no, "division": a.division,
             "segment": a.segment, "outstanding": a.outstanding,
             "chronic_risk": a.chronic_risk,
             "payment_probability": a.payment_probability,
             "unpaid_cycles": a.unpaid_cycles,
             "notices_ignored": a.notices_ignored,
             "broken_promises": a.broken_promises}
            for a in rows[: max(1, min(limit, 100))]
        ],
    }


@app.get("/portfolio/export", operation_id="exportDefaulterList",
         summary="Write the matching accounts to a CSV file and return its link")
def export_list(segment: str | None = None, min_chronic_risk: float = 0,
                min_outstanding: float = 0, min_probability: float = 0,
                division: str | None = None,
                dc_eligible_only: bool = False,
                call_campaign: bool = False,
                test_phones: str | None = None,
                category: str | None = None) -> dict:
    """Export the full matching list to CSV, and return where it is.

    **call_campaign=true** writes a file the platform's Call Dashboard takes as
    it is, for a press-a-key reminder that says each customer's own name,
    amount and due date: columns Phone, Name, Consumer No, Amount, Due Date,
    Language. Its accounts are households (LT-1 Domestic) unless `category`
    names another, or `any`: the call speaks a person's name and a bill a
    household would recognise, and ranked on expected recovery alone the top
    of the book is industrial arrears of several lakh.
    This is demo data, so it is never given customers' numbers:
    `test_phones` (required, comma-separated, at most 10) are the numbers that
    will ring, one row each, on the top matching accounts by expected
    recovery. Ask the person for their test numbers if they have not given them.

    **The rows do not come back through this call.** A list of fifty thousand
    accounts costs nothing to write to a file and a great deal to pass through
    a language model — tens of lakhs of tokens, most of a context window, and a
    reply nobody can read. The file is written by this service; what comes back
    is the row count, the columns, the link, and five rows so the caller can
    see the shape.

    Scans the whole book rather than the materialised pools, so an export is
    complete rather than the top slice of a ranking.
    """
    if category and category != "any" and category not in portfolio.CATEGORIES:
        raise HTTPException(400, f"Unknown category {category}; one of {', '.join(portfolio.CATEGORIES)}, or any.")
    if call_campaign:
        return _call_campaign_file(segment, min_chronic_risk, min_outstanding, min_probability,
                                   division, dc_eligible_only, test_phones,
                                   category or "LT-1 Domestic")
    category = None if category == "any" else category
    exports = Path(__file__).resolve().parent / "_exports"
    exports.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    name = f"defaulters-{stamp}.csv"
    path = exports / name

    # Ten columns for someone working the book. The behavioural inputs —
    # on_time_ratio, days_since_last_payment, broken_promises — explain the
    # score rather than direct the action, and getConsumerScore returns all of
    # them for any single account. has_open_dispute and dc_blocked_by stay:
    # one says do not pursue this at all, the other says disconnection is not
    # lawfully available yet.
    # unpaid_cycles and notices_ignored stay. They are what decides the rung
    # of the ladder: three missed cycles after a clean record is a different
    # case from twelve, and an account that has ignored four notices will not
    # be moved by a fifth.
    columns = [
        "consumer_no", "division", "category", "segment", "outstanding",
        "payment_probability", "expected_recovery", "chronic_risk",
        "unpaid_cycles", "notices_ignored", "has_open_dispute", "dc_blocked_by",
    ]

    rows = 0
    total_due = 0.0
    total_expected = 0.0
    preview: list[dict] = []
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        for a in portfolio.stream_book():
            if segment and a.segment != segment:
                continue
            if a.chronic_risk < min_chronic_risk:
                continue
            if a.outstanding < min_outstanding:
                continue
            if a.payment_probability < min_probability:
                continue
            if division and a.division != division:
                continue
            if dc_eligible_only and not a.dc_eligible:
                continue
            if category and a.category != category:
                continue
            record = {c: getattr(a, c) for c in columns}
            writer.writerow(record)
            rows += 1
            total_due += a.outstanding
            total_expected += a.expected_recovery
            if len(preview) < 5:
                preview.append(record)

    return {
        "rows": rows,
        "file": name,
        "download_url": f"{PUBLIC_BASE_URL}/discom/exports/{name}",
        "size_kb": round(path.stat().st_size / 1024, 1),
        "columns": columns,
        "filters_applied": {
            "segment": segment or "all",
            "min_chronic_risk": min_chronic_risk,
            "min_outstanding": min_outstanding,
            "min_probability": min_probability,
            "division": division or "all",
            "dc_eligible_only": dc_eligible_only,
            "category": category or "all",
        },
        "total_outstanding": round(total_due, 2),
        "total_expected_recovery": round(total_expected, 2),
        "preview": preview,
        "note": ("Full list written to the file. Open it in Excel or import it "
                 "to the field system; do not ask for the rows in chat."),
    }


def _phones(raw: str | None) -> list[str]:
    """Test numbers as +91XXXXXXXXXX; refuses anything that is not a 10-digit Indian mobile."""
    out: list[str] = []
    for part in (raw or "").replace(";", ",").split(","):
        digits = "".join(ch for ch in part if ch.isdigit())
        if not digits:
            continue
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if len(digits) != 10 or digits[0] not in "6789":
            raise HTTPException(400, f"Not a 10-digit Indian mobile number: {part.strip()!r}.")
        out.append("+91" + digits)
    if not out:
        raise HTTPException(400, "A call file needs test_phones: the numbers that will ring (this is demo data).")
    if len(out) > 10:
        raise HTTPException(400, "At most 10 test numbers.")
    return out


def _person(consumer_no: str) -> tuple[str, str]:
    """A made-up name and a bill due date for a demo account, the same every time."""
    import hashlib
    from datetime import date, timedelta

    import discom_master as master

    h = int(hashlib.sha256(consumer_no.encode()).hexdigest(), 16)
    name = f"{master.FIRST[h % len(master.FIRST)]} {master.LAST[(h // 97) % len(master.LAST)]}"
    # Always ahead of today: a reminder for a date already gone sounds wrong.
    due = date.today() + timedelta(days=3 + h % 14)
    return name, f"{due.day} {due.strftime('%B %Y')}"


def _rupees(amount: float) -> str:
    """Indian grouping, as a person reads it: 7,56,313 (not 756,313)."""
    digits = str(int(round(amount)))
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join([*groups, tail]) if groups else tail


def _call_campaign_file(segment, min_chronic_risk, min_outstanding, min_probability,
                        division, dc_eligible_only, test_phones, category) -> dict:
    import heapq

    phones = _phones(test_phones)
    top: list[tuple[float, str, object]] = []
    matched = 0
    for a in portfolio.stream_book():
        if segment and a.segment != segment:
            continue
        if a.chronic_risk < min_chronic_risk or a.outstanding < min_outstanding:
            continue
        if a.payment_probability < min_probability:
            continue
        if division and a.division != division:
            continue
        if dc_eligible_only and not a.dc_eligible:
            continue
        if category != "any" and a.category != category:
            continue
        matched += 1
        item = (a.expected_recovery, a.consumer_no, a)
        if len(top) < len(phones):
            heapq.heappush(top, item)
        elif item > top[0]:
            heapq.heapreplace(top, item)
    chosen = [a for _, _, a in sorted(top, reverse=True)]
    exports = Path(__file__).resolve().parent / "_exports"
    exports.mkdir(exist_ok=True)
    name = f"call-campaign-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.csv"
    columns = ["Phone", "Name", "Consumer No", "Amount", "Due Date", "Language"]
    rows = []
    for phone, a in zip(phones, chosen):
        person, due = _person(a.consumer_no)
        rows.append({"Phone": phone, "Name": person, "Consumer No": a.consumer_no,
                     "Amount": _rupees(a.outstanding), "Due Date": due, "Language": "Odia"})
    with (exports / name).open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    # The sample billing system (Kalinga Power) learns these accounts too, so
    # an agent calling about one of them finds it there and can record a
    # promise or a complaint against it.
    try:
        import sample_kalinga_api

        sample_kalinga_api.adopt([
            {"consumer_no": a.consumer_no, "name": r["Name"], "mobile": r["Phone"], "amount": a.outstanding,
             "due_date": datetime.strptime(r["Due Date"], "%d %B %Y").replace(tzinfo=UTC).date().isoformat(),
             "division": a.division, "category": a.category, "language": "or-IN"}
            for r, a in zip(rows, chosen)
        ])
    except Exception:  # the file is the deliverable; this is a convenience
        import logging

        logging.getLogger(__name__).warning("call file: accounts not adopted into the sample billing system", exc_info=True)
    return {
        "rows": len(rows),
        "matched_accounts": matched,
        "file": name,
        "download_url": f"{PUBLIC_BASE_URL}/discom/exports/{name}",
        "columns": columns,
        "preview": rows,
        "how_to_use": ("Upload this file on the Call Dashboard with a press-a-key message that speaks "
                       "{Name}, {Amount} and {Due Date} (1 = wants to pay, 2 = has a question; both become leads). "
                       "Each row rings one of the test numbers given, never a real customer."),
    }


@app.get("/exports/{name}", include_in_schema=False)
def download_export(name: str) -> FileResponse:
    """Serve a written export. Not a tool — a browser link."""
    # Name comes from a URL, so it is not trusted to be a bare filename.
    if "/" in name or "\\" in name or name.startswith("."):
        raise HTTPException(400, "Bad export name.")
    path = Path(__file__).resolve().parent / "_exports" / name
    if not path.is_file():
        raise HTTPException(404, f"No export {name}.")
    return FileResponse(path, media_type="text/csv", filename=name)


@app.get("/portfolio/channels", operation_id="getRecoveryChannels",
         summary="Cost and monthly capacity of each recovery channel")
def get_channels() -> dict:
    """What each channel costs per account and how many it can do in a month.

    Field capacity is the binding constraint in every collection programme.
    It is what turns targeting into an optimisation rather than a ranking:
    6,000 visits against 24,000 outstanding accounts means choosing.
    """
    return {
        "channels": [{"channel": k, **v} for k, v in portfolio.CHANNELS.items()],
        "note": ("Capacities are per month for the whole book. A campaign that "
                 "exceeds one is not a plan."),
    }


@app.get("/portfolio/campaigns", operation_id="getCampaignHistory",
         summary="Past collection campaigns: channel, segment, cost and recovery")
def get_campaigns() -> dict:
    """What has already been tried and what it returned.

    Included because the most common collection mistake is repeating a campaign
    that did not work, and the record of it is usually in a spreadsheet nobody
    consults before the next one is planned.
    """
    return {"campaigns": portfolio.CAMPAIGNS}


@app.get("/portfolio/forecast", operation_id="getCollectionForecast",
         summary="Expected collection for the coming month, with track record")
def get_collection_forecast(division: str | None = None) -> dict:
    """Expected collection, and how the last six forecasts performed.

    The track record is returned unaggregated so the shape of the error shows.
    A forecast that is consistently over is a different problem from one that
    scatters, and only the first means the target being set is unreachable.
    """
    totals = portfolio.DIVISION_TOTALS
    if division:
        if division not in totals:
            raise HTTPException(
                404, f"No division {division}. Known: {', '.join(totals)}.")
        baseline = totals[division]["expected"]
        count = totals[division]["accounts"]
    else:
        baseline = sum(v["expected"] for v in totals.values())
        count = sum(v["accounts"] for v in totals.values())
    return {
        "division": division or "all",
        "method": ("Sum of per-account expected recovery, adjusted for the "
                   "share historically collected within the month rather than "
                   "eventually."),
        "accounts": count,
        "gross_expected_recovery": round(baseline, 2),
        "within_month_share": 0.58,
        "forecast_collection_next_month": round(baseline * 0.58, 2),
        "recent_accuracy": portfolio.FORECAST_HISTORY,
        "caveat": ("Excludes any campaign not yet run. A forecast is what the "
                   "book yields at current effort, not a target."),
    }


# --- TD recovery portfolio -------------------------------------------------
# Use case 2. The per-consumer tools above answer "is this account worth
# working"; these answer "which two and a half thousand of forty thousand does
# the field team see this month", which is the question the client asked.

@app.get("/td/portfolio", operation_id="getTDPortfolio",
         summary="The TD book: recoverable amount, expected recovery, priority bands")
def td_portfolio() -> dict:
    """Every temporarily disconnected account, scored for recovery priority.

    `recoverable` is deliberately not the ledger balance. Statute-barred
    arrears under §56(2), disputed sums and post-demolition periods come off
    first — a programme ranked on the ledger figure chases money the DISCOM
    cannot collect and, in the barred case, is not entitled to.
    """
    t = td.TOTALS
    return {
        "accounts": t["accounts"],
        "ledger_outstanding": round(t["outstanding"], 2),
        "recoverable_amount": round(t["recoverable"], 2),
        "not_recoverable": round(t["outstanding"] - t["recoverable"], 2),
        "expected_recovery": round(t["expected"], 2),
        "priority_bands": t["by_band"],
        "band_meaning": {
            "85-100": "large recoverable amount, occupier present, supply live or restored",
            "60-84": "recoverable, occupier likely present, needs a visit to confirm",
            "35-59": "either the amount or the probability is weak, not both",
            "15-34": "small amount, or the occupier has probably gone",
            "0-14": "nothing meaningfully recoverable",
        },
        "restoration_suspected": t["restoration_suspected"],
        "never_surveyed": t["never_surveyed"],
        "pd_conversion_candidates": t["pd_recommended"],
        "by_division": {
            d: {"accounts": v["accounts"],
                "recoverable": round(v["recoverable"], 2),
                "expected_recovery": round(v["expected"], 2)}
            for d, v in t["by_division"].items()
        },
        "field_capacity_per_month": td.FIELD_CAPACITY_PER_MONTH,
        "scoring_note": (
            "Recovery priority is a percentile of the book on recoverable "
            "amount x recovery probability. 95 means work this before 95% of "
            "the book. It is produced by a scoring model, not by the agent."
        ),
    }


@app.get("/td/accounts", operation_id="listTDRecoveryPriority",
         summary="TD accounts ranked by recovery priority")
def td_ranked(min_priority: int = 0, division: str | None = None,
              restoration_only: bool = False, surveyed_only: bool = False,
              limit: int = 20) -> dict:
    """The ranked working list, highest recovery priority first."""
    rows = [
        a for a in td.RANKED
        if a.recovery_priority >= min_priority
        and (division is None or a.division == division)
        and (not restoration_only or a.restoration_suspected)
        and (not surveyed_only or a.survey_finding != "not_surveyed")
    ]
    shown = rows[: max(1, min(limit, 100))]
    return {
        "matched": len(rows),
        "matched_recoverable": round(sum(a.recoverable_amount for a in rows), 2),
        "matched_expected": round(
            sum(a.recoverable_amount * a.recovery_probability for a in rows), 2),
        "filters_applied": {
            "min_priority": min_priority, "division": division or "all",
            "restoration_only": restoration_only,
            "surveyed_only": surveyed_only,
            "ranked_by": "recovery_priority = percentile(recoverable x probability)",
        },
        "accounts": [
            {"consumer_no": a.consumer_no, "division": a.division,
             "subdivision": a.subdivision, "category": a.category,
             "outstanding": a.outstanding,
             "recoverable_amount": a.recoverable_amount,
             "td_days": a.td_days,
             "restoration_suspected": a.restoration_suspected,
             "survey_finding": a.survey_finding,
             "meter_status": a.meter_status,
             "recovery_probability": a.recovery_probability,
             "recovery_priority": a.recovery_priority,
             "pd_recommended": a.pd_recommended}
            for a in shown
        ],
    }


@app.get("/td/accounts/{consumer_no}", operation_id="getTDRecoveryScore",
         summary="One TD account's recovery priority and the factors behind it")
def td_score(consumer_no: str) -> dict:
    """The score with its inputs, so a ranking can be argued with.

    `factors` are additive contributions to the recovery probability. The
    deductions that produced the recoverable amount are listed separately,
    because those are legal and factual rather than probabilistic — an amount
    barred under §56(2) is not unlikely to be recovered, it is not recoverable.
    """
    a = td.BY_NO.get(consumer_no.upper())
    if a is None:
        raise HTTPException(
            404, f"No TD account {consumer_no} in the ranked working list.")
    return {
        "consumer_no": a.consumer_no, "division": a.division,
        "subdivision": a.subdivision, "category": a.category,
        "recovery_priority": a.recovery_priority,
        "recovery_probability": a.recovery_probability,
        "ledger_outstanding": a.outstanding,
        "recoverable_amount": a.recoverable_amount,
        "deductions": {
            "statute_barred_56_2": a.statute_barred_amount,
            "disputed": a.disputed_amount,
        },
        "probability_factors": a.factors,
        "inputs": {
            "td_days": a.td_days,
            "executed_and_acknowledged": a.executed_and_acknowledged,
            "pre_td_on_time_ratio": a.pre_td_on_time_ratio,
            "meter_status": a.meter_status,
            "survey_finding": a.survey_finding,
            "consumption_after_td_kwh": a.consumption_after_td_kwh,
            "restoration_suspected": a.restoration_suspected,
            "notices_served": a.notices_served,
            "notices_responded": a.notices_responded,
        },
        "pd_recommended": a.pd_recommended,
    }


@app.get("/td/field-plan", operation_id="buildTDFieldPlan",
         summary="Select the TD accounts a field team should visit this month")
def td_field_plan(capacity: int = 0, division: str | None = None,
                  min_priority: int = 0) -> dict:
    """The month's field list, sized to the recovery team's real capacity.

    This is the deliverable: from the whole TD book, the accounts worth a
    visit. Excludes PD-conversion candidates — an account with nothing
    recoverable and nobody at the premises does not need a visit, it needs a
    decision.
    """
    cap = capacity if capacity > 0 else td.FIELD_CAPACITY_PER_MONTH
    if cap > td.FIELD_CAPACITY_PER_MONTH:
        raise HTTPException(
            400,
            f"TD field capacity is {td.FIELD_CAPACITY_PER_MONTH:,} visits per "
            f"month; {cap:,} was requested.")
    pool = [
        a for a in td.RANKED
        if not a.pd_recommended
        and a.recovery_priority >= min_priority
        and (division is None or a.division == division)
    ]
    # Break ties on the money. Priority is a percentile, so 200 accounts sit at
    # 100 spanning a fourfold range of expected recovery — without this the
    # order inside a band is whatever the heap produced, and a nine-lakh case
    # can miss a 2,500-visit plan while a two-lakh one makes it.
    pool.sort(key=lambda a: (-a.recovery_priority,
                             -a.recoverable_amount * a.recovery_probability))
    selected = pool[:cap]
    expected = sum(a.recoverable_amount * a.recovery_probability for a in selected)
    cost = len(selected) * td.FIELD_COST_PER_VISIT
    from collections import Counter
    return {
        "population": td.TOTALS["accounts"],
        "selected": len(selected),
        "capacity_used": f"{len(selected):,} of {td.FIELD_CAPACITY_PER_MONTH:,}",
        "recoverable_selected": round(
            sum(a.recoverable_amount for a in selected), 2),
        "expected_recovery": round(expected, 2),
        "cost": round(cost, 2),
        "return_per_rupee_cost": round(expected / cost, 1) if cost else None,
        "priority_range": (
            f"{selected[-1].recovery_priority}-{selected[0].recovery_priority}"
            if selected else "none"),
        "survey_mix": dict(Counter(a.survey_finding for a in selected).most_common()),
        "restoration_suspected": sum(1 for a in selected if a.restoration_suspected),
        "excluded_pd_candidates": td.TOTALS["pd_recommended"],
        "sample": [
            {"consumer_no": a.consumer_no, "recovery_priority": a.recovery_priority,
             "recoverable_amount": a.recoverable_amount, "td_days": a.td_days,
             "survey_finding": a.survey_finding,
             "restoration_suspected": a.restoration_suspected}
            for a in selected[:10]
        ],
    }


@app.get("/td/export", operation_id="exportTDRecoveryList",
         summary="Write the ranked TD list to CSV and return its link")
def td_export(min_priority: int = 0, division: str | None = None,
              pd_candidates_only: bool = False) -> dict:
    """Export the full ranked TD list. The rows do not come back through here."""
    exports = Path(__file__).resolve().parent / "_exports"
    exports.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    name = f"td-recovery-{stamp}.csv"
    path = exports / name
    # recovery_probability is not derivable in any useful sense and must stay.
    # It was removed once on the reasoning that expected_recovery encodes it —
    # true only if you divide two columns in a spreadsheet, and useless at the
    # moment it matters. A ₹9 lakh case at 0.2 and a ₹3 lakh case at 0.9 carry
    # similar expected recovery and are completely different visits: one is a
    # long shot worth attempting for the size of it, the other is money that
    # will almost certainly come in. An officer deciding how to spend an hour
    # needs both factors on the line, which is what "recovery probability ×
    # recoverable amount" means.
    columns = [
        "consumer_no", "division", "subdivision", "category",
        "recovery_priority", "recovery_probability", "recoverable_amount",
        "expected_recovery",
        "td_days", "survey_finding", "notices_served", "pd_recommended",
    ]
    rows = 0
    recoverable = 0.0
    preview: list[dict] = []
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        for a in td.stream_book():
            if a.recovery_priority < min_priority:
                continue
            if division and a.division != division:
                continue
            if pd_candidates_only and not a.pd_recommended:
                continue
            # The product the use case is framed on: "focus where recovery
            # probability x recoverable amount is highest". Both factors and
            # the percentile were exported and this was not, so the first
            # question anyone asks of the list — what is it worth — needed a
            # spreadsheet formula. The percentile also cannot answer it: 200
            # accounts tie at 100 and span a fourfold range of value.
            record = {c: getattr(a, c, None) for c in columns}
            record["expected_recovery"] = round(
                a.recoverable_amount * a.recovery_probability, 2)
            writer.writerow(record)
            rows += 1
            recoverable += a.recoverable_amount
            if len(preview) < 5:
                preview.append(record)
    return {
        "rows": rows, "file": name,
        "download_url": f"{PUBLIC_BASE_URL}/discom/exports/{name}",
        "size_kb": round(path.stat().st_size / 1024, 1),
        "columns": columns,
        "total_recoverable": round(recoverable, 2),
        "filters_applied": {"min_priority": min_priority,
                            "division": division or "all",
                            "pd_candidates_only": pd_candidates_only},
        "preview": preview,
        "note": "Full list in the file. Do not ask for the rows in chat.",
    }


# --- anomaly screening -----------------------------------------------------
# Use case 3. The per-consumer theft tools above build a case against one
# consumer; these decide which 1,800 of 250,000 an enforcement wing looks at.

@app.get("/screening/portfolio", operation_id="getAnomalyScreening",
         summary="Anomaly screening across the metered base, with inspection bands")
def screening() -> dict:
    """The screening run: how many consumers each recommendation band holds.

    `suppressed_by_documentation` is the number worth reading twice. Those are
    consumers whose anomalous profile has a recorded cause — a sanctioned load
    surrender, an approved shutdown, a meter changed on a work order — and
    `would_have_been_flagged` is how many of them an undocumented screening run
    would have sent enforcement teams to. They filed the right paperwork.
    """
    t = theft.TOTALS
    inspect = t["by_action"]["INSPECT_URGENT"] + t["by_action"]["INSPECT_ROUTINE"]
    return {
        "screened": t["screened"],
        "recommendation_bands": t["by_action"],
        "band_meaning": {
            "INSPECT_URGENT": "91-100: physical evidence plus corroborating signals",
            "INSPECT_ROUTINE": "70-90: worth a visit, evidence not yet conclusive",
            "METER_TEST": "45-69: consistent with a defective meter; test before accusing",
            "MONITOR": "25-44: one or two weak signals",
            "NO_ACTION": "0-24",
        },
        "flagged_for_inspection": inspect,
        "inspection_capacity_per_month": theft.INSPECTION_CAPACITY_PER_MONTH,
        "capacity_gap": inspect - theft.INSPECTION_CAPACITY_PER_MONTH,
        "suppressed_by_documentation": t["suppressed_by_documentation"],
        "would_have_been_flagged_without_that_check": t["would_have_been_flagged"],
        "physical_evidence": {
            "bypass_indicator": t["bypass_indicator"],
            "repeated_tampering": t["repeated_tampering"],
        },
        "by_division": t["by_division"],
        "inspection_history": theft.INSPECTION_HISTORY,
        "outcome_register": "getInspectionOutcomes has every inspection and the hit rate by "
                            "method, band, division and signal; getSignalCalibration what the "
                            "outcomes say about the weights.",
        "scoring_weights": theft.WEIGHTS,
        "scoring_note": (
            "Feeder and DT loss are NOT inputs to any consumer's score. Loss "
            "locates an area; it says nothing about which consumer on the "
            "feeder is responsible. It is available as context from "
            "getFeederLosses and must not be cited against an individual."
        ),
    }


@app.get("/screening/accounts", operation_id="listInspectionTargets",
         summary="Consumers ranked by anomaly risk, for intelligence-led inspection")
def screening_targets(min_risk: int = 0, division: str | None = None,
                      physical_evidence_only: bool = False,
                      limit: int = 20) -> dict:
    """The ranked inspection list.

    `physical_evidence_only` restricts to bypass indications and repeated
    tampering — the cases where the evidence is a thing at the premises rather
    than a pattern in a spreadsheet.
    """
    rows = [
        c for c in theft.RANKED
        if c.anomaly_risk >= min_risk
        and (division is None or c.division == division)
        and (not physical_evidence_only
             or c.bypass_indicator or c.tamper_events_12m >= 2)
    ]
    shown = rows[: max(1, min(limit, 100))]
    return {
        "matched": len(rows),
        "filters_applied": {
            "min_risk": min_risk, "division": division or "all",
            "physical_evidence_only": physical_evidence_only,
        },
        "accounts": [
            {"consumer_no": c.consumer_no, "division": c.division,
             "subdivision": c.subdivision, "category": c.category,
             "anomaly_risk": c.anomaly_risk, "recommended": c.recommended,
             "signals_fired": c.signals_fired,
             "connected_load_kw": c.connected_load_kw,
             "sanctioned_load_kw": c.sanctioned_load_kw,
             "documented_reason": c.documented_reason,
             "last_inspection": (outcomes.for_consumer(c.consumer_no) or [None])[0]}
            for c in shown
        ],
        "scoring_weights": theft.WEIGHTS,
    }


@app.get("/screening/accounts/{consumer_no}", operation_id="getAnomalyRiskScore",
         summary="One consumer's anomaly risk and the signals behind it")
def screening_score(consumer_no: str) -> dict:
    """The score with each signal's contribution.

    `signal_scores` shows what each pattern added. Peer deviation is capped
    low on purpose: a case resting on "consumes less than similar consumers"
    cannot reach the inspection band alone, because peer cohorts are never
    truly comparable and a score that let them dominate would send inspectors
    to households with small families and efficient appliances.
    """
    c = theft.BY_NO.get(consumer_no.upper())
    if c is None:
        raise HTTPException(
            404, f"No screened consumer {consumer_no} in the ranked list.")
    return {
        "consumer_no": c.consumer_no, "division": c.division,
        "subdivision": c.subdivision, "category": c.category,
        "anomaly_risk": c.anomaly_risk,
        "recommended": c.recommended,
        "signals_fired": c.signals_fired,
        "signal_scores": c.signal_scores,
        "documented_reason": c.documented_reason,
        "suppressed_by": c.suppressed_by,
        "risk_before_suppression": c.risk_before_suppression,
        "inspection_history": outcomes.for_consumer(c.consumer_no),
        "inputs": {
            "consumption_drop_pct": c.consumption_drop_pct,
            "load_factor_ratio": c.load_factor_ratio,
            "tamper_events_12m": c.tamper_events_12m,
            "night_day_ratio": c.night_day_ratio,
            "peer_deviation_pct": c.peer_deviation_pct,
            "bypass_indicator": c.bypass_indicator,
            "connected_load_kw": c.connected_load_kw,
            "sanctioned_load_kw": c.sanctioned_load_kw,
        },
        "area_context_not_scored": {
            "feeder": c.feeder, "feeder_loss_pct": c.feeder_loss_pct,
            "note": ("Feeder loss did not contribute to this score and must "
                     "not be cited as evidence against this consumer."),
        },
    }


# --- transformer energy balance -------------------------------------------------


@app.get("/dt/balance", operation_id="getDTEnergyBalance",
         summary="Distribution transformers ranked by commercial loss: energy in against billed")
def dt_balance(division: str | None = None, min_loss_pct: float = 12.0,
               limit: int = 25) -> dict:
    """Energy into each transformer against what its consumers were billed,
    less an estimated technical loss, over the last three months.

    The balance locates an area. It says nothing about which consumer on the
    transformer is responsible, and must not enter any consumer's anomaly
    score. Use explainDTLoss for what the consumers' own records can account
    for, and what is left.
    """
    return dt.ranked(division=division, min_loss_pct=min_loss_pct, limit=limit)


@app.get("/dt/{dt_id}/balance", operation_id="explainDTLoss",
         summary="One transformer: two years of balance, and what the consumers on it explain")
def dt_explain(dt_id: str) -> dict:
    """The monthly series, the consumers on the transformer whose own records
    could account for part of the gap (with how much), consumers with a
    documented reason, any disconnected or inactive meter still recording,
    and the remainder nobody explains.

    The remainder is resolved at the DT meter and on the LT line — CT ratio,
    unmetered connections — not by attributing it to the consumers who are
    left. The technical-loss figure is an estimate and is labelled one.
    """
    out = dt.explain(dt_id)
    if out is None:
        raise HTTPException(404, f"No transformer {dt_id}.")
    return out


# --- inactive meters still recording ---------------------------------------------


@app.get("/inactive-meters", operation_id="listInactiveMetersConsuming",
         summary="Accounts the billing system believes dead whose meters the head-end still hears from")
def inactive_listing(division: str | None = None, min_kwh: int = 0,
                     include_explained: bool = True, limit: int = 25) -> dict:
    """Permanently disconnected, closed, meter-removed-per-record and
    vacant-notified accounts with interval reads in the last three months.

    Temporarily disconnected accounts are the illegal-restoration screen's
    business and are not here. Every row carries the order-register check;
    explained rows stay in the list so the count of what the register
    resolved is visible. A reading is a lead for a field check, never a
    finding of unauthorised use.
    """
    return inactive.listing(division=division, min_kwh=min_kwh,
                            include_explained=include_explained, limit=limit)


@app.get("/inactive-meters/{consumer_no}", operation_id="getInactiveMeter",
         summary="One inactive account's meter reads, order-register check and what a visit should establish")
def inactive_one(consumer_no: str) -> dict:
    out = inactive.one(consumer_no)
    if out is None:
        raise HTTPException(404, f"No inactive account {consumer_no} with a recording meter.")
    return out


# --- inspection outcomes: closing the loop ----------------------------------------
# What the visits found, the hit rate the utility can quote from its own
# records, and what the outcomes say about the signal weights. A calibration
# is a proposal until a named person applies it.


@app.get("/inspections/outcomes", operation_id="getInspectionOutcomes",
         summary="Inspection outcomes and the hit rate: by method, band, division, quarter and signal")
def inspection_outcomes(division: str | None = None, method: str | None = None,
                        since: str | None = None) -> dict:
    """Every vigilance inspection on record with what the officer found, as
    rates. `by_method` is the number to quote: score-led against route-based.
    `by_band_at_selection` says whether the score discriminates. `by_signal`
    is what each signal earned at the premises and is the evidence behind
    getSignalCalibration. `method` is `random` or `score-led`; `since` an ISO date.
    """
    if method and method not in outcomes.METHODS:
        raise HTTPException(422, f"method must be one of {', '.join(outcomes.METHODS)}.")
    return outcomes.summary(division=division, method=method, since=since)


@app.post("/inspections/outcomes", operation_id="recordInspectionOutcome",
          summary="Record what a vigilance inspection found at a screened consumer's premises")
def record_outcome(consumer_no: str, result: str, assessed_amount_inr: float = 0.0,
                   inspected_on: str | None = None, notes: str = "",
                   method: str = "score-led", recorded_by: str | None = None) -> dict:
    """The field report, as a record. `result` is one of THEFT_135,
    UNAUTHORISED_USE_126, METER_FAULT, NO_FINDING, NOT_ACCESSIBLE; an assessed
    amount goes only with the first two. The record changes the hit rate and
    feeds the next calibration proposal. It changes no score and takes no
    action against anyone: what was found was found by the officer at the
    premises, and this writes it down.
    """
    try:
        return outcomes.record(consumer_no, result, assessed_amount_inr, inspected_on,
                               notes, method, recorded_by)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.post("/inspections/referrals", operation_id="referForInspection",
          summary="Refer a screened consumer to the vigilance wing with an action and the grounds")
def refer_for_inspection(consumer_no: str, action: str, grounds: str, referred_by: str = "",
                         exchange_ref: str = "", action_requested: str = "",
                         objection_kinds: str = "") -> dict:
    """The one write that touches a person: the consumer enters the vigilance
    queue with INSPECT_URGENT, INSPECT_ROUTINE, METER_TEST, MONITOR or
    NO_ACTION and the grounds on the record. The platform has the Advocate review
    it before this lands, and may bring the action down a step; `exchange_ref`
    and `action_requested` carry that. A referral is a decision to look, never
    a finding.
    """
    try:
        return referrals.refer("inspection", consumer_no, action, grounds, referred_by, exchange_ref,
                               action_requested, objection_kinds)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/inspections/referrals", operation_id="listInspectionReferrals",
         summary="The vigilance queue: referrals entered, latest first")
def inspection_referrals(division: str | None = None, limit: int = 25) -> dict:
    return referrals.listing("inspection", division=division, limit=limit)


@app.post("/restoration/referrals", operation_id="referForVerification",
          summary="Refer a disconnected account for field verification of a suspected illegal restoration")
def refer_for_verification(consumer_no: str, action: str, grounds: str, referred_by: str = "",
                           exchange_ref: str = "", action_requested: str = "",
                           objection_kinds: str = "") -> dict:
    """The restoration agent's one write that touches a person: VERIFY_URGENT,
    VERIFY_ROUTINE, RECONCILE_RECORDS or NO_ACTION with the grounds. The
    platform has the Advocate review it before it lands and may bring it down a step.
    """
    try:
        return referrals.refer("verification", consumer_no, action, grounds, referred_by, exchange_ref,
                               action_requested, objection_kinds)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/restoration/referrals", operation_id="listVerificationReferrals",
         summary="The restoration verification queue, latest first")
def verification_referrals(division: str | None = None, limit: int = 25) -> dict:
    return referrals.listing("verification", division=division, limit=limit)


@app.post("/td/actions", operation_id="issueRecoveryAction",
          summary="Raise a recovery step on a temporarily disconnected account")
def issue_recovery_action(consumer_no: str, action: str, grounds: str, referred_by: str = "",
                          exchange_ref: str = "", action_requested: str = "",
                          objection_kinds: str = "") -> dict:
    """The recovery agent's one write that touches a person: PD_REVIEW (refer
    for permanent disconnection), FIELD_VISIT, NOTICE or NO_ACTION with the
    grounds. The platform has the Advocate review it before it lands and may bring
    it down a step.
    """
    try:
        return referrals.refer("recovery", consumer_no, action, grounds, referred_by, exchange_ref,
                               action_requested, objection_kinds)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/td/actions", operation_id="listRecoveryActions",
         summary="Recovery steps raised on TD accounts, latest first")
def recovery_actions(division: str | None = None, limit: int = 25) -> dict:
    return referrals.listing("recovery", division=division, limit=limit)


@app.get("/inspections/calibration", operation_id="getSignalCalibration",
         summary="What the inspection outcomes say about each signal's weight, as a proposal")
def signal_calibration() -> dict:
    """For each signal: how often it was present on an inspected premises,
    how often those visits booked a case against other signalled premises,
    the weight it carries now and the weight the outcomes propose, with the
    evidence grade. `effect_if_applied` is what would move in the ranked
    list. Nothing here changes a score; applySignalCalibration does, on a
    named person's approval.
    """
    return outcomes.calibration()


@app.post("/inspections/calibration", operation_id="applySignalCalibration",
          summary="Apply the proposed signal weights to the screening, on a named person's approval")
def apply_calibration(approved_by: str, note: str = "", revert: bool = False) -> dict:
    """Re-scores the ranked list with the proposed weights and records who
    approved it. `revert=true` puts the base weights back. The documented-
    reason suppression is untouched either way.
    """
    try:
        return outcomes.apply(approved_by, note, revert)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/screening/inspection-plan", operation_id="buildInspectionPlan",
         summary="Select the consumers an enforcement wing should inspect this month")
def inspection_plan(capacity: int = 0, division: str | None = None,
                    min_risk: int = 70) -> dict:
    """The month's inspection list, sized to enforcement capacity.

    Excludes anything with a documented explanation, and says how many that
    was — the count is the difference between intelligence-led inspection and
    an automated harassment programme.
    """
    cap = capacity if capacity > 0 else theft.INSPECTION_CAPACITY_PER_MONTH
    if cap > theft.INSPECTION_CAPACITY_PER_MONTH:
        raise HTTPException(
            400,
            f"Inspection capacity is {theft.INSPECTION_CAPACITY_PER_MONTH:,} "
            f"per month; {cap:,} was requested.")
    # Filtered on the score after suppression, and NOT on whether a documented
    # reason exists. A tariff change explains a consumer's peer deviation; it
    # does not explain the bypass found at their premises. Excluding every
    # account that has any documentation dropped consumers with unexplained
    # physical evidence off the list because a clerk had filed something about
    # a different signal.
    #
    # Suppression already does the right thing: it removes the signals the
    # document explains, so an account whose remaining score clears the
    # threshold belongs on the list and one whose does not has left it.
    eligible = [
        c for c in theft.RANKED
        if c.anomaly_risk >= min_risk
        and (division is None or c.division == division)
    ]
    # A premises inspected in the last six months is not visited again on the
    # same evidence; the outcome register knows which those are.
    recent = outcomes.inspected_recently()
    pool = [c for c in eligible if c.consumer_no not in recent]
    selected = pool[:cap]
    from collections import Counter
    led = outcomes.summary(method="score-led")["by_method"]["score-led"]
    hit = led["hit_rate"] or theft.INSPECTION_HISTORY[-1]["hit_rate"]
    return {
        "screened": theft.TOTALS["screened"],
        "selected": len(selected),
        "already_inspected_excluded": len(eligible) - len(pool),
        "capacity_used": f"{len(selected):,} of {theft.INSPECTION_CAPACITY_PER_MONTH:,}",
        "risk_range": (f"{selected[-1].anomaly_risk}-{selected[0].anomaly_risk}"
                       if selected else "none"),
        "cost": round(len(selected) * theft.INSPECTION_COST, 2),
        "documented_explanation_applied": theft.TOTALS["suppressed_by_documentation"],
        "dropped_below_threshold_by_documentation":
            theft.TOTALS["would_have_been_flagged"],
        "in_plan_with_partial_documentation": sum(
            1 for c in selected if c.suppressed_by),
        "with_physical_evidence": sum(
            1 for c in selected if c.bypass_indicator or c.tamper_events_12m >= 2),
        "signal_mix": dict(Counter(
            k for c in selected for k in c.signal_scores).most_common()),
        "expected_hit_rate_from_register": hit,
        "expected_findings": int(len(selected) * hit),
        "comparison": (
            f"Route-based inspection booked a case in 6.5% of visits. "
            f"Score-led inspection has booked one in {hit * 100:.1f}% "
            f"(getInspectionOutcomes)."),
        "sample": [
            {"consumer_no": c.consumer_no, "anomaly_risk": c.anomaly_risk,
             "recommended": c.recommended, "signals_fired": c.signals_fired}
            for c in selected[:10]
        ],
        "caveat": (
            "This is a list of consumers to look at. It is not a finding of "
            "theft against any of them, and none of these scores establishes "
            "one — that is done at the premises by an authorised officer."
        ),
    }


@app.get("/screening/export", operation_id="exportInspectionList",
         summary="Write the ranked inspection list to CSV and return its link")
def screening_export(min_risk: int = 45, division: str | None = None,
                     include_documented: bool = False) -> dict:
    """Export the ranked screening list. The rows do not come back here."""
    exports = Path(__file__).resolve().parent / "_exports"
    exports.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    name = f"inspection-list-{stamp}.csv"
    path = exports / name
    # Nine columns for an enforcement wing. The seven signal values belong to
    # the case file, not the worklist, and getAnomalyRiskScore returns them
    # with each signal's contribution. bypass_indicator stays because it is
    # physical evidence and changes what the team looks for; documented_reason
    # stays because a consumer with a recorded explanation must be visible as
    # such on the list itself.
    # The signal values stay. A score alone tells an inspector to go; it does
    # not tell them what to look for, and "consumption down 62%" and "45 kW
    # connected against 30 kW sanctioned" lead to completely different visits —
    # the second is a §126 load case that can be settled from the meter board.
    columns = [
        "consumer_no", "division", "subdivision", "category", "anomaly_risk",
        "recommended", "consumption_drop_pct", "tamper_events_12m",
        "bypass_indicator", "connected_load_kw", "sanctioned_load_kw",
        "documented_reason",
    ]
    rows = 0
    preview: list[dict] = []
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        for c in theft.stream_book():
            if c.anomaly_risk < min_risk:
                continue
            if division and c.division != division:
                continue
            if not include_documented and c.suppressed_by:
                continue
            record = {k: getattr(c, k) for k in columns}
            writer.writerow(record)
            rows += 1
            if len(preview) < 5:
                preview.append(record)
    return {
        "rows": rows, "file": name,
        "download_url": f"{PUBLIC_BASE_URL}/discom/exports/{name}",
        "size_kb": round(path.stat().st_size / 1024, 1),
        "columns": columns,
        "filters_applied": {"min_risk": min_risk, "division": division or "all",
                            "include_documented": include_documented},
        "preview": preview,
        "note": ("Full list in the file. Every row is a consumer to look at, "
                 "not a consumer who has stolen anything."),
    }


# --- site survey queue -----------------------------------------------------
# Use case 4. The per-consumer survey tools above review one submission; these
# run the month's queue and say what a reviewer must look at by hand.

@app.get("/surveys/queue", operation_id="getSurveyQueue",
         summary="The month's submitted surveys: outcomes, discrepancies, effort")
def survey_queue() -> dict:
    """What the queue produced, and what still needs a person.

    `needs_human_review` is the number that matters for the productivity
    argument, and the number that keeps it honest. Straight-through processing
    is the benefit; the residue is the cases where a machine deciding on its
    own would attach a survey to the wrong consumer or clear a premises that
    should be referred.
    """
    t = survey.TOTALS
    n = t["surveys"]
    return {
        "surveys": n,
        "by_status": t["by_status"],
        "status_meaning": {
            "VERIFIED": "images sufficient, meter number matches, nothing disagrees",
            "PARTIAL": "usable, but something is missing or disagrees with the record",
            "UNUSABLE": "the images do not show what they need to show",
        },
        "meter_number_outcomes": t["meter_number"],
        "meter_number_note": (
            "LIKELY_OCR_ARTEFACT means the read differs from the record by one "
            "known confusion pair — 8/B, 0/O, 1/7, 5/S, 6/G. It is flagged for "
            "manual confirmation and never silently corrected to match, "
            "because silent correction is how a genuine meter swap disappears."
        ),
        "needs_human_review": t["needs_human"],
        "straight_through": n - t["needs_human"],
        "straight_through_pct": round((n - t["needs_human"]) / n * 100, 1),
        "discrepancies_by_type": t["discrepancy_counts"],
        "referrals": t["referrals"],
        "effort": {
            "minutes_per_survey_manual": survey.MINUTES_MANUAL,
            "minutes_per_survey_assisted": survey.MINUTES_ASSISTED,
            "hours_manual": round(t["minutes_manual"] / 60, 1),
            "hours_assisted": round(t["minutes_assisted"] / 60, 1),
            "hours_saved": round(
                (t["minutes_manual"] - t["minutes_assisted"]) / 60, 1),
            "note": ("The residue is walking, photographing and judgement. "
                     "This removes the typing and the cross-checking, not the "
                     "visit."),
        },
        "caveat": (
            "Detections come from a vision service and are claims with "
            "confidences, not observations. Absence of a detection means the "
            "thing was not detected in the images provided, which is not the "
            "same as it not being there."
        ),
    }


@app.get("/surveys", operation_id="listSurveysForReview",
         summary="Surveys needing a person, filterable by what is wrong")
def surveys_for_review(status: str | None = None,
                       discrepancy_type: str | None = None,
                       referral: str | None = None,
                       needs_human: bool = True,
                       limit: int = 20) -> dict:
    """The review queue, so a reviewer works the exceptions rather than all
    three thousand."""
    rows = [
        s for s in survey.SURVEYS
        if (not needs_human or s.needs_human)
        and (status is None or s.status == status)
        and (discrepancy_type is None or discrepancy_type in s.discrepancy_types)
        and (referral is None or s.referral == referral)
    ]
    shown = rows[: max(1, min(limit, 100))]
    return {
        "matched": len(rows),
        "filters_applied": {
            "status": status or "all",
            "discrepancy_type": discrepancy_type or "all",
            "referral": referral or "all",
            "needs_human": needs_human,
        },
        "surveys": [
            {"survey_id": s.survey_id, "consumer_no": s.consumer_no,
             "division": s.division, "surveyor": s.surveyor,
             "submitted": s.submitted, "status": s.status,
             "meter_number_outcome": s.meter_number_outcome,
             "discrepancies": s.discrepancies,
             "referral": s.referral}
            for s in shown
        ],
    }


@app.get("/surveys/{survey_id}", operation_id="getSurveyReview",
         summary="One survey: detections, OCR, and what disagrees with the record")
def survey_review(survey_id: str) -> dict:
    """Everything about one submission.

    Detections are grouped by confidence so a low-confidence claim cannot be
    read as a finding. `not_captured` is as important as anything detected: a
    seal that was not photographed is not a missing seal, and only the first of
    those supports an assessment.
    """
    s = survey.BY_ID.get(survey_id.upper())
    if s is None:
        raise HTTPException(404, f"No survey {survey_id}.")
    strong = [d for d in s.detections if d["confidence"] >= 0.7]
    weak = [d for d in s.detections if d["confidence"] < 0.7]
    return {
        "survey_id": s.survey_id, "consumer_no": s.consumer_no,
        "division": s.division, "surveyor": s.surveyor,
        "submitted": s.submitted, "images": s.images,
        "status": s.status,
        "meter_number": {
            "read": s.ocr_meter_number,
            "confidence": s.ocr_confidence,
            "on_record": s.record_meter_number,
            "outcome": s.meter_number_outcome,
        },
        "reading": {"photographed": s.ocr_reading,
                    "last_billed": s.record_last_read},
        "detections_confident": strong,
        "detections_low_confidence": weak,
        "low_confidence_note": (
            "Below 0.7. Report these as what the analysis claimed, with the "
            "confidence, and never merge them into a conclusion."),
        "not_captured": s.not_captured,
        "record": {"supply_status": s.record_supply_status,
                   "tariff_category": s.record_tariff_category},
        "discrepancies": s.discrepancies,
        "discrepancy_types": s.discrepancy_types,
        "referral": s.referral,
        "needs_human_review": s.needs_human,
    }


@app.get("/surveys/export/csv", operation_id="exportSurveyResults",
         summary="Write the survey queue results to CSV and return its link")
def survey_export(status: str | None = None, needs_human: bool = False) -> dict:
    """Export the queue. The rows do not come back through this call."""
    exports = Path(__file__).resolve().parent / "_exports"
    exports.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    name = f"survey-results-{stamp}.csv"
    path = exports / name
    columns = ["survey_id", "consumer_no", "division", "surveyor", "submitted",
               "status", "ocr_meter_number", "ocr_confidence",
               "record_meter_number", "meter_number_outcome", "ocr_reading",
               "record_last_read", "referral", "needs_human"]
    rows = 0
    preview: list[dict] = []
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=[*columns, "discrepancies"])
        writer.writeheader()
        for s in survey.SURVEYS:
            if status and s.status != status:
                continue
            if needs_human and not s.needs_human:
                continue
            record = {k: getattr(s, k) for k in columns}
            record["discrepancies"] = "; ".join(s.discrepancies)
            writer.writerow(record)
            rows += 1
            if len(preview) < 5:
                preview.append(record)
    return {
        "rows": rows, "file": name,
        "download_url": f"{PUBLIC_BASE_URL}/discom/exports/{name}",
        "size_kb": round(path.stat().st_size / 1024, 1),
        "columns": [*columns, "discrepancies"],
        "filters_applied": {"status": status or "all", "needs_human": needs_human},
        "preview": preview,
    }


# --- illegal restoration screening -----------------------------------------
# Use case 5. Screens the TD book for supply restored without authorisation and
# generates the inspection tasks.

@app.get("/restoration/screening", operation_id="getRestorationScreening",
         summary="TD accounts showing consumption after disconnection, screened")
def restoration_screening() -> dict:
    """How many apparent restorations there are, and how many survive scrutiny.

    The gap between those two numbers is the whole value. Consumption after a
    disconnection looks like an offence and usually is not: the billing system
    generates provisional bills for disconnected consumers, disconnection
    orders get closed without being executed, and consumers pay for
    restorations the ledger has not caught up with.

    A screening run that reports the first number as its finding sends
    enforcement teams to thousands of people who did nothing.
    """
    r = td.TOTALS["restoration"]
    q = td.TOTALS.get("silent") or {}
    clean = r["with_consumption"] - r["blocked_estimated"] - r["blocked_execution"]
    return {
        "td_book": td.TOTALS["accounts"],
        "consumption_after_disconnection": r["with_consumption"],
        "inspection_worthy_risk_70_plus": r["risk_70_plus"],
        "excluded": {
            "estimated_reads_only": r["blocked_estimated"],
            "disconnection_execution_unconfirmed": r["blocked_execution"],
        },
        "flagged_but_paid_near_restart": r["payment_near_restart"],
        "after_exclusions": clean,
        "why_excluded": {
            "estimated_reads_only": (
                "The billing system raises provisional bills for disconnected "
                "consumers. That is not consumption; nobody measured it, and a "
                "case built on it is not a case."),
            "disconnection_execution_unconfirmed": (
                "No field acknowledgement, so the disconnection may never have "
                "happened. Then consumption afterwards proves nothing and the "
                "finding is a process failure in the DISCOM's own records, not "
                "an offence by the consumer."),
            "flagged_but_paid_near_restart": (
                "A payment shortly before consumption resumes points at an "
                "authorised restoration whose ledger entry lagged. Scored down "
                "heavily rather than excluded, because the payment may have "
                "been for arrears rather than reconnection."),
        },
        "scoring_note": (
            "Risk is capped at 30 where execution is unconfirmed or the reads "
            "are estimated — capped rather than zeroed, because the case is "
            "still worth resolving, just not by sending an enforcement team."
        ),
        "silent_restoration": {
            "what_it_is": (
                "The disconnected meter reads zero, as it should, but the premises "
                "is drawing power: hooked straight to the line, so the "
                "transformer's loss rises by about what the premises used to "
                "take; or fed from a neighbour, whose meter jumps by about that "
                "much. A screen on meter consumption alone never sees these."),
            "zero_reads_with_a_signal": q.get("zero_reads_with_signal", 0),
            "by_signal": q.get("by_kind", {}),
            "inspection_worthy_risk_70_plus": q.get("risk_70_plus", 0),
            "transformer_only_capped_at_55": q.get("capped_transformer_only", 0),
            "accounts_whose_transformer_is_metered": q.get("dt_metered_accounts", 0),
            "excluded_as_explained": {
                "transformer_loss_rise_documented": q.get("dt_rise_explained", 0),
                "neighbour_jump_documented": q.get("neighbour_jump_explained", 0),
            },
            "why": {
                "transformer_only": (
                    "A rise in the transformer's loss says someone on that "
                    "transformer draws power unmetered — not that it is this "
                    "premises. Capped at 55 unless the premises is seen occupied "
                    "or a neighbour's jump points at it: survey first."),
                "documented_explanations": (
                    "A loss rise from a summer overload, a late line repair or a "
                    "replaced transformer meter, and a neighbour's jump from new "
                    "occupants, a sanctioned load enhancement or a registered "
                    "business, are not evidence and are taken off before scoring."),
                "noise": (
                    f"A transformer's loss wanders by up to {td.DT_NOISE_KWH} kWh a "
                    "month on its own; a rise inside that counts as nothing. So "
                    "small premises hooked to the line are honestly undetectable "
                    "at the transformer."),
                "unmetered_transformers": (
                    "Most transformers have no meter of their own; there only the "
                    "neighbour signal is available."),
            },
        },
    }


@app.get("/restoration/cases", operation_id="listRestorationCases",
         summary="Suspected illegal restorations, ranked by risk")
def restoration_cases(min_risk: int = 70, division: str | None = None,
                      include_blocked: bool = False, limit: int = 20,
                      kind: str | None = None) -> dict:
    """The ranked case list, with the four figures each case rests on."""
    rows = [
        a for a in td.RANKED
        if a.restoration_kind
        and a.restoration_risk >= min_risk
        and (include_blocked or not a.restoration_blocked_by)
        and (division is None or a.division == division)
        and (kind is None or a.restoration_kind == kind)
    ]
    rows.sort(key=lambda a: a.restoration_risk, reverse=True)
    shown = rows[: max(1, min(limit, 100))]
    return {
        "matched": len(rows),
        "filters_applied": {"min_risk": min_risk, "division": division or "all",
                            "include_blocked": include_blocked, "kind": kind or "all"},
        "cases": [
            {"consumer_no": a.consumer_no, "division": a.division,
             "restoration_risk": a.restoration_risk,
             "kind": a.restoration_kind,
             "silent_signals": _silent_brief(a),
             "disconnected_on_day": a.td_days,
             "expected_consumption": 0,
             "actual_consumption_kwh": a.consumption_after_td_kwh,
             "pre_td_monthly_avg": a.pre_td_monthly_avg,
             "consumption_basis": a.consumption_basis,
             "restart_period": a.restart_period,
             "execution_confirmed": a.executed_and_acknowledged,
             "meter_status": a.meter_status,
             "survey_finding": a.survey_finding,
             "payment_near_restart": a.payment_near_restart,
             "blocked_by": a.restoration_blocked_by}
            for a in shown
        ],
    }


def _silent_brief(a) -> dict | None:
    """The transformer and neighbour figures, for a case that rests on them."""
    s = td.silent_signals(a)
    if not (s["dt_unmetered_share"] or s["neighbour_share"] or s["dt_loss_explanation"]
            or a.neighbour_jumps):
        return None
    return {
        "dt_id": a.dt_id, "dt_metered": a.dt_metered,
        "dt_loss_rise_kwh": s["dt_loss_rise_kwh"],
        "dt_unmetered_estimate_kwh": s["dt_unmetered_estimate_kwh"],
        "dt_unmetered_share_of_old_use": s["dt_unmetered_share"],
        "dt_loss_explanation": s["dt_loss_explanation"],
        "neighbour_jump_unexplained_kwh": s["neighbour_jump_unexplained_kwh"],
        "neighbour_share_of_old_use": s["neighbour_share"],
    }


@app.get("/restoration/cases/{consumer_no}", operation_id="getRestorationCase",
         summary="One suspected restoration: the four figures and the factors")
def restoration_case(consumer_no: str) -> dict:
    """One case, laid out as the four figures it rests on.

    Disconnection, expected consumption, actual consumption, and the gap. Every
    restoration report is those four numbers plus what else could explain them.
    """
    a = td.BY_NO.get(consumer_no.upper())
    if a is None:
        raise HTTPException(404, f"No TD account {consumer_no}.")
    gap = a.consumption_after_td_kwh
    s = td.silent_signals(a)
    before, after = td.dt_loss(a) if a.dt_metered else (None, None)
    return {
        "consumer_no": a.consumer_no, "division": a.division,
        "restoration_risk": a.restoration_risk,
        "kind": a.restoration_kind or None,
        "the_four_figures": {
            "disconnected_days_ago": a.td_days,
            "expected_consumption_kwh": 0,
            "actual_consumption_kwh": a.consumption_after_td_kwh,
            "gap_kwh": gap,
            "gap_as_share_of_pre_td_normal": (
                round(gap / a.pre_td_monthly_avg, 2)
                if a.pre_td_monthly_avg else None),
        },
        "consumption_basis": a.consumption_basis,
        "restart_period": a.restart_period,
        "execution": {
            "confirmed_and_acknowledged": a.executed_and_acknowledged,
            "note": ("Without a field acknowledgement the disconnection may "
                     "never have happened, and there is no offence to find."),
        },
        "alternative_explanations": {
            "payment_near_restart": a.payment_near_restart,
            "estimated_reads": a.consumption_basis == "estimated",
            "meter_status": a.meter_status,
            "survey_finding": a.survey_finding,
        },
        "what_the_meter_cannot_show": {
            "pre_td_monthly_avg_kwh": a.pre_td_monthly_avg,
            "transformer": {
                "dt_id": a.dt_id, "metered": a.dt_metered,
                "input_kwh_before_after": ([a.dt_input_before_kwh, a.dt_input_after_kwh]
                                           if a.dt_metered else None),
                "billed_kwh_before_after": ([a.dt_billed_before_kwh, a.dt_billed_after_kwh]
                                            if a.dt_metered else None),
                "loss_kwh_before_after": [before, after] if a.dt_metered else None,
                "loss_rise_kwh": s["dt_loss_rise_kwh"],
                "documented_explanation": s["dt_loss_explanation"],
                "explained_kwh": s["dt_loss_explained_kwh"],
                "unmetered_estimate_kwh": s["dt_unmetered_estimate_kwh"],
                "unmetered_share_of_old_use": s["dt_unmetered_share"],
                "reading": (
                    "No meter on this transformer: only the neighbours can be checked."
                    if not a.dt_metered else
                    "The loss rose by about what the premises used to take, with "
                    "nothing documented to explain it: something on this transformer "
                    "draws that much unmetered. It names the transformer, not the house."
                    if s["dt_unmetered_share"] >= 0.4 else
                    "The loss did not rise beyond what is documented or normal wander."),
            },
            "neighbours": {
                "checked": a.neighbours_checked,
                "jumps": a.neighbour_jumps,
                "unexplained_jump_kwh": s["neighbour_jump_unexplained_kwh"],
                "share_of_old_use": s["neighbour_share"],
            },
        },
        "risk_factors": a.restoration_factors,
        "blocked_by": a.restoration_blocked_by,
    }


@app.get("/restoration/tasks", operation_id="buildRestorationTasks",
         summary="Generate inspection tasks for the confirmed restoration cases")
def restoration_tasks(limit: int = 50, division: str | None = None,
                      min_risk: int = 70, kind: str | None = None) -> dict:
    """The inspection tasks this screening would raise.

    Returns the task specifications rather than creating them. Every tool in
    this service is read-only: an agent that can write work orders into the
    systems of record is a demo of something nobody should deploy, and the task
    list is just as useful handed to whoever does raise them.

    Each task says what to look for at that specific premises, which depends on
    how the disconnection was effected — there is no point sending someone to
    check a pole termination when the meter was removed.
    """
    rows = [
        a for a in td.RANKED
        if a.restoration_kind
        and a.restoration_risk >= min_risk
        and not a.restoration_blocked_by
        and (division is None or a.division == division)
        and (kind is None or a.restoration_kind == kind)
    ]
    rows.sort(key=lambda a: a.restoration_risk, reverse=True)
    shown = rows[: max(1, min(limit, 100))]
    tasks = []
    for a in shown:
        look_for = ["the service cable between the pole and the premises",
                    "the meter terminal chamber and its seal"]
        if a.meter_status == "removed":
            look_for = ["a meter installed since removal, or a direct "
                        "connection where the meter was",
                        "the service position at the pole"]
        elif a.meter_status == "missing":
            look_for.insert(0, "whether any meter is present at all")
        s = td.silent_signals(a)
        basis = (f"{a.consumption_after_td_kwh} kWh recorded on actual "
                 f"reads after a confirmed disconnection {a.td_days} days "
                 f"ago; expected 0")
        if a.restoration_kind in ("dt_loss", "dt_and_neighbour"):
            look_for = [("a direct connection from the pole or the LT line to the "
                         "premises, bypassing the meter (hooking)"),
                        "whether the premises is lit and in use"]
            basis = (f"Meter reads 0 after a confirmed disconnection {a.td_days} days "
                     f"ago, but transformer {a.dt_id}'s loss rose by "
                     f"{s['dt_unmetered_estimate_kwh']} kWh a month — about "
                     f"{s['dt_unmetered_share']:.0%} of the "
                     f"{a.pre_td_monthly_avg} kWh the premises used to take — "
                     "with nothing documented to explain it")
        if a.restoration_kind in ("neighbour_supply", "dt_and_neighbour"):
            look_for.append("a cable from a neighbouring premises into this one; the "
                            "neighbour's meter and its load")
            nb = (f"a neighbour's consumption jumped by "
                  f"{s['neighbour_jump_unexplained_kwh']} kWh a month after the "
                  f"disconnection, unexplained")
            basis = (basis + "; " + nb) if a.restoration_kind == "dt_and_neighbour" else (
                f"Meter reads 0 after a confirmed disconnection {a.td_days} days ago, "
                f"but {nb} — about {s['neighbour_share']:.0%} of the "
                f"{a.pre_td_monthly_avg} kWh the premises used to take")
        tasks.append({
            "task_type": "RESTORATION_INSPECTION",
            "consumer_no": a.consumer_no,
            "division": a.division, "subdivision": a.subdivision,
            "priority": "urgent" if a.restoration_risk >= 85 else "routine",
            "restoration_risk": a.restoration_risk,
            "kind": a.restoration_kind,
            "basis": basis,
            "look_for": look_for,
            "note": ("Confirm before assessing. This is a case to inspect, "
                     "not a finding that supply was restored unlawfully."),
        })
    return {
        "tasks_generated": len(tasks),
        "matched": len(rows),
        "filters_applied": {"min_risk": min_risk, "division": division or "all",
                            "kind": kind or "all"},
        "tasks": tasks,
        "note": ("Task specifications only — nothing was written to any system "
                 "of record. Every tool here is read-only."),
    }


@app.get("/restoration/export", operation_id="exportRestorationCases",
         summary="Write the restoration case list to CSV and return its link")
def restoration_export(min_risk: int = 70, include_blocked: bool = False) -> dict:
    """Export the case list. The rows do not come back through this call."""
    exports = Path(__file__).resolve().parent / "_exports"
    exports.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    name = f"restoration-cases-{stamp}.csv"
    path = exports / name
    # The restoration_kind, dt_id and the two silent figures say what a case
    # with a zero meter rests on. The four figures a case rests on stay — disconnection age,
    # the consumption after it, and what it was before — because those are the
    # case. consumption_basis and restoration_blocked_by stay because a row
    # built on estimated reads is not a case at all, and an officer needs to
    # see that on the line rather than discover it at the premises.
    # executed_and_acknowledged should never have come out: without it the
    # disconnection may never have happened, and then there is no offence and
    # the row is a records failure rather than a case. meter_status decides
    # what an inspector looks for — there is no point checking a pole
    # termination where the meter was removed. payment_near_restart is the
    # innocent explanation, and survey_finding is the site evidence.
    columns = ["consumer_no", "division", "subdivision", "restoration_risk",
               "td_days", "consumption_after_td_kwh", "pre_td_monthly_avg",
               "consumption_basis", "executed_and_acknowledged",
               "meter_status", "survey_finding", "payment_near_restart",
               "restoration_blocked_by", "restoration_kind", "dt_id",
               "dt_unmetered_estimate_kwh", "neighbour_jump_unexplained_kwh"]
    rows = 0
    preview: list[dict] = []
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        for a in td.stream_book():
            if not a.restoration_kind:
                continue
            if a.restoration_risk < min_risk:
                continue
            if not include_blocked and a.restoration_blocked_by:
                continue
            # The transformer and neighbour figures are worked out, not stored.
            sig = td.silent_signals(a)
            record = {c: (sig[c] if c in sig else getattr(a, c)) for c in columns}
            writer.writerow(record)
            rows += 1
            if len(preview) < 5:
                preview.append(record)
    return {
        "rows": rows, "file": name,
        "download_url": f"{PUBLIC_BASE_URL}/discom/exports/{name}",
        "size_kb": round(path.stat().st_size / 1024, 1),
        "columns": columns,
        "filters_applied": {"min_risk": min_risk,
                            "include_blocked": include_blocked},
        "preview": preview,
    }


# --- complaint queue ---
# Mounted at /complaint-queue rather than /complaints: the
# single-complaint route above is /complaints/{complaint_id} and
# matches any literal path added after it, so /complaints/queue
# arrived as a lookup for a complaint called 'queue'.----------------------------------------------------
# Use case 6. Eight thousand a month, with statutory clocks running on each.

@app.get("/outcomes", operation_id="getOutcomes",
         summary="What the DISCOM achieved in a period, each against its baseline")
def get_outcomes(start: str | None = None, end: str | None = None) -> dict:
    """Business outcomes for the platform's scorecard, from the DISCOM's records.

    The contract any DISCOM's own API can meet: a list of measures, each with
    its value for the period, the baseline it is judged against, which way is
    better, and whether it is money the work brought in (`counts_toward_return`),
    which the scorecard sets against what the agents cost.

    In this demo the figures come from the campaign and inspection records
    above, spread over the days asked for; a DISCOM's API reports its own.
    """
    from datetime import date, timedelta

    try:
        d1 = date.fromisoformat(end) if end else date.today()
        d0 = date.fromisoformat(start) if start else d1 - timedelta(days=29)
    except ValueError as exc:
        raise HTTPException(422, "Dates as YYYY-MM-DD.") from exc
    if d1 < d0:
        raise HTTPException(422, "The end is before the start.")
    days = (d1 - d0).days + 1

    targeted = next(c for c in portfolio.CAMPAIGNS if c["campaign"] == "CAM-2026-07")
    by_balance = next(c for c in portfolio.CAMPAIGNS if c["campaign"] == "CAM-2026-03")
    pilot = next(h for h in theft.INSPECTION_HISTORY if h["method"] == "score-led pilot")
    random_ = [h for h in theft.INSPECTION_HISTORY if h["method"] == "random"]
    random_hit = sum(h["theft_or_unauthorised_found"] for h in random_) / sum(h["inspections"] for h in random_)
    sla = complaints.TOTALS["by_sla"]
    within = sla["WITHIN"] / max(1, sum(sla.values()))

    recovered = round(targeted["recovered"] * days / 30, 2)
    inspections = round(pilot["inspections"] * days / 91)
    found = round(inspections * pilot["hit_rate"])
    assessed = round(pilot["assessed_value"] * days / 91, 2)
    return {
        "source": "DISCOM demo records (campaign history, inspection results, complaint register)",
        # Made-up figures for demonstrations: the platform labels them as
        # sample and never adds them into a return.
        "sample": True,
        "currency": "INR",
        "period": {"start": d0.isoformat(), "end": d1.isoformat(), "days": days},
        "measures": [
            {"key": "arrears_recovered", "area": "Collections", "label": "Arrears recovered after AI-targeted calls",
             "unit": "inr", "value": recovered, "baseline": None, "better": "up", "counts_toward_return": True,
             "note": "Calls to the accounts the payment-probability score picked (recent deterioration)."},
            {"key": "return_per_rupee", "area": "Collections", "label": "Recovered per ₹1 of campaign cost",
             "unit": "x", "value": targeted["recovered_per_rupee_cost"], "baseline": by_balance["recovered_per_rupee_cost"],
             "baseline_label": "field visits targeted by balance", "better": "up"},
            {"key": "theft_hit_rate", "area": "Theft", "label": "Inspections that found theft or unauthorised use",
             "unit": "pct", "value": round(100 * pilot["hit_rate"], 1), "baseline": round(100 * random_hit, 1),
             "baseline_label": "random, route-based inspections", "better": "up"},
            {"key": "theft_cases", "area": "Theft", "label": "Theft cases found",
             "unit": "count", "value": found, "baseline": round(inspections * random_hit),
             "baseline_label": "the same number of random inspections", "better": "up"},
            {"key": "assessed_value", "area": "Theft", "label": "Value assessed on theft cases",
             "unit": "inr", "value": assessed, "baseline": None, "better": "up", "counts_toward_return": True,
             "note": "Assessed under Section 135; collected over the following months."},
            {"key": "complaints_within_sla", "area": "Complaints", "label": "Complaints resolved within SLA",
             "unit": "pct", "value": round(100 * within, 1), "baseline": None, "better": "up",
             "note": "No earlier figure in these records to compare with. A breach is a compensation liability under the Standards of Performance."},
        ],
    }


@app.get("/complaint-queue", operation_id="getComplaintQueue",
         summary="The month's complaints: categories, priorities, SLA and escalation")
def complaint_queue() -> dict:
    """The whole queue, classified.

    `safety_overrides` is the count worth reading first: complaints that
    arrived as something else — a billing query, an outage report — and
    contained a description of danger. Sparking, a burning smell, a fallen
    conductor. Classified by their first sentence they would sit in a
    seven-day billing queue.
    """
    t = complaints.TOTALS
    return {
        "complaints": t["complaints"],
        "by_category": t["by_category"],
        "by_priority": t["by_priority"],
        "by_department": t["by_department"],
        "sla": t["by_sla"],
        "escalation_risk": t["escalation"],
        "repeats": t["repeats"],
        "safety_overrides": t["safety_overrides"],
        "safety_override_note": (
            "Complaints raised as something else that contain a description of "
            "danger. Safety is checked before category, not as a tie-break."),
        "estimation_catchup_diagnosed": t["estimation_catchup"],
        "estimation_catchup_note": (
            "Billing complaints whose cause is a run of estimated periods "
            "followed by an actual read, not a fast meter. These need an "
            "explanation to the consumer, not a meter test."),
        "prior_closed_without_visit": t["closed_without_visit_history"],
        "sla_windows_hours": {k: v["hours"] for k, v in complaints.SLA.items()},
        "sla_note": (
            "Standards of Performance set by the state commission. A breach is "
            "a compensation liability, not a service metric."),
    }


@app.get("/complaint-queue/list", operation_id="listComplaintsForAction",
         summary="Complaints filtered by priority, SLA status, escalation or department")
def complaints_for_action(priority: str | None = None,
                          sla_status: str | None = None,
                          escalation_risk: str | None = None,
                          department: str | None = None,
                          category: str | None = None,
                          unresolved_only: bool = True,
                          limit: int = 20) -> dict:
    """The working queue, so a supervisor sees the exceptions."""
    rows = [
        c for c in complaints.COMPLAINTS
        if (not unresolved_only or not c.resolved)
        and (priority is None or c.priority == priority)
        and (sla_status is None or c.sla_status == sla_status)
        and (escalation_risk is None or c.escalation_risk == escalation_risk)
        and (department is None or c.department == department)
        and (category is None or c.category == category)
    ]
    rows.sort(key=lambda c: c.hours_remaining)
    shown = rows[: max(1, min(limit, 100))]
    return {
        "matched": len(rows),
        "filters_applied": {
            "priority": priority or "all", "sla_status": sla_status or "all",
            "escalation_risk": escalation_risk or "all",
            "department": department or "all", "category": category or "all",
            "unresolved_only": unresolved_only,
            "sorted_by": "hours remaining on the SLA clock, soonest first",
        },
        "complaints": [
            {"complaint_id": c.complaint_id, "consumer_no": c.consumer_no,
             "division": c.division, "channel": c.channel,
             "received": c.received, "category": c.category,
             "priority": c.priority, "department": c.department,
             "sla_status": c.sla_status,
             "hours_remaining": c.hours_remaining,
             "escalation_risk": c.escalation_risk,
             "is_repeat": c.is_repeat, "tags": c.tags,
             "text": c.text}
            for c in shown
        ],
    }


@app.get("/complaint-queue/triage/{complaint_id}", operation_id="getComplaintTriage",
         summary="One complaint classified, with cause, action and clock")
def complaint_triage(complaint_id: str) -> dict:
    """One complaint with everything the receiving team needs.

    `likely_cause` is the value this adds over a routing rule. It tells the
    team what to look at first, and for billing complaints it distinguishes a
    fast meter from catch-up billing after a run of estimates — which are the
    same complaint in the consumer's words and different jobs.
    """
    c = complaints.BY_ID.get(complaint_id.upper())
    if c is None:
        raise HTTPException(404, f"No complaint {complaint_id}.")
    return {
        "complaint_id": c.complaint_id, "consumer_no": c.consumer_no,
        "division": c.division, "channel": c.channel, "received": c.received,
        "text": c.text,
        "classification": {
            "category": c.category, "priority": c.priority,
            "department": c.department,
            "likely_cause": c.likely_cause,
            "recommended_action": c.recommended_action,
            "safety_override": c.safety_override,
        },
        "history": {
            "prior_complaints": c.prior_complaints,
            "prior_closed_without_visit": c.prior_closed_without_visit,
            "is_repeat": c.is_repeat,
        },
        "sla": {
            "window_hours": c.sla_hours,
            "hours_elapsed": c.hours_elapsed,
            "hours_remaining": c.hours_remaining,
            "status": c.sla_status,
            "reassigned_once": c.reassigned_once,
        },
        "escalation_risk": c.escalation_risk,
        "billing_context": {
            "estimated_periods_before_actual": c.estimated_periods_before_actual,
        },
        "tags": c.tags,
        "resolved": c.resolved,
    }


@app.get("/complaint-queue/sla-forecast", operation_id="getSLABreachForecast",
         summary="Complaints that will breach their SLA in the next N hours")
def sla_forecast(within_hours: int = 24, department: str | None = None) -> dict:
    """What is about to breach, while there is still time to prevent it.

    Counting breaches afterwards is a report. This is the same data early
    enough to act on, which is the only form of it that saves a compensation
    payment.
    """
    rows = [
        c for c in complaints.COMPLAINTS
        if not c.resolved and c.sla_status != "BREACHED"
        and 0 < c.hours_remaining <= within_hours
        and (department is None or c.department == department)
    ]
    rows.sort(key=lambda c: c.hours_remaining)
    already = [c for c in complaints.COMPLAINTS
               if not c.resolved and c.sla_status == "BREACHED"
               and (department is None or c.department == department)]
    from collections import Counter
    return {
        "window_hours": within_hours,
        "department": department or "all",
        "will_breach_within_window": len(rows),
        "already_breached": len(already),
        "by_department": dict(Counter(c.department for c in rows).most_common()),
        "by_category": dict(Counter(c.category for c in rows).most_common()),
        "soonest": [
            {"complaint_id": c.complaint_id, "category": c.category,
             "department": c.department, "priority": c.priority,
             "hours_remaining": c.hours_remaining,
             "escalation_risk": c.escalation_risk}
            for c in rows[:15]
        ],
        "note": ("A Standards of Performance breach is a compensation "
                 "liability. These are the ones still preventable."),
    }


@app.get("/complaint-queue/response-facts/{complaint_id}",
         operation_id="getComplaintResponseFacts",
         summary="The verified facts needed to answer one complaint")
def response_facts(complaint_id: str) -> dict:
    """What a reply must be built from, so the reply is not invented.

    Returns facts, not prose. The wording is the agent's job; the figures,
    dates and commitments are not, and a response that states a resolution date
    nobody agreed to is worse than a late reply.
    """
    c = complaints.BY_ID.get(complaint_id.upper())
    if c is None:
        raise HTTPException(404, f"No complaint {complaint_id}.")
    facts = {
        "complaint_id": c.complaint_id,
        "consumer_no": c.consumer_no,
        "received": c.received,
        "category": c.category,
        "what_the_consumer_asked": c.text,
        "established_cause": c.likely_cause,
        "action_being_taken": c.recommended_action,
        "sla_window_hours": c.sla_hours,
        "hours_remaining": c.hours_remaining,
        "prior_complaints_on_this_issue": c.prior_complaints,
    }
    if c.estimated_periods_before_actual >= 3:
        facts["billing_explanation"] = (
            f"{c.estimated_periods_before_actual} periods were billed on "
            f"estimated reads, then an actual read recovered the difference in "
            f"one bill. The meter is not at fault and the total billed is not "
            f"more than the units used.")
    if c.prior_closed_without_visit:
        facts["acknowledge"] = (
            f"{c.prior_closed_without_visit} earlier complaint(s) on this "
            f"issue were closed with no site visit recorded. The reply should "
            f"acknowledge that rather than repeat the offer.")
    facts["do_not_state"] = (
        "Any resolution date not already committed, any cause not established "
        "above, and any assurance about compensation.")
    return facts


@app.get("/complaint-queue/export", operation_id="exportComplaints",
         summary="Write the complaint queue to CSV and return its link")
def complaints_export(sla_status: str | None = None,
                      unresolved_only: bool = True) -> dict:
    """Export the queue. The rows do not come back through this call."""
    exports = Path(__file__).resolve().parent / "_exports"
    exports.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    name = f"complaints-{stamp}.csv"
    path = exports / name
    # Twelve columns for a supervisor working the queue. sla_hours and
    # hours_elapsed are dropped because hours_remaining is what anyone sorts
    # on; getComplaintTriage carries the full clock for one complaint.
    # safety_override and prior_closed_without_visit stay — those are the two
    # facts that change what happens next.
    # likely_cause and recommended_action stay. They are what triage adds over
    # a routing rule — they tell the receiving team what to look at first, and
    # for a billing complaint they separate a fast meter from catch-up billing,
    # which are the same sentence from the consumer and different jobs.
    columns = ["complaint_id", "consumer_no", "division", "received",
               "category", "priority", "department", "likely_cause",
               "recommended_action", "hours_remaining", "sla_status",
               "escalation_risk", "is_repeat", "safety_override",
               "prior_closed_without_visit"]
    rows = 0
    preview: list[dict] = []
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        for c in complaints.COMPLAINTS:
            if unresolved_only and c.resolved:
                continue
            if sla_status and c.sla_status != sla_status:
                continue
            record = {k: getattr(c, k) for k in columns}
            writer.writerow(record)
            rows += 1
            if len(preview) < 5:
                preview.append(record)
    return {
        "rows": rows, "file": name,
        "download_url": f"{PUBLIC_BASE_URL}/discom/exports/{name}",
        "size_kb": round(path.stat().st_size / 1024, 1),
        "columns": columns,
        "filters_applied": {"sla_status": sla_status or "all",
                            "unresolved_only": unresolved_only},
        "preview": preview,
    }


# --- call centre ---
# Mounted at /call-centre, not /calls: the single-call route above is
# /calls/{call_id} and matches any literal path added after it. The
# same mistake was made with /complaints an hour earlier.--------------------------------------------------------
# Use case 7. Twelve thousand calls a month.

@app.get("/call-centre", operation_id="getCallCentreMonth",
         summary="The month's calls: intent, resolution, conduct, unresolved")
def call_month() -> dict:
    """What came in and what happened to it.

    `intent_reframed` counts calls that opened as one thing and were actually
    another — most often a bill query that was a request for time to pay.
    Getting that right is the difference between an explanation nobody wanted
    and an instalment plan that gets the DISCOM paid.
    """
    t = calls.TOTALS
    n = t["calls"]
    return {
        "calls": n,
        "by_intent": t["by_intent"],
        "resolution": t["resolution"],
        "resolution_rate": round(t["resolution"]["YES"] / n * 100, 1),
        "intent_reframed": t["intent_reframed"],
        "intent_reframed_note": (
            "Opened as one intent, actual need was another. Callers lead with "
            "what upset them and reach the need later."),
        "conduct_flags": t["conduct"],
        "conduct_note": (
            "ABUSE_TOWARD_AGENT requires threats or sustained personal abuse, "
            "not a frustrated consumer — the flag can be used to refuse "
            "service. ABUSE_BY_AGENT is looked for as hard; a quality "
            "programme counting only one direction protects the utility from "
            "its customers rather than serving them."),
        "record_discrepancies": t["record_discrepancies"],
        "record_discrepancy_note": (
            "Calls where the agent stated something the ledger contradicts. "
            "Only findable by checking the record, which is why that behaviour "
            "is measured."),
        "commitments_made": t["commitments_made"],
        "unresolved_without_followup": t["unresolved_no_followup"],
    }


@app.get("/call-centre/deflection", operation_id="getDeflectionAnalysis",
         summary="Which calls a voice bot could close, and which it must not")
def deflection() -> dict:
    """The self-service opportunity, and its limit.

    Deflectable means the answer is a fact the systems already hold — a
    balance, a restoration estimate, a bill breakdown. It does not mean the
    caller will accept a machine giving it to them, and it must never include
    a call where the answer is a decision: an instalment request, a meter
    dispute, a theft report. Those need a person with authority.
    """
    t = calls.TOTALS
    n = t["calls"]
    rows = []
    for intent, spec in calls.INTENTS.items():
        count = t["by_intent"][intent]
        rows.append({
            "intent": intent, "calls": count,
            "share_pct": round(count / n * 100, 1),
            "deflectable": spec["deflectable"],
            "what_a_bot_would_answer": spec["answer"],
        })
    rows.sort(key=lambda r: r["calls"], reverse=True)
    deflectable = t["deflectable"]
    return {
        "calls": n,
        "deflectable": deflectable,
        "deflectable_pct": round(deflectable / n * 100, 1),
        "must_reach_a_person": n - deflectable,
        "by_intent": rows,
        "caveat": (
            "A ceiling, not a target. Some callers will refuse a bot, some "
            "questions turn out to be a different question once asked, and a "
            "reframed call — one that opens as a bill query and is really a "
            "request for time to pay — must escape the bot rather than be "
            f"answered by it. {t['intent_reframed']:,} calls this month were "
            "of that kind."),
    }


@app.get("/call-centre/agents", operation_id="getAgentPerformance",
         summary="Agent metrics, raw and adjusted for the calls they received")
def agent_performance(min_calls: int = 100) -> dict:
    """Verifiable behaviours, and resolution against what their mix predicted.

    Two things this refuses to do.

    It does not score tone, pace, accent or politeness. Those are not in the
    data and should not be: a resolution reached rudely is a resolution, and a
    pleasant call that ended with no reference number is not.

    It does not rank on raw resolution rate. Agents do not receive the same
    calls — a payment-arrangement call resolves less often than a tariff query
    whoever takes it — so the raw rate ranks call mix and calls it performance.
    `resolution_vs_expected` is the difference between what they resolved and
    what their own mix predicted, and it is the only figure here worth ranking
    on.

    Agents below `min_calls` are returned separately and unranked. A rate over
    a handful of calls is noise, and presenting it as performance is how a
    quality programme becomes a grievance.
    """
    ranked, thin = [], []
    for agent, m in calls.PER_AGENT.items():
        if not m["calls"]:
            continue
        raw = m["resolved"] / m["calls"]
        expected = m["expected_resolved"] / m["calls"]
        row = {
            "agent_id": agent,
            "calls": m["calls"],
            "resolution_rate_raw": round(raw * 100, 1),
            "expected_from_call_mix": round(expected * 100, 1),
            "resolution_vs_expected": round((raw - expected) * 100, 1),
            "reference_given_pct": round(m["reference_given"] / m["calls"] * 100, 1),
            "identity_verified_pct": round(m["identity_verified"] / m["calls"] * 100, 1),
            "record_checked_pct": round(m["record_checked"] / m["calls"] * 100, 1),
            "outcome_recorded_pct": round(m["outcome_recorded"] / m["calls"] * 100, 1),
            "abuse_by_agent_flags": m["abuse_by_agent"],
            "top_intents": dict(sorted(m["mix"].items(),
                                       key=lambda kv: -kv[1])[:3]),
        }
        (ranked if m["calls"] >= min_calls else thin).append(row)
    ranked.sort(key=lambda r: r["resolution_vs_expected"], reverse=True)
    return {
        "agents": len(calls.PER_AGENT),
        "min_calls_for_ranking": min_calls,
        "ranked": ranked,
        "below_volume_threshold": thin,
        "ranked_by": "resolution_vs_expected — resolution against what their own call mix predicted",
        "warning": (
            "Do not rank on resolution_rate_raw. It ranks call mix and calls "
            "it performance, and it punishes whoever takes the hard calls. Do "
            "not draw a conclusion about any agent from a single call."),
    }


@app.get("/call-centre/list", operation_id="listCallsForReview",
         summary="Calls filtered by intent, resolution, conduct or discrepancy")
def calls_for_review(intent: str | None = None, resolved: str | None = None,
                     conduct_flag: str | None = None,
                     record_discrepancy: bool = False,
                     reframed_only: bool = False,
                     unresolved_no_followup: bool = False,
                     agent_id: str | None = None, limit: int = 20) -> dict:
    """The review queue."""
    rows = [
        c for c in calls.CALLS
        if (intent is None or c.actual_intent == intent)
        and (resolved is None or c.resolved == resolved)
        and (conduct_flag is None or c.conduct_flag == conduct_flag)
        and (not record_discrepancy or c.record_discrepancy)
        and (not reframed_only or c.intent_reframed)
        and (not unresolved_no_followup
             or (c.resolved != "YES" and not c.followed_up))
        and (agent_id is None or c.agent_id == agent_id)
    ]
    shown = rows[: max(1, min(limit, 100))]
    return {
        "matched": len(rows),
        "filters_applied": {
            "intent": intent or "all", "resolved": resolved or "all",
            "conduct_flag": conduct_flag or "all",
            "record_discrepancy": record_discrepancy,
            "reframed_only": reframed_only,
            "unresolved_no_followup": unresolved_no_followup,
            "agent_id": agent_id or "all",
        },
        "calls": [
            {"call_id": c.call_id, "consumer_no": c.consumer_no,
             "agent_id": c.agent_id, "received": c.received,
             "duration_sec": c.duration_sec,
             "stated_intent": c.stated_intent, "actual_intent": c.actual_intent,
             "resolved": c.resolved, "conduct_flag": c.conduct_flag,
             "commitment_made": c.commitment_made,
             "record_discrepancy": c.record_discrepancy,
             "linked_complaint": c.linked_complaint, "tags": c.tags}
            for c in shown
        ],
    }


@app.get("/call-centre/review/{call_id}", operation_id="getCallReview",
         summary="One call: intent, resolution, conduct and what was promised")
def call_review(call_id: str) -> dict:
    """One call reviewed.

    `commitment_made` is the most actionable thing in any transcript — it is
    what the DISCOM undertook to do, and it is routinely made and never
    recorded.
    """
    c = calls.BY_ID.get(call_id.upper())
    if c is None:
        raise HTTPException(404, f"No call {call_id}.")
    return {
        "call_id": c.call_id, "consumer_no": c.consumer_no,
        "agent_id": c.agent_id, "received": c.received,
        "duration_sec": c.duration_sec,
        "intent": {
            "as_stated": c.stated_intent,
            "actual_need": c.actual_intent,
            "reframed": c.intent_reframed,
            "note": ("Callers open with what upset them. A bill query that is "
                     "really a request for time to pay is the common case."),
        },
        "resolution": {
            "outcome": c.resolved,
            "reference_given": c.reference_given,
            "commitment_made": c.commitment_made,
            "followed_up": c.followed_up,
            "note": ("Judged on outcome, not on courtesy. A call ending with "
                     "'I'll look into it' and no reference number is not "
                     "resolved, however pleasant it was."),
        },
        "agent_behaviours": {
            "identity_verified": c.identity_verified,
            "record_checked": c.record_checked,
            "outcome_recorded": c.outcome_recorded,
        },
        "conduct_flag": c.conduct_flag,
        "record_discrepancy": c.record_discrepancy,
        "linked_complaint": c.linked_complaint,
        "tags": c.tags,
    }


@app.get("/call-centre/export", operation_id="exportCallReviews",
         summary="Write the call review results to CSV and return its link")
def calls_export(conduct_flag: str | None = None,
                 unresolved_only: bool = False) -> dict:
    """Export the month. The rows do not come back through this call."""
    exports = Path(__file__).resolve().parent / "_exports"
    exports.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    name = f"call-reviews-{stamp}.csv"
    path = exports / name
    # Eleven columns for a quality reviewer. The four behaviour flags are
    # aggregated per agent by getAgentPerformance, which is where they are
    # actually read; here they would be nineteen columns of mostly TRUE.
    # record_discrepancy stays because it is the finding of the call.
    # reference_given and record_checked stay. Resolution is judged on
    # outcome, and a call ending without a reference number is not resolved
    # however it sounded; record_checked is the behaviour that produces — or
    # fails to produce — the discrepancies in the next column.
    columns = ["call_id", "consumer_no", "agent_id", "received",
               "actual_intent", "intent_reframed", "resolved",
               "reference_given", "record_checked", "commitment_made",
               "conduct_flag", "record_discrepancy", "followed_up"]
    rows = 0
    preview: list[dict] = []
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        for c in calls.CALLS:
            if conduct_flag and c.conduct_flag != conduct_flag:
                continue
            if unresolved_only and c.resolved == "YES":
                continue
            record = {k: getattr(c, k) for k in columns}
            writer.writerow(record)
            rows += 1
            if len(preview) < 5:
                preview.append(record)
    return {
        "rows": rows, "file": name,
        "download_url": f"{PUBLIC_BASE_URL}/discom/exports/{name}",
        "size_kb": round(path.stat().st_size / 1024, 1),
        "columns": columns,
        "filters_applied": {"conduct_flag": conduct_flag or "all",
                            "unresolved_only": unresolved_only},
        "preview": preview,
    }


# --- asset fleet -----------------------------------------------------------
# Use case 8. Mounted at /fleet; /assets/{asset_id} already exists above.

@app.get("/fleet", operation_id="getAssetFleet",
         summary="The asset fleet: risk bands, telemetry coverage, capacity gap")
def asset_fleet() -> dict:
    """The whole fleet, scored.

    `no_telemetry` is the number to read carefully. Those assets have no SCADA
    and no smart-meter feed, so no thermal or loading trend can be computed for
    them at all. Their risk is **unknown**, not low, and a ranking that quietly
    sorts them to the bottom because nothing looks wrong is how the unmonitored
    part of a network becomes invisible.
    """
    t = assets.TOTALS
    needing = t["by_band"]["CRITICAL"] + t["by_band"]["HIGH"]
    return {
        "assets": t["assets"],
        "by_type": t["by_type"],
        "risk_bands": t["by_band"],
        "band_meaning": {
            "CRITICAL": "70-100: inspect within 7 days",
            "HIGH": "45-69: inspect within 30 days",
            "MEDIUM": "22-44: inspect within 90 days",
            "LOW": "0-21: routine cycle",
        },
        "needing_attention": needing,
        "crew_capacity_per_month": t["crew_capacity"],
        "capacity_gap": needing - t["crew_capacity"],
        "telemetry": {
            "instrumented": t["assets"] - t["no_telemetry"],
            "no_telemetry": t["no_telemetry"],
            "note": ("No telemetry means no thermal or loading trend. Risk for "
                     "these is unknown rather than low, and they are scored on "
                     "age, maintenance and failure history alone."),
        },
        "low_risk_high_consequence": t["low_risk_high_consequence"],
        "low_risk_high_consequence_note": (
            "Assets unlikely to fail whose failure would matter a great deal — "
            "a hospital or water works behind them, no alternative feed. They "
            "may warrant attention ahead of higher-risk assets. That is a "
            "ranking decision and must never be made by inflating the risk "
            "band, which would corrupt the risk figure for every other user."),
        "overdue_maintenance": t["overdue_maintenance"],
        "repeat_no_fault_found": t["repeat_no_fault_found"],
        "repeat_no_fault_found_note": (
            "Assets tripped twice or more in 90 days and restored with no "
            "fault found. That is not a clean record — it is the signature of "
            "an intermittent developing fault."),
        "economics": {
            "preventive_visit_cost": assets.PREVENTIVE_COST,
            "emergency_repair_cost": assets.EMERGENCY_REPAIR_COST,
            "ratio": round(assets.EMERGENCY_REPAIR_COST / assets.PREVENTIVE_COST, 1),
        },
    }


@app.get("/fleet/failures", operation_id="getFailureReview",
         summary="Last year's failures, and how many were foreseeable")
def failure_review() -> dict:
    """What actually failed, and whether the signature was there beforehand.

    This is the client's argument with evidence behind it, including the part
    that is not a win: a third of the failures were on assets with no
    telemetry, where nothing could have been seen. That is an instrumentation
    gap, not a modelling one, and no model closes it.
    """
    return assets.FAILURE_REVIEW


@app.get("/fleet/assets", operation_id="listAssetsByRisk",
         summary="Assets ranked by failure risk, with consequence alongside")
def list_assets_by_risk(min_risk: int = 0, band: str | None = None,
                        division: str | None = None,
                        telemetry_only: bool = False,
                        high_consequence_only: bool = False,
                        limit: int = 20) -> dict:
    """The ranked fleet. Risk and consequence are returned side by side and
    never combined into one number here."""
    rows = [
        a for a in assets.RANKED
        if a.failure_risk >= min_risk
        and (band is None or a.risk_band == band)
        and (division is None or a.division == division)
        and (not telemetry_only or a.telemetry)
        and (not high_consequence_only or a.consequence_score >= 70)
    ]
    shown = rows[: max(1, min(limit, 100))]
    return {
        "matched": len(rows),
        "filters_applied": {
            "min_risk": min_risk, "band": band or "all",
            "division": division or "all",
            "telemetry_only": telemetry_only,
            "high_consequence_only": high_consequence_only,
            "ranked_by": "failure_risk — consequence is reported, not ranked on",
        },
        "assets": [
            {"asset_id": a.asset_id, "asset_type": a.asset_type,
             "division": a.division, "subdivision": a.subdivision,
             "rating_kva": a.rating_kva,
             "failure_risk": a.failure_risk, "risk_band": a.risk_band,
             "primary_driver": a.primary_driver,
             "risk_known": a.risk_known,
             "consequence_score": a.consequence_score,
             "consumers_served": a.consumers_served,
             "critical_loads": a.critical_loads,
             "alternative_feed": a.alternative_feed,
             "inspect_within_days": a.inspect_within_days,
             "peak_load_pct": a.peak_load_pct,
             "oil_temp_trend_6m": a.oil_temp_trend_6m,
             "no_fault_found_trips_90d": a.no_fault_found_trips_90d}
            for a in shown
        ],
    }


@app.get("/fleet/assets/{asset_id}", operation_id="getAssetRisk",
         summary="One asset's failure risk, its driver, and the work to do")
def asset_risk(asset_id: str) -> dict:
    """One asset, with the factors that produced the score.

    `primary_driver` is a single named condition rather than "multiple
    factors". A planner triaging fifty of these reads that field first, and a
    report whose driver is a list has not done the work.
    """
    a = assets.BY_ID.get(asset_id.upper())
    if a is None:
        raise HTTPException(
            404, f"No asset {asset_id} in the ranked fleet.")
    work = []
    if "thermal_trend" in a.factors:
        work += ["oil sample for dissolved gas analysis", "thermographic scan"]
    if "phase_imbalance" in a.factors:
        work.append("rebalance phases")
    if "sustained_overload" in a.factors or "high_loading" in a.factors:
        work.append("load transfer or uprating assessment")
    if "repeat_no_fault_found" in a.factors:
        work.append("protection coordination check and cable termination inspection")
    if not work:
        work.append("routine inspection at the next cycle")
    return {
        "asset_id": a.asset_id, "asset_type": a.asset_type,
        "division": a.division, "subdivision": a.subdivision,
        "rating_kva": a.rating_kva, "installed_year": a.installed_year,
        "failure_risk": a.failure_risk, "risk_band": a.risk_band,
        "primary_driver": a.primary_driver,
        "inspect_within_days": a.inspect_within_days,
        "risk_factors": a.factors,
        "risk_known": a.risk_known,
        "telemetry": a.telemetry,
        "telemetry_note": (
            None if a.telemetry else
            "No SCADA or smart-meter feed. No thermal or loading trend exists "
            "for this asset, so this score is built from age, maintenance and "
            "failure history alone. Treat it as unknown, not low."),
        "condition": {
            "peak_load_pct": a.peak_load_pct,
            "load_trend_6m_pts": a.load_trend_6m,
            "oil_temp_c": a.oil_temp_c, "ambient_c": a.ambient_c,
            "oil_temp_trend_6m": a.oil_temp_trend_6m,
            "phase_imbalance_pct": a.phase_imbalance_pct,
            "months_since_maintenance": a.months_since_maintenance,
            "maintenance_cycle_months": a.maintenance_cycle_months,
            "failures_3y": a.failures_3y,
            "trips_90d": a.trips_90d,
            "no_fault_found_trips_90d": a.no_fault_found_trips_90d,
        },
        "consequence": {
            "score": a.consequence_score,
            "consumers_served": a.consumers_served,
            "critical_loads": a.critical_loads,
            "alternative_feed": a.alternative_feed,
            "note": ("Kept separate from risk. Consequence may justify "
                     "attending this asset earlier; it must never be used to "
                     "raise the risk band."),
        },
        "recommended_work": work,
    }


@app.get("/fleet/plan", operation_id="buildMaintenancePlan",
         summary="Select the assets a maintenance crew should attend this month")
def maintenance_plan(capacity: int = 0, division: str | None = None,
                     reserve_for_consequence: int = 40) -> dict:
    """The month's work list, sized to crew capacity.

    Filled in two passes, deliberately. The bulk goes to the highest failure
    risk. A reserve goes to high-consequence assets that did not make the risk
    cut — a hospital or water works with no alternative feed behind an asset
    unlikely to fail. That reserve is a stated ranking decision with a number
    on it, rather than a quiet inflation of those assets' risk band.
    """
    cap = capacity if capacity > 0 else assets.CREW_CAPACITY_PER_MONTH
    if cap > assets.CREW_CAPACITY_PER_MONTH:
        raise HTTPException(
            400,
            f"Crew capacity is {assets.CREW_CAPACITY_PER_MONTH} visits per "
            f"month; {cap} was requested.")
    pool = [a for a in assets.RANKED
            if division is None or a.division == division]
    reserve = max(0, min(reserve_for_consequence, cap // 2))
    by_risk = [a for a in pool][: cap - reserve]
    chosen = {a.asset_id for a in by_risk}
    by_consequence = [
        a for a in pool
        if a.asset_id not in chosen and a.consequence_score >= 70
    ][:reserve]

    selected = by_risk + by_consequence
    from collections import Counter
    return {
        "fleet": assets.TOTALS["assets"],
        "selected": len(selected),
        "capacity_used": f"{len(selected)} of {assets.CREW_CAPACITY_PER_MONTH}",
        "selected_by_risk": len(by_risk),
        "selected_by_consequence_reserve": len(by_consequence),
        "reserve_rationale": (
            "Assets unlikely to fail whose failure would matter a great deal. "
            "Attending them is a ranking decision stated as one, not a risk "
            "score adjusted to force the outcome."),
        "risk_range": (f"{by_risk[-1].failure_risk}-{by_risk[0].failure_risk}"
                       if by_risk else "none"),
        "cost": round(len(selected) * assets.PREVENTIVE_COST, 2),
        "failures_avoided_if_signature_holds": round(
            len(selected) * (assets.FAILURE_REVIEW["with_degradation_signature_beforehand"]
                             / assets.FAILURE_REVIEW["failures"]) * 0.1, 1),
        "emergency_cost_avoided_estimate": round(
            len(selected) * 0.1 * assets.EMERGENCY_REPAIR_COST, 2),
        "estimate_caveat": (
            "The avoided-failure figure assumes a tenth of attended assets "
            "would otherwise have failed within the year. That rate is not "
            "established by this fixture and should be replaced with the "
            "utility's own before anyone quotes it."),
        "driver_mix": dict(Counter(a.primary_driver for a in selected).most_common()),
        "without_telemetry": sum(1 for a in selected if not a.telemetry),
        "sample": [
            {"asset_id": a.asset_id, "failure_risk": a.failure_risk,
             "risk_band": a.risk_band, "primary_driver": a.primary_driver,
             "consequence_score": a.consequence_score,
             "critical_loads": a.critical_loads,
             "inspect_within_days": a.inspect_within_days}
            for a in selected[:10]
        ],
    }


@app.get("/fleet/export", operation_id="exportAssetRiskList",
         summary="Write the ranked asset list to CSV and return its link")
def fleet_export(min_risk: int = 0, band: str | None = None) -> dict:
    """Export the ranked fleet. The rows do not come back through this call."""
    exports = Path(__file__).resolve().parent / "_exports"
    exports.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    name = f"asset-risk-{stamp}.csv"
    path = exports / name
    # Eleven columns for a maintenance planner. The condition series that
    # produced the score — loading, thermal trend, imbalance, trip history —
    # are on getAssetRisk for any single asset, and are not what someone
    # scheduling a month of visits sorts on. risk_known stays: an asset with no
    # telemetry is unknown risk rather than low, and hiding that in a bulk file
    # is how the unmonitored part of a network gets forgotten.
    # Keeps the conditions a planner acts on. oil_temp_trend_6m is the
    # degradation signature the whole use case leads on; no_fault_found_trips
    # is the intermittent-fault signature; months_since_maintenance is the one
    # number that says "overdue". alternative_feed changes how bad an outage
    # here would be. The raw series behind them stay on getAssetRisk.
    columns = ["asset_id", "asset_type", "division", "subdivision",
               "failure_risk", "risk_band", "primary_driver", "risk_known",
               "peak_load_pct", "oil_temp_trend_6m", "months_since_maintenance",
               "no_fault_found_trips_90d", "consequence_score",
               "consumers_served", "alternative_feed", "inspect_within_days"]
    rows = 0
    preview: list[dict] = []
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=[*columns, "critical_loads"])
        writer.writeheader()
        for a in assets.RANKED:
            if a.failure_risk < min_risk:
                continue
            if band and a.risk_band != band:
                continue
            record = {k: getattr(a, k) for k in columns}
            record["critical_loads"] = "; ".join(a.critical_loads)
            writer.writerow(record)
            rows += 1
            if len(preview) < 5:
                preview.append(record)
    return {
        "rows": rows, "file": name,
        "download_url": f"{PUBLIC_BASE_URL}/discom/exports/{name}",
        "size_kb": round(path.stat().st_size / 1024, 1),
        "columns": [*columns, "critical_loads"],
        "filters_applied": {"min_risk": min_risk, "band": band or "all"},
        "note": ("Ranked fleet only — the top of the ranking, not every asset. "
                 "Assets with no telemetry carry risk_known=false."),
        "preview": preview,
    }


# --- demand forecasting ----------------------------------------------------
# Use case 9. Mounted at /forecasting; /feeders/{id}/forecast already exists.

@app.get("/forecasting/hierarchy", operation_id="getForecastHierarchy",
         summary="Forecast accuracy at every level, from feeder to state")
def forecast_hierarchy() -> dict:
    """Accuracy by level, and the three things it shows.

    **Random error cancels on aggregation; bias does not.** Feeders average
    about 7% absolute error and the state comes out near 2%, because a feeder
    that ran high and one that ran low net out on the way up. But the *bias* is
    the same at every level — a systematic under-forecast survives aggregation
    intact, and is invisible in any absolute-error measure.

    **Peak accuracy is worse than average accuracy at every level.** A model
    that is good in ordinary months and poor in the months when power actually
    has to be bought is not a good model for procurement, however well it
    scores overall.

    **The aggregate number belongs to procurement and nobody else.** Load
    management and shedding are decided at feeder and DT level, where the error
    is three times larger. A programme judged on the state figure will be
    reported as a success by the people buying power and as useless by the
    people running the network.
    """
    t = forecasting.TOTALS
    levels = t["levels"]
    return {
        "levels": levels,
        "months_covered": t["months"],
        "what_this_shows": {
            "error_cancels_upward": (
                f"feeder mean absolute error {levels['feeder']['mean_mape_pct']}% "
                f"against state {levels['state']['mean_mape_pct']}% — the same "
                f"forecasts, aggregated"),
            "bias_does_not_cancel": (
                f"bias is {levels['feeder']['mean_bias_pct']}% at feeder level "
                f"and {levels['state']['mean_bias_pct']}% at state level. A "
                f"systematic under-forecast survives aggregation and is "
                f"invisible in absolute-error measures"),
            "peak_is_worse_than_average": (
                f"state absolute error {levels['state']['mean_mape_pct']}% "
                f"overall against {levels['state']['mean_peak_mape_pct']}% in "
                f"peak months — the months the power has to be bought"),
        },
        "by_feeder_kind": t["feeder_kinds"],
        "feeder_kind_note": (
            "Rural agricultural feeders are the least predictable by a wide "
            "margin. Their demand follows the crop calendar and the supply "
            "schedule rather than temperature, so a temperature-driven model "
            "has little to work with."),
        "calendar": {
            "festival_months": t["festival_months"],
            "peak_months": t["peak_months"],
            "irrigation_months": t["irrigation_months"],
        },
    }


@app.get("/forecasting/nodes/{node_id}", operation_id="getNodeForecast",
         summary="One node's forecast against actuals, month by month")
def node_forecast(node_id: str) -> dict:
    """One node at any level, with its monthly record.

    Errors are returned per month rather than as an average, so the shape is
    visible. A model with good average accuracy and bad peak accuracy is a
    different problem from one that scatters, and only the monthly series shows
    which you have.
    """
    n = forecasting.NODES.get(node_id.upper())
    if n is None:
        raise HTTPException(
            404, f"No node {node_id}. Levels: state, circle, division, "
                 f"subdivision, feeder — e.g. ST-1, CR-1, DV-11, SD-111, "
                 f"FD-111-01.")
    series = []
    for m in forecasting.MONTHS:
        f, a = n.forecast_mwh[m], n.actual_mwh[m]
        series.append({
            "month": m, "forecast_mwh": f, "actual_mwh": a,
            "error_pct": round((f - a) / a * 100, 2),
            "peak_month": m in set(forecasting.PEAK_MONTHS),
            "festival_month": m in set(forecasting.FESTIVAL_MONTHS),
        })
    children = [c.node_id for c in forecasting.NODES.values()
                if c.parent == n.node_id]
    return {
        "node_id": n.node_id, "name": n.name, "level": n.level,
        "parent": n.parent, "feeder_kind": n.kind,
        "solar_penetration_pct": n.solar_penetration_pct,
        "accuracy": {
            "mape_pct": n.mape_pct,
            "bias_pct": n.bias_pct,
            "peak_month_mape_pct": n.peak_month_mape_pct,
            "worst_month": n.worst_month,
            "worst_month_error_pct": n.worst_month_error_pct,
        },
        "bias_note": (
            "Negative bias is systematic under-forecasting. It does not cancel "
            "on aggregation and means the procurement position is short in "
            "the same direction every month."),
        "monthly": series,
        "children": children[:30],
        "child_count": len(children),
    }


@app.get("/forecasting/worst", operation_id="listWorstForecastNodes",
         summary="The nodes whose forecasts are worst, where it matters")
def worst_forecast_nodes(level: str = "feeder", metric: str = "mape",
                         kind: str | None = None, limit: int = 20) -> dict:
    """Where the forecasting effort should go.

    `metric` is `mape` for scatter, `bias` for systematic error, or `peak` for
    accuracy in the months power is bought. They identify different nodes and
    imply different fixes — scatter usually means a missing driver, bias
    usually means the model needs retraining, and a peak-only failure means it
    was fitted on ordinary conditions.
    """
    rows = [n for n in forecasting.NODES.values()
            if n.level == level and (kind is None or n.kind == kind)]
    if not rows:
        raise HTTPException(
            404, f"No nodes at level {level}. Use state, circle, division, "
                 f"subdivision or feeder.")
    key = {"mape": lambda n: n.mape_pct,
           "bias": lambda n: abs(n.bias_pct),
           "peak": lambda n: n.peak_month_mape_pct}.get(metric)
    if key is None:
        raise HTTPException(400, "metric must be mape, bias or peak.")
    rows.sort(key=key, reverse=True)
    shown = rows[: max(1, min(limit, 100))]
    return {
        "level": level, "metric": metric, "kind": kind or "all",
        "nodes_considered": len(rows),
        "what_each_metric_implies": {
            "mape": "scatter — usually a driver the model does not have",
            "bias": "systematic — usually needs retraining; does not cancel upward",
            "peak": "fitted on ordinary conditions; worst where it matters most",
        },
        "nodes": [
            {"node_id": n.node_id, "name": n.name, "feeder_kind": n.kind,
             "mape_pct": n.mape_pct, "bias_pct": n.bias_pct,
             "peak_month_mape_pct": n.peak_month_mape_pct,
             "worst_month": n.worst_month,
             "worst_month_error_pct": n.worst_month_error_pct,
             "solar_penetration_pct": n.solar_penetration_pct}
            for n in shown
        ],
    }


@app.get("/forecasting/procurement", operation_id="getProcurementView",
         summary="What the forecast means for buying power, with the margin it justifies")
def procurement_view(node_id: str = "ST-1") -> dict:
    """The procurement position, and the uncertainty it should carry.

    The margin here is derived from this node's own recent bias and peak error
    rather than from a general confidence band. A forecast that has been short
    every month does not need a symmetric margin; it needs to be corrected
    upward and then given a margin.
    """
    n = forecasting.NODES.get(node_id.upper())
    if n is None:
        raise HTTPException(404, f"No node {node_id}.")
    latest = forecasting.MONTHS[-1]
    forecast = n.forecast_mwh[latest]
    # A short position every month is a correction, not a risk band.
    correction = -n.bias_pct / 100
    corrected = forecast * (1 + correction)
    margin_pct = max(n.peak_month_mape_pct, n.mape_pct)
    return {
        "node_id": n.node_id, "name": n.name, "level": n.level,
        "latest_month": latest,
        "forecast_mwh": forecast,
        "recent_bias_pct": n.bias_pct,
        "bias_corrected_mwh": round(corrected, 1),
        "correction_note": (
            "The forecast has been systematically short. Correcting for the "
            "bias comes before adding any margin — a margin on a biased "
            "forecast prices the same error twice on one side and not at all "
            "on the other."),
        "suggested_margin_pct": round(margin_pct, 2),
        "margin_basis": (
            f"the larger of this node's overall error ({n.mape_pct}%) and its "
            f"peak-month error ({n.peak_month_mape_pct}%)"),
        "procurement_band_mwh": {
            "low": round(corrected * (1 - margin_pct / 100), 1),
            "expected": round(corrected, 1),
            "high": round(corrected * (1 + margin_pct / 100), 1),
        },
        "asymmetry_note": (
            "The two errors do not cost the same. Over-procured power is paid "
            "for and wasted; under-procured power is bought at peak rates or "
            "shed. Weight the band accordingly, and say which way you weighted "
            "it."),
        "not_valid_for": (
            "Load management and shedding decisions, which are taken at feeder "
            "and DT level where the error is several times larger. This "
            "confidence belongs to this node and must not be carried down."),
    }


@app.get("/forecasting/export", operation_id="exportForecastAccuracy",
         summary="Write forecast accuracy by node to CSV and return its link")
def forecast_export(level: str = "feeder") -> dict:
    """Export accuracy for every node at a level."""
    exports = Path(__file__).resolve().parent / "_exports"
    exports.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    name = f"forecast-accuracy-{level}-{stamp}.csv"
    path = exports / name
    columns = ["node_id", "name", "level", "parent", "kind",
               "solar_penetration_pct", "mape_pct", "bias_pct",
               "peak_month_mape_pct", "worst_month", "worst_month_error_pct"]
    rows = 0
    preview: list[dict] = []
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        for n in forecasting.NODES.values():
            if n.level != level:
                continue
            record = {k: getattr(n, k) for k in columns}
            writer.writerow(record)
            rows += 1
            if len(preview) < 5:
                preview.append(record)
    return {
        "rows": rows, "file": name,
        "download_url": f"{PUBLIC_BASE_URL}/discom/exports/{name}",
        "size_kb": round(path.stat().st_size / 1024, 1),
        "columns": columns, "level": level, "preview": preview,
    }


# --- consumer outreach -----------------------------------------------------
# Calling the consumer, recording it, and reading the conversation against the
# meter. Every route serves what `generate_outreach_calls.py` produced —
# rendering speech and running Whisper is minutes of CPU and does not belong
# inside a request.


@app.get("/outreach/rules", operation_id="listOutreachRules",
         summary="The targeting rules a calling campaign can run on")
def outreach_rules() -> dict:
    """Which consumers a campaign would call, and the caveat on each.

    Exposed as its own route because the client expects this to change. The
    rule is an argument, not a decision baked into the campaign.
    """
    import discom_outreach as outreach

    return {
        "rules": [{"rule": k, "meaning": v[1]} for k, v in outreach.RULES.items()],
        "default": "meter_test",
        "warning":
            "score_100 and inspect_urgent select accounts that all carry the "
            "bypass indicator. A bypass is physical and takes minutes to "
            "remove, so calling those consumers before an inspection destroys "
            "the evidence the case rests on. The call is built not to mention "
            "it, but a call from the utility about their meter is itself the "
            "warning.",
        "calling_window": outreach.CALLING_WINDOW,
    }


@app.get("/outreach/campaign", operation_id="getOutreachCampaign",
         summary="Summary of a completed calling campaign")
def outreach_campaign(rule: str = "meter_test", limit: int = 10) -> dict:
    """What the campaign found, without the transcripts.

    `diverted_from_inspection` is the number the campaign is worth: calls that
    produced a reason not to send an inspector.
    """
    import discom_outreach as outreach

    try:
        result = outreach.campaign(rule=rule, limit=limit)
    except outreach.CampaignNotGenerated as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return {
        "rule": result["rule"],
        "rule_meaning": result["rule_meaning"],
        "called": result["called"],
        "provider": result["provider"],
        "summary": result["summary"],
        "calls": [
            {
                "call_id": c["call_id"],
                "consumer_no": c["consumer_no"],
                "subdivision": c["subdivision"],
                "risk_score": c["analysis"]["risk_score"],
                "band_before_call": c["analysis"]["recommended_before_call"],
                "status": c["status"],
                "duration_seconds": c["duration_seconds"],
                "disposition": c["analysis"]["disposition"],
                "contradicted": c["analysis"]["contradicted_count"],
                "corroborated": c["analysis"]["corroborated_count"],
            }
            for c in result["calls"] if c.get("analysis")
        ],
    }


@app.get("/outreach/calls/{call_id}", operation_id="getOutreachCall",
         summary="One call: the transcript and the full analysis")
def outreach_call(call_id: str, rule: str = "meter_test",
                  limit: int = 10) -> dict:
    """Everything about one conversation.

    The transcript is what Whisper actually returned, recognition errors and
    all. A review that falls over on a misheard word is worth knowing about
    before it meets a real recording.
    """
    import discom_outreach as outreach

    try:
        result = outreach.campaign(rule=rule, limit=limit)
    except outreach.CampaignNotGenerated as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    for c in result["calls"]:
        if c["call_id"].upper() == call_id.upper():
            out = {k: v for k, v in c.items() if not k.startswith("_")}
            out["listen_url"] = (
                f"{PUBLIC_BASE_URL}/discom/outreach/calls/{c['call_id']}/audio")
            return out
    raise HTTPException(
        status_code=404,
        detail=f"No call {call_id} in campaign {rule}/{limit}. "
               f"Have: {', '.join(c['call_id'] for c in result['calls'])}")


@app.get("/outreach/calls/{call_id}/audio", include_in_schema=False)
def outreach_audio(call_id: str) -> FileResponse:
    """The mixdown, for a person to listen to."""
    import discom_outreach as outreach

    path = outreach.RECORDINGS / f"{call_id}.mp3"
    if not path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"No recording for {call_id}. Generate the campaign with "
                   f"services/generate_outreach_calls.py.")
    return FileResponse(path, media_type="audio/mpeg", filename=path.name)


@app.get("/outreach/export", operation_id="exportOutreachCalls",
         summary="Write the call analyses to CSV and return its link")
def outreach_export(rule: str = "meter_test", limit: int = 10,
                    disposition: str | None = None) -> dict:
    """One row per call, for the officer who has to action them."""
    import discom_outreach as outreach

    try:
        result = outreach.campaign(rule=rule, limit=limit)
    except outreach.CampaignNotGenerated as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    exports = Path(__file__).resolve().parent / "_exports"
    exports.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    name = f"outreach-calls-{stamp}.csv"
    path = exports / name

    # What an officer acts on. The transcript is deliberately not a column —
    # it is paragraphs, it destroys the spreadsheet, and the call_id fetches it.
    columns = ["call_id", "consumer_no", "division", "subdivision", "category",
               "risk_score", "band_before_call", "status", "consent",
               "duration_seconds", "questions_asked", "questions_answered",
               "claims_made", "contradicted", "corroborated",
               "evasion_markers", "vulnerability_flagged",
               "disposition", "why", "what_would_change_it"]
    rows, preview = 0, []
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        for c in result["calls"]:
            a = c.get("analysis")
            if not a or (disposition and a["disposition"] != disposition):
                continue
            record = {
                "call_id": c["call_id"], "consumer_no": c["consumer_no"],
                "division": c["division"], "subdivision": c["subdivision"],
                "category": c["category"], "risk_score": a["risk_score"],
                "band_before_call": a["recommended_before_call"],
                "status": c["status"], "consent": a["consent"],
                "duration_seconds": c["duration_seconds"],
                "questions_asked": a["questions_asked"],
                "questions_answered": a["questions_answered"],
                "claims_made": "; ".join(a["claims_made"]),
                "contradicted": a["contradicted_count"],
                "corroborated": a["corroborated_count"],
                "evasion_markers": "; ".join(a["evasion_markers"]),
                "vulnerability_flagged": a["vulnerability_flagged"],
                "disposition": a["disposition"], "why": a["why"],
                "what_would_change_it": a["what_would_change_it"],
            }
            writer.writerow(record)
            rows += 1
            if len(preview) < 5:
                preview.append(record)

    return {
        "rows": rows, "file": name,
        "download_url": f"{PUBLIC_BASE_URL}/discom/exports/{name}",
        "size_kb": round(path.stat().st_size / 1024, 1),
        "columns": columns,
        "filters_applied": {"rule": rule, "disposition": disposition or "all"},
        "evidential_status":
            "None of these rows is evidence. An automated call, without "
            "caution and not before an authorised officer, cannot support a "
            "§135 prosecution or a §126 assessment. It says where to look.",
        "preview": preview,
    }


@app.get("/outreach/check-claim", operation_id="checkClaimAgainstMeter",
         summary="Test a claim a consumer made against their own meter data")
def outreach_check_claim(consumer_no: str, claim: str) -> dict:
    """Does this consumer's meter support what they said?

    The division of labour that makes the whole analysis trustworthy. Reading a
    transcript and deciding what someone actually claimed — through hedging,
    negation, and a recognition error or two — is what a language model is
    good at. Deciding whether a night/day ratio of 2.6 is consistent with an
    empty house is arithmetic against this consumer's own readings, and a model
    asked to do it will produce a confident answer either way.

    So: the agent names the claim, this returns the check. The keyword pass in
    `getOutreachCall` is a first cut for sorting a bulk export, not the better
    reader, and where the two disagree the agent's reading of the transcript
    is the one to trust.
    """
    import discom_outreach as outreach

    known = sorted({name for name, _ in outreach.CLAIM_PATTERNS})
    if claim not in known:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown claim {claim!r}. Testable claims: {', '.join(known)}")

    book = {c.consumer_no.upper(): c for c in theft._load()[0]}
    c = book.get(consumer_no.strip().upper())
    if c is None:
        raise HTTPException(status_code=404, detail=f"No consumer {consumer_no}")

    checks = outreach.corroborate(c, [claim])
    if not checks:
        return {
            "consumer_no": c.consumer_no,
            "claim": claim,
            "verdict": "UNTESTABLE",
            "against": "no reading bears on it",
            "reasoning":
                "Nothing in this consumer's meter data supports or refutes "
                "that claim. Saying so is the answer — an untestable statement "
                "must not be reported as an unsupported one.",
        }
    out = checks[0].__dict__ | {"consumer_no": c.consumer_no}
    out["readings_it_was_checked_against"] = {
        "consumption_drop_pct": c.consumption_drop_pct,
        "load_factor_ratio": c.load_factor_ratio,
        "night_day_ratio": c.night_day_ratio,
        "tamper_events_12m": c.tamper_events_12m,
        "connected_load_kw": c.connected_load_kw,
        "sanctioned_load_kw": c.sanctioned_load_kw,
    }
    return out


# --- outbound calling: configuration, launch, and the provider webhooks -----
# The queue/release split is the approval gate. Queueing writes call records
# and dials nothing; releasing is the action with an effect in the world, and
# it is a separate call so a person can be the one who makes it.


@app.get("/outreach/config", operation_id="getCallingConfiguration",
         summary="The active telephony configuration and anything blocking it")
def outreach_config_route() -> dict:
    """What provider is configured, whether it can dial, and what is missing.

    `blocking_problems` is the whole list rather than the first failure, so an
    operator setting this up sees everything at once instead of discovering it
    across four attempts.
    """
    import outreach_config as cfgmod
    import outreach_providers as provs

    cfg = cfgmod.load()
    described = cfg.describe()
    adapter = provs.ADAPTERS.get(cfg.provider)
    described["adapter_tested"] = bool(getattr(adapter, "tested", False))
    described["available_providers"] = sorted(provs.ADAPTERS)
    described["note"] = (
        "Provider is chosen by OUTREACH_PROVIDER and needs no code change. "
        "loopback runs the full state machine with no trunk. Until "
        "OUTREACH_ALLOW_LIVE=true, every call is pinned to OUTREACH_TEST_NUMBER "
        "— which is what stops a rule matching thousands of accounts from "
        "auto-dialling real consumers.")
    return described


@app.post("/outreach/campaign/queue", operation_id="queueCallingCampaign",
          summary="Create the call records for a campaign. Dials nothing.")
def outreach_queue(rule: str = "meter_test", limit: int = 10) -> dict:
    """Propose a campaign. Nothing is dialled until it is released."""
    import outreach_runtime as rt

    try:
        return rt.queue_campaign(rule=rule, limit=limit)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/outreach/campaign/release", operation_id="releaseCallingCampaign",
          summary="Start calling the consumers a queued campaign selected")
def outreach_release(rule: str | None = None,
                     max_calls: int | None = None) -> dict:
    """Begin dialling. This is the step with an effect in the world.

    Refuses rather than partially proceeding when the configuration is
    incomplete, and reports every reason at once.
    """
    import outreach_runtime as rt

    result = rt.pump(rule=rule, max_calls=max_calls)
    if result.get("blocked_by"):
        raise HTTPException(status_code=409, detail=result["blocked_by"])
    return result


@app.get("/outreach/live", operation_id="listLiveCalls",
         summary="Every call in the store with its current state")
def outreach_live(rule: str | None = None, status: str | None = None) -> dict:
    """Where each call has got to. Includes queued calls not yet dialled."""
    import outreach_runtime as rt

    calls = rt.all_calls(rule)
    if status:
        calls = [c for c in calls if c.status == status.upper()]
    counts: dict[str, int] = {}
    for c in calls:
        counts[c.status] = counts.get(c.status, 0) + 1
    return {
        "total": len(calls),
        "by_status": counts,
        "calls": [
            {"call_id": c.call_id, "consumer_no": c.consumer_no,
             "rule": c.rule, "status": c.status, "attempts": c.attempts,
             "consent": c.consent, "turns_spoken": len(c.prompts),
             "answers_captured": len(c.answers),
             "provider": c.provider,
             "disposition": (c.analysis or {}).get("disposition"),
             "error": c.error or None}
            for c in calls
        ],
    }


# --- provider webhooks -----------------------------------------------------
# Not tools. These are called by the telephony vendor, not by an agent, and
# putting them in the tool schema would invite a model to answer a phone call.


@app.post("/outreach/voice/answer", include_in_schema=False)
async def voice_answer(call_id: str) -> Response:
    import outreach_runtime as rt

    instruction = rt.on_answer(call_id)
    return Response(content=instruction.body, media_type=instruction.media_type)


@app.post("/outreach/voice/turn", include_in_schema=False)
async def voice_turn(request: Request, call_id: str, turn: int) -> Response:
    import outreach_runtime as rt

    # Vendors post form-encoded; accept JSON too so a curl test is possible.
    try:
        form = await request.form()
        payload = {k: str(v) for k, v in form.items()}
    except Exception:  # noqa: BLE001
        payload = {}
    if not payload:
        try:
            payload = await request.json()
        except Exception:  # noqa: BLE001
            payload = {}

    instruction = rt.on_turn(call_id, turn, payload)
    return Response(content=instruction.body, media_type=instruction.media_type)


@app.post("/outreach/voice/status", include_in_schema=False)
async def voice_status(request: Request, call_id: str) -> dict:
    import outreach_runtime as rt

    try:
        form = await request.form()
        payload = {k: str(v) for k, v in form.items()}
    except Exception:  # noqa: BLE001
        payload = {}
    return rt.on_status(call_id, payload)


@app.get("/outreach/config/verify", operation_id="verifyCallingProvider",
         summary="Check the telephony credentials without placing a call")
def outreach_verify() -> dict:
    """Ask the provider whether it would accept us, before a demo depends on it.

    Catches the things that otherwise surface thirty seconds before a call that
    was supposed to work: a mistyped token, a from-number that belongs to a
    different account, or a trial account that will refuse the number you meant
    to dial because nobody verified it.
    """
    import outreach_config as cfgmod
    import outreach_providers as provs

    cfg = cfgmod.load()
    if cfg.provider == "loopback":
        return {"provider": "loopback", "ok": True,
                "note": "Loopback needs no credentials and dials nothing."}
    problems = cfg.blocking_problems()
    if problems:
        return {"provider": cfg.provider, "ok": False,
                "problem": "configuration incomplete", "blocking_problems": problems}

    provider = provs.build(cfg)
    check = getattr(provider, "verify", None)
    if check is None:
        return {"provider": cfg.provider, "ok": None,
                "note": f"The {cfg.provider} adapter has no credential check. "
                        f"It has also not been run against a live account."}
    return check()


@app.post("/outreach/campaign/poll", operation_id="pollCallingCampaign",
          summary="Check on calls placed without callbacks, and analyse finished ones")
def outreach_poll(rule: str | None = None) -> dict:
    """Ask the provider how the calls went.

    Only the inline mode needs this. The webhook providers are pushed to and
    have already finished by the time anything asks. Safe to call repeatedly.
    """
    import outreach_runtime as rt

    return rt.poll(rule=rule)
