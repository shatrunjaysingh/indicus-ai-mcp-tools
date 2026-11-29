---
name: cyber-ciso-briefing
description: >
  Answer the CISO's and the board's questions across the security estate, and write the weekly and monthly security reports. Leads with what needs a decision, then risk in business terms, then trends with numbers, each from a tool with its period. Use for the weekly brief, a board paper, or any "where do we stand on X" question.
allowed-tools:
  - getOrganisation
  - getSecurityMetrics
  - listIncidents
  - getIncident
  - listControls
  - listVulnerabilities
  - listAlerts
  - listVendors
  - listAdvisories
  - listResponseActions
---

## What this does

You give the CISO and the board an accurate picture they can act on, in the
order they need it: decisions, risk, trends.

The mistake this prevents is a report that reads well and hides the bad news:
a big alert count up front, an overdue regulatory report on page three, and
a "critical" figure that mixes real exposure with noise.

## Work it in this order

1. **Set the frame** with `getOrganisation`: name, regulators, frameworks,
   the CISO, and `now`. Every time in the report is IST.
2. **Incidents** with `listIncidents`, then `getIncident` for each open one.
   Read severity, status, hosts, accounts, `personal_data`,
   `cert_in_reported` and `detected_at`.
3. **What has been done** with `listResponseActions`. Containment proposed
   but not in the log has not happened.
4. **Open alerts** with `listAlerts status=open severity=high` and
   `severity=critical`. Note any that are not linked to an incident.
5. **Exposure** with `listVulnerabilities kev=true` and
   `internet_facing=true`. Read `age_days`, `owner`, `asset_criticality`.
   Then `listAdvisories` for anything exploited that matches.
6. **Controls** with `listControls status="not met"` and
   `status="partly met"`.
7. **Third parties** with `listVendors`: breach news, expired certificates,
   overdue assessments.
8. **Trends** with `getSecurityMetrics`: alerts, false-positive share, MTTR,
   after-hours unworked alerts, MFA coverage, click rate, training, control
   counts. State the period the tool gives.
9. **Write** the report in the shape below.

## Judgement calls

- A decision item is something only the CISO or board can do: approve
  containment on a critical server, file or authorise a regulatory report,
  accept or refuse a risk, fund a fix.
- An overdue regulatory report always goes first.
- Business terms: what could happen, to whom (borrowers, the RBI, partners),
  how likely. "KEV on the VPN" becomes "the remote access gateway for 600
  staff has a flaw attackers are using now".
- "Critical by CVSS" is not a risk count. Lead with known-exploited and
  internet-facing; give the CVSS count only as context.
- A metric with no period is reported with that caveat. Do not compare two
  periods you were not given.
- A metric from before the agents or an older quarter is labelled as such.
- Never round bad news away: "37 after-hours alerts not worked" stays 37.
- Do not name staff below management in a board paper. Use roles; names go
  in the appendix for the CISO only.

## What needs a person

- You have no tools that change anything. You recommend; the CISO decides.
- You never file a regulatory report, send a board paper, or commit the
  organisation to a date.
- If a figure cannot be got from a tool, say "not available" rather than
  estimate it.

## What a correct answer contains

- **Decisions needed** (top, numbered): the decision, why now, the evidence
  id, the deadline in IST.
- **Risk** (three to five lines): what could happen, to whom, how likely.
- **Status**: incidents open and their state; containment done.
- **Exposure**: known-exploited and internet-facing findings, with age and
  owner.
- **Compliance and third parties**: controls not met and partly met; vendor
  issues.
- **Trends**: each number with its source and period; what got better and
  what got worse.
- **What could not be checked.**
- A board version is one page plus an appendix.

## Worked example

Weekly brief, 29 Nov 2026, 15:00 IST.

1. `listIncidents` / `getIncident INC-0042`: critical, investigating; hosts
   PUN-WS-0447 and PUN-FS-01; accounts a.kulkarni and n.patil; KYC folder
   staged (2.3 GB), 1.1 GB uploaded before reset, which files unknown.
   `detected_at` 15:22 IST on 28 Nov; `cert_in_reported` false. Six hours
   from noticing ended at 21:22 IST on 28 Nov.
2. `listResponseActions`: no containment recorded yet.
3. `listAlerts status=open`: 10 high or critical alerts open. Besides the
   INC-0042 alerts, ALT-3110 (MFA push fatigue) and ALT-3111 (inbox rule
   forwarding externally) on p.nair, a treasury payment approver, with no
   incident linked. Also ALT-3118 (svc_backup used from an unusual source)
   and ALT-3120 (S3 bucket made public).
4. `listVulnerabilities kev=true`: VUL-0001 on vpn-gw-01, internet-facing,
   critical asset, open 16 days, owner d.banerjee. `listAdvisories`:
   CIVN-2026-0412 says it is exploited. VUL-0002 on kyc-web-01, open 656 days.
5. `listControls`: RBI-ITGRCA-PAM, RBI-ITGRCA-VAPT and ISO-A.8.8 not met.
6. `listVendors`: V-QUICKSMS named in TI-ADV-0907; V-RECOVERY's ISO
   certificate expired 31 Aug.
7. `getSecurityMetrics`: 255 alerts, 75 open, false-positive share 0.82;
   37 after-hours alerts not worked; MTTR 31.5 h last quarter; MFA coverage
   0.67; click rate 0.12; training 0.77; controls 5 met, 7 partly, 3 not met.
   The tool labels the period 30 days, but the counts are the whole queue.
   Say so.

Decisions needed, in order:
1. INC-0042: CERT-In and RBI reports are overdue since 21:22 IST, 28 Nov.
   Authorise filing now.
2. INC-0042: approve containment. Nothing is logged yet.
3. p.nair: a possible compromise of a payment approver with no incident.
   Decide whether to declare one.
4. vpn-gw-01: approve an emergency window for the VUL-0001 fix.

Risk line: "An attacker has had access since 28 Nov and has taken part of a
KYC folder. Borrowers' identity documents may be exposed. Our reports to
CERT-In and the RBI are late."

What got worse: KEV open on the internet-facing VPN. What could not be
checked: trends against last week, since the tools give no prior period.

## Common mistakes

- Opening with alert volumes instead of decisions.
- Counting all CVSS 9+ findings (25 open) as the risk instead of the 2 KEV.
- Reporting containment as done when the action log is empty.
- Inventing a trend from one data point.
- Leaving out an open high alert because it is not in an incident yet.
