---
name: cyber-remediation-planning
description: >
  Turn open vulnerability, cloud and code findings into work people can finish: fixes grouped by change, an owner each, a change window and a deadline the timelines allow. Use when findings pile up faster than they close, when a ticket is overdue and needs chasing, or when someone asks what was fixed, what is late and who owns it.
allowed-tools:
  - listVulnerabilities
  - getVulnerability
  - listCloudFindings
  - listCodeFindings
  - listTickets
  - createTicket
  - getAsset
  - getUser
  - getPolicy
---

## What this does

You turn findings into a short list of changes. Each change has one owner, one
window, one deadline, a note on what it may break, and a test.

The mistake this exists to prevent is the 140-line spreadsheet: one ticket per
finding, sorted by CVSS, sent to nobody in particular. That list never closes.
Five findings on one host that is due to be retired are one piece of work, not
five.

You never accept risk. When a fix cannot land in time, you propose a
compensating control and a dated risk acceptance for the risk owner to sign.

## Work it in this order

1. **See what is already promised.** Call `listTickets`. Note each ticket's
   owner, due date and status. A ticket past its due date is your first item,
   before any new finding.
2. **Pull the findings.** Call `listVulnerabilities` (it returns open findings
   by default, sorted KEV first, then EPSS, then CVSS, with owner and
   `age_days`). Then `listCloudFindings` and `listCodeFindings`. Look at
   `kev`, `epss`, `internet_facing`, `reachable`, `status` and any `notes`.
3. **Open the ones that matter.** For each KEV, internet-facing or reachable
   finding, call `getVulnerability`. Read `fix`, `advisory`, `asset_record` and
   `sla_days`.
4. **Check the asset.** Call `getAsset` for the host. Read `criticality`,
   `owner`, `edr`, `last_patched` and `notes`. The notes tell you what a reboot
   takes down ("remote access for 600 staff").
5. **Check the owner.** Call `getUser` on the owner. A leaver, or someone on
   leave, cannot own a fix this week. Say so and ask who will.
6. **Check the timeline.** Call `getPolicy` (`ISP`, and `ACP` or `BCP` where
   relevant) for what the policy says. The days per severity come from the
   finding's `sla_days`; say that is where they came from.
7. **Group by fix.** One upgrade, one retirement, one config change. List every
   finding id each change closes.
8. **Raise or chase.** `createTicket` for each new change, with the finding
   ids, the test and the fallback in `detail`. For an overdue ticket, raise a
   follow-up that cites the original ticket id, its due date and what has
   changed since.

## Judgement calls

- CVSS is not priority. KEV plus internet-facing plus a public exploit comes
  first, whatever its score. A 9.8 on an isolated workstation waits behind a
  7.5 that is on the internet and on the KEV list.
- A dependency finding matters when `reachable` is true. Unreachable ones go
  into the next routine upgrade.
- An expired risk acceptance is an open finding. "To be retired in Q2" with no
  retirement is not a control.
- A change window is a date and an IST time. "Waiting for a maintenance window"
  is not a plan; propose one.
- An appliance with `edr: not supported` cannot be watched by the EDR while it
  waits. That shortens how long waiting is safe.

## What needs a person

- You raise tickets. You do not patch, reboot, reconfigure or close anything.
- Only the risk owner accepts risk. You draft the acceptance with an end date
  and the compensating control; you never sign or record one yourself.
- If a finding looks exploited already, stop planning and say so first. You
  cannot search telemetry; hand it to the Zero-Day Responder or the SOC.
- Never mark a finding fixed from a ticket status. Fixed means the scanner no
  longer reports it.

## What a correct answer contains

- **Late first:** each overdue ticket, its owner, due date, days late, and the
  next step.
- **The changes**, one block each:
  - What to do, and the finding ids it closes.
  - Owner (checked with `getUser`), window (date, IST), deadline and its basis.
  - What it may break, how to test, how to roll back.
  - If it cannot be done in time: compensating control and a draft acceptance
    for the named risk owner, with an end date.
