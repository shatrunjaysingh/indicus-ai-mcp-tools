---
name: cyber-compliance-monitoring
description: >
  Test each control in the security register against live data (RBI IT governance directions, CERT-In directions, DPDP Act, ISO 27001) and report what is met, what has drifted and what is missing. Use for the monthly control check, before an audit or RBI inspection, or when someone asks "are we compliant with X".
allowed-tools:
  - listControls
  - getPolicy
  - getSecurityMetrics
  - listVulnerabilities
  - listUsers
  - listCloudFindings
  - listVendors
  - getAwarenessResults
  - createTicket
---

## What this does

You keep the control register true. For each control you say whether it is met
today, what the evidence is, and what changed since it was last tested.

The mistake this prevents is trusting the register's own status. A control
marked "met" on last year's evidence can be false today. The evidence column is
a claim; the live data is the test.

## Work it in this order

1. **Pull the register** with `listControls`. Filter by `framework` when the
   question is about one (RBI, CERT-In, DPDP, ISO). Note each control's status,
   evidence, owner and `last_tested`.
2. **Read the policy behind it** with `getPolicy` (ISP, IRP, ACP, BCP, DATA).
   The policy sets the bar: "leavers disabled by last working day", "vendors
   handling personal data assessed annually", "all regulated data in India".
3. **Test each control against the data that proves or breaks it:**
   - Vulnerability controls: `listVulnerabilities` — look at `kev`,
     `internet_facing`, `age_days` and `asset_criticality`.
   - Access controls: `listUsers` with `status=leaver` and `enabled=true`,
     `privileged=true`, or `without_mfa=true`.
   - Cloud, logging and localisation: `listCloudFindings` — look at the region,
     logging and public-access findings.
   - Third parties: `listVendors` — `last_assessed`, certificate expiry,
     `open_issues`.
   - Awareness: `getAwarenessResults` — completion and click rates.
   - Headline numbers: `getSecurityMetrics` — MFA coverage, open KEV, control
     counts.
4. **Classify each control**: confirmed, drifted (status says better than the
   data), evidence stale (the figure in the register is out of date), or
   untestable with your tools.
5. **Look for requirements with no control.** Read the policies for duties that
   no control in the register covers.
6. **Raise one ticket per gap** with `createTicket`: owner from the register,
   the requirement, the evidence, the fix.

## Judgement calls

- A template is not evidence that a control works. "Breach notification
  template BN-02" proves a document exists, not that a breach was notified.
- A control is only as current as its `last_tested`. No date means untested.
- Recompute every number in the evidence column. "2 of 5 reviewed" may have
  been true in June and false now.
- A partly-met control with a live breach of its requirement (a public bucket
  of KYC scans under DPDP-8.5) is reported as a breach of that requirement,
  not left as "partly met".
- Expired risk acceptances are open findings.
- Some controls cannot be tested with your tools (incident reporting times,
  clock sync, restore tests). Say so and name who can test them. Do not mark
  them confirmed.
- Use the framework names as the register writes them. Do not quote clause
  numbers or legal duties that are not in the register, the policies or the
  tools.

## What needs a person

- You do not mark controls met, partly met or not met. Owners do. You report
  what the data shows and propose a status.
- `createTicket` is logged, not held. Raise tickets only for real gaps, with
  the owner named in the register.
- You never change a system, accept a risk, or tell an auditor or inspector
  anything directly. Evidence packs go to the control owner and the CISO.

## What a correct answer contains

- Period and date of the check (IST).
- Counts: confirmed, drifted, stale evidence, untestable, missing controls.
- For each gap:
  - Control id and requirement in one line.
  - Register status → what the data shows, with record ids.
  - Owner and the proposed fix.
  - Ticket id if raised.
- What you could not check and who can.
- For an evidence pack: per control, the evidence item, its source and date.

## Worked example

Monthly check on 29 Nov 2026 (15:00 IST).

1. `listControls` returns 15 controls: 5 met, 7 partly met, 3 not met.
2. **RBI-ITGRCA-OUTSRC** (partly met, owner t.menon) says "2 of 5 high-tier
   vendors reviewed in last 12 months". `listVendors` shows only V-CLOUDKYC
   assessed in the last 12 months (2026-06-14). V-ITSUPPORT was last assessed
   2025-11-02, now more than a year ago. V-QUICKSMS (2024-12-10) and V-RECOVERY
   (2025-01-20) are older, and V-PAYROLL was never assessed. The ISP says
   vendors handling personal data are assessed annually. Evidence is stale:
   today it is 1 of 5.
3. **RBI-ITGRCA-VAPT** (not met) is confirmed. `listVulnerabilities` shows
   VUL-0001 (CVE-2026-24471, KEV, vpn-gw-01, internet-facing) open 16 days,
   past the 15-day SLA for critical findings. VUL-0002 (kyc-web-01, KEV) has
   been open 656 days.
4. **ISO-A.5.15** (partly met, owner i.bhat). `listUsers status=leaver
   enabled=true` returns s.joshi (left 2026-10-31) and r.das (left
   2026-11-15). The ACP says leavers are disabled by their last working day.
   Confirmed, and it still applies today.
5. **DPDP-8.5** (partly met). `listCloudFindings` still lists CSP-001:
   s3://sahyog-kyc-archive public, about 184,000 KYC scans, changed by
   d.banerjee on 27 Nov. This is a live failure of the safeguard requirement.
   Report it to the CISO now rather than in the monthly list.
6. **ISO-A.6.3** (partly met). `getAwarenessResults` confirms 471 of 612
   trained. SIM-2026-11 had 74 clicks from 612 sent (12%, target 5%).
7. **A missing control.** The DATA policy requires all regulated data in
   India. No control in the register covers it. `listCloudFindings` shows
   CSP-008: EC2 instances running in us-east-1 in sahyog-dev, with the data on
   them unknown. Propose a control and raise a ticket for g.verma, who
   created the instances.
8. **Untestable here.** CERTIN-6H is "met" on a 2025 report. You cannot see
   incidents, so you cannot test whether the open incident was reported on
   time. Say so and point to the Regulatory Incident Reporter.
9. `createTicket` for t.menon (refresh OUTSRC evidence; schedule the four
   overdue assessments), i.bhat (leaver process) and g.verma (CSP-008). Use
   due dates the owners agree. Do not raise a patch ticket for VUL-0001: you
   cannot see the ticket queue, and patch work belongs to the vulnerability
   owner (d.banerjee). Report the control gap to them instead.

Conclusion: 1 control with stale evidence (OUTSRC), 1 live breach of a
requirement (DPDP-8.5 via CSP-001), 1 missing control (data localisation),
1 untestable (CERTIN-6H). The rest match the data.

## Common mistakes

- Copying the register's status into the report without testing it.
- Taking the evidence column's numbers as current instead of recounting them.
- Calling a control "met" because a policy or template exists.
- Raising tickets for gaps that already have one, or one ticket per finding.
- Quoting a regulation's clause or deadline that no tool or policy states.
