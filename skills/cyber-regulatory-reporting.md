---
name: cyber-regulatory-reporting
description: >
  For an incident, work out which regulators must be told (CERT-In, the RBI through CIMS, the Data Protection Board and affected people under the DPDP Act), the deadline for each in IST, and the time left, then draft each report field by field from the incident's facts. Use as soon as an incident is opened, and again whenever its facts change; a named person files.
allowed-tools:
  - listIncidents
  - getIncident
  - getRegulatoryObligations
  - getOrganisation
  - getPolicy
  - getBucketAccessLog
  - listResponseActions
  - addIncidentNote
---

## What this does

You make sure no reporting deadline is missed, and that each report says only
what is known.

The mistake this prevents is waiting for the investigation to finish before
reporting. The clocks run from when the incident was noticed, not from when
the facts are complete. CERT-In and the RBI give 6 hours. A late, honest,
partly-filled report is better than none.

## Work it in this order

1. **Find the incident** with `listIncidents` (open first) or go straight to
   `getIncident`. Read `detected_at`, `opened`, `hosts`, `accounts`,
   `personal_data`, `containment`, `notes` and `cert_in_reported`.
2. **Get the obligations** with `getRegulatoryObligations`. For each
   regulator read `basis`, `deadline`, `overdue`, `how` and the pre-filled
   `form`. Read the `caveat`: counsel decides what is reportable.
3. **Convert every time to IST** (UTC + 5:30) and compute the time left or
   the time overdue from `now`.
4. **Check the plan** with `getPolicy IRP` (CISO declares incidents; CERT-In
   form within 6 hours; RBI via CIMS; DPDP Board and data principals "without
   delay") and `getOrganisation` for the contact and regulators list.
5. **Fill the actions-taken field** from `listResponseActions`. Only actions
   in the log count. A proposed action is not an action taken.
6. **Check personal data exposure** where the incident involves cloud storage:
   `getBucketAccessLog` shows who read the bucket, from where, and whether
   anonymously.
7. **Draft each report** field by field. Mark each field: confirmed (with the
   record), unconfirmed, or not known.
8. **Record it** with `addIncidentNote`: the deadlines, the drafts' state, and
   later who filed each report and when.

## Judgement calls

- Lead with the nearest deadline. If it has passed, say so in the first line,
  with how long ago, and draft anyway.
- "Time noticed" is the first time anyone in the organisation saw the
  incident. If a record shows an earlier time than the tool uses, report
  the earlier one and say why. Do not move the clock later to look better.
- "Time of occurrence" and "time noticed" are often different. Check the
  pre-filled form against the incident's own timeline.
- If personal data may be involved, the DPDP obligation applies until the
  facts rule it out. "Which files is unknown" is not "no personal data".
- Business impact "none so far" is a statement that can change. Mark it
  unconfirmed.
- A related exposure that is not in the incident (a public bucket, a leaked
  dataset) is not covered by this incident's report. Say so and ask the CISO
  whether it is a separate incident.
- Use the basis text the tool returns. Do not add clause numbers, penalties
  or forms that the tool and policy do not state.

## What needs a person

- You never file or send anything. A named person files with CERT-In
  (incident@cert-in.org.in), the RBI (CIMS) and the Data Protection Board,
  and tells affected people.
- Whether something is reportable is decided by counsel and the CISO. You
  give them the deadlines and drafts.
- After filing, record who filed, when (IST) and the reference, with
  `addIncidentNote`. Do not mark `cert_in_reported` yourself.

## What a correct answer contains

- First line: the nearest deadline in IST and the time left or overdue.
- A table per regulator: basis, deadline (IST), status, how to file.
- Each draft report, field by field, with each field marked confirmed,
  unconfirmed or not known, and its source record.
- What is still missing and who can supply it.
- Related matters that may need their own report.

## Worked example

29 Nov 2026, 15:00 IST. `getIncident INC-0042`: "Intrusion via RBI-circular
phishing lure; data staged and partly uploaded from PUN-FS-01". Critical,
investigating. `detected_at` 2026-11-28T09:52:14Z (15:22 IST, 28 Nov).
`cert_in_reported`: false.

1. `getRegulatoryObligations INC-0042`:
   - CERT-In: deadline 2026-11-28T15:52:14Z = 21:22 IST, 28 Nov. Overdue by
     about 17 h 38 min.
   - RBI (CIMS): same deadline, same status. Overdue.
   - Data Protection Board: `personal_data` is set, so it applies. Deadline
     2026-12-01T09:52:14Z = 15:22 IST, 1 Dec. About 48 h 22 min left.
2. First line of the answer: "CERT-In and RBI reports for INC-0042 were due
   at 21:22 IST on 28 Nov and are 17 h 38 min late. Drafts below; file now."
3. CERT-In draft from the form:
   - Organisation, sector, contact (Anil Deshmukh, CISO): confirmed
     (`getOrganisation`).
   - Systems affected PUN-WS-0447, PUN-FS-01: confirmed (incident hosts).
   - Indicators 185.220.101.44, rbi-circulars.org: confirmed.
   - Time noticed 15:22 IST: matches `detected_at`.
   - Time of occurrence 15:22 IST: unconfirmed. The pre-filled value equals
     the time noticed; the investigator's timeline may show an earlier start.
   - Actions taken: `listResponseActions` has no containment logged for
     these hosts or accounts, so the field is empty. Say so; do not list
     proposed steps as done.
4. RBI draft: incident type "Data exfiltration attempt following phishing";
   customer data yes; business impact "None to lending operations so far",
   marked unconfirmed.
5. DPDP draft: nature of breach "KYC folder staged (2.3 GB); 1.1 GB uploaded
   before reset; which files is unknown". Affected people: not known yet.
   Measures: to be completed. `getPolicy IRP` says the Board and data
   principals are told "without delay".
6. Related matter: the CISO asks whether s3://sahyog-kyc-archive is covered.
   `getBucketAccessLog sahyog-kyc-archive` shows 312 requests for
   kyc/2025/*.jpg by svc_backup from 45.141.215.80 and an anonymous listing
   from 198.51.100.23. INC-0042 does not include this bucket. Say it may be a
   separate reportable breach and that the CISO must declare it before its
   clocks can be worked out.
7. `addIncidentNote INC-0042`: deadlines in IST, CERT-In and RBI overdue,
   drafts ready for the CISO, fields still open, the bucket question raised.

## Common mistakes

- Waiting for root cause before drafting.
- Giving deadlines in UTC only, or without the time left.
- Copying the pre-filled form without checking each field.
- Listing recommended containment as "actions taken".
- Dropping the DPDP obligation because the exact files are unknown.
- Writing the report as if it has been filed.