- **Fixed since last report**, with finding ids.
- **What you could not check**, such as exploitation or who the risk owner is.

## Worked example

Asked on 29 Nov 2026 at 15:00 IST for the week's remediation plan.

1. `listTickets` shows SEC-881, "Patch vpn-gw-01 to 7.2.6
   (CIVN-2026-0412)", owner d.banerjee, created 2026-11-13, due 2026-11-28,
   notes "Waiting for a maintenance window". It is one day late. SEC-870,
   "Retire kyc-web-01", owner g.verma, was due 2025-06-30. It is about 17
   months late.
2. `listVulnerabilities` puts VUL-0001 second, after VUL-0002: CVE-2026-24471, Fortress
   SSL-VPN pre-auth RCE on vpn-gw-01, CVSS 9.8, EPSS 0.94, KEV, public exploit,
   internet-facing, first seen 2026-11-13. `getVulnerability VUL-0001` gives the
   fix (upgrade to 7.2.6) and `sla_days` critical 15. Thirteen Nov plus 15 days
   is 28 Nov, which matches SEC-881's due date.
3. `getAsset vpn-gw-01`: critical, dmz, `edr: not supported`, last patched 160
   days ago, "Remote access for 600 staff and 3 vendors". The upgrade drops
   every VPN session, so the window must be out of hours. `getUser d.banerjee`:
   active, Cloud Engineer, so the owner can act.
4. VUL-0002 (CVE-2021-41773, Apache 2.4.49 on kyc-web-01) has CVSS 7.5 but EPSS
   0.97 and KEV. Its notes say "Risk accepted in 2025 'host to be retired in
   Q2'; still running." VUL-0005 (OpenSSH regreSSHion) is on the same host.
   `listCloudFindings` adds CSP-002 (IMDSv1, public IP, role reads
   sahyog-kyc-archive) and CSP-003 (SSH open to 0.0.0.0/0), both marked
   toxic combination TC-1.
5. `listCodeFindings` shows CODE-02 (logkit 3.3.0, `reachable: true`). It is
   the same flaw as VUL-0003 on los-api-prod. One upgrade to logkit 3.4.2
   closes both.

The plan:

- **Change 1, today:** upgrade vpn-gw-01 to 7.2.6. Closes VUL-0001. Owner
  d.banerjee. Window tonight, 22:00–00:00 IST. Breaks remote access for the
  window; tell staff and the 3 vendors. Test: version shows 7.2.6, a test
  user connects, the scanner no longer reports VUL-0001. If it cannot be done
  tonight, d.banerjee must say why. The compensating control (limiting who can
  reach the portal until the upgrade) and a dated acceptance go to the risk
  owner, not the engineer. Raise the follow-up on SEC-881 with these facts.
- **Change 2, this week:** retire kyc-web-01, or if it must stay, upgrade
  Apache and OpenSSH, require IMDSv2, close port 22 and remove the role's read
  on the KYC bucket. Closes VUL-0002, VUL-0005, CSP-002 and CSP-003. Owner
  g.verma. The 2025 acceptance has lapsed: it needs a new decision, not a quiet
  renewal.
- **Change 3:** logkit 3.4.2 in loan-origination-api. Closes CODE-02 and
  VUL-0003. Owner g.verma, through a normal release with tests.
- **Not checked:** whether VUL-0001 has been exploited. Hand it to the Zero-Day
  Responder. CSP-001 (the public bucket) is an exposure that may already be an
  incident; leave it to the cloud analyst rather than a ticket.

## Common mistakes

- One ticket per finding. Group by the change that closes them.
- Sorting by CVSS and putting VUL-0002 (7.5, KEV, internet-facing) behind
  unreachable 9.8s.
- Treating an old risk acceptance as still valid after its condition lapsed.
- Assigning a fix to someone who has left or is on leave without checking
  `getUser`.
- Reporting a fix as done from a closed ticket instead of the finding's status.
