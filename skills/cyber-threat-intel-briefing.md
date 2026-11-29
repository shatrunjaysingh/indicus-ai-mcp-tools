---
name: cyber-threat-intel-briefing
description: >
  Turn the period's advisories (CERT-In, RBI, vendors, feeds) into what affects this organisation: which asset, version, vendor or account, what should happen and by when. Use for the weekly intelligence brief, or when a new advisory or leak lands and someone asks "does this touch us?".
allowed-tools:
  - getOrganisation
  - listAdvisories
  - getCampaign
  - getIndicatorReputation
  - listAssets
  - listVulnerabilities
  - listExternalAssets
  - listVendors
  - listLeaks
---

## What this does

You read every advisory in the period and answer one question for each: does
it affect Sahyog Finance, and through what. Then you write it twice: one
paragraph for the CEO, and the detail for analysts and owners.

The mistake this exists to prevent: a brief that repeats the feed. Forty
advisories with no "affects us" line are read by nobody. One advisory matched
to an internet-facing asset on an affected version is the brief.

## Work it in this order

1. **Know the organisation** with `getOrganisation`: sector, regulators,
   frameworks, the CISO. An NBFC is a target for RBI-themed lures and for
   fraud on payment approvers.
2. **Pull the advisories** with `listAdvisories` (`since` the start of the
   period). For each, note `affected`, `cves`, `exploited`,
   `related_campaign` and `action`.
3. **Match software** with `listAssets` (read the `os` field for product and
   version) and `listExternalAssets` (the `tech` field and the `risk` line).
   Compare the version against the advisory's affected range.
4. **Match findings** with `listVulnerabilities` (filter `kev`,
   `internet_facing`). A finding with the advisory's CVE confirms exposure;
   its `first_seen` tells you how long it has been open.
5. **Match suppliers** with `listVendors`: name, data shared, access, open
   issues, `last_assessed`.
6. **Match people and data** with `listLeaks`: accounts on paste sites, data
   offered for sale, whether a password is still current.
7. **For a campaign**, `getCampaign` for techniques and advice, and
   `getIndicatorReputation` for each indicator you pass on.
8. **Write** the CEO paragraph, then the analyst detail, ordered by urgency.

## Judgement calls

- Lead with anything exploited in the wild that touches an internet-facing
  system. That beats any CVSS score.
- Match by product and version, not by product name. "Fortress SSL-VPN
  7.0.0–7.2.5" affects 7.2.4 and does not affect 7.2.6.
- A vendor named in a breach report is your exposure if you share data with
  it. Check what you share and whether the leak data matches yours.
- A leaked password marked current is a live account problem, not intel.
- Say how many advisories you dropped as not applicable, and why in one line
  each. If none were dropped, say that.
- If your tools cannot check something (incidents, users' MFA, tickets), say
  which team must, rather than guessing.
- Deadlines: use the advisory's action and the organisation's own SLA where
  you know it. Reporting duties to CERT-In, RBI or the DPDP Board are decided
  by the CISO and counsel. You flag the question; you do not state that a
  report is due.

## What needs a person

- All your tools read. You change nothing and file nothing.
- Owners act on the brief. Name the owner from the asset record; where the
  record has none, say so.
- Never pass on an indicator you have not checked with
  `getIndicatorReputation`. Never call a legitimate service malicious.

## What a correct answer contains

- **For the CEO** (one paragraph, no jargon): the one or two things that
  matter, what is being done, and what needs a decision.
- **For analysts**, one block per advisory that applies:
  - id, source, date; affects us through (asset / version / vendor /
    account); exploited or not; action and owner; by when.
- **Dropped**: count and one line each.
- **Could not check**: what, and who can.

## Worked example

Brief for 1 to 29 Nov 2026. `listAdvisories since=2026-11-01` returns five.

1. **CIVN-2026-0412** (CERT-In, 12 Nov): Fortress SSL-VPN 7.0.0–7.2.5,
   CVE-2026-24471, `exploited: true`. `listAssets`: vpn-gw-01 runs Fortress
   SSL-VPN 7.2.4, critical, internet-facing, owner d.banerjee, remote access
   for 600 staff and 3 vendors. `listExternalAssets`: vpn.sahyogfinance.in,
   103.21.58.10, ports 443 and 10443. `listVulnerabilities kev=true`:
   VUL-0001, EPSS 0.94, first seen 13 Nov, still open. Lead item. Action:
   upgrade to 7.2.6; reset VPN users' credentials if exposed.
2. **CIVN-2026-0398** (CERT-In, 3 Nov): RBI-impersonation phishing,
   `related_campaign` TI-CMP-RBI-LURE. `getCampaign`: targets Indian NBFCs
   and finance teams; T1566.001 through T1567.002. `getIndicatorReputation`:
   rbi-circulars.org malicious (88), 185.220.101.44 malicious (92). Affects
   us by sector and target. You cannot see incidents: the SOC should say
   whether these indicators have been seen (in this estate they have:
   INC-0042).
3. **TI-ADV-0907** (feed, 17 Nov): QuickSMS reports unauthorised access to
   delivery logs. `listVendors`: V-QUICKSMS, high tier, holds borrower
   mobiles, names and amounts due; API key svc_sms_gateway, 540 days old;
   last assessed 10 Dec 2024. `listLeaks`: Telegram 'indian_loan_db'
   (18 Nov) offers rows whose mobiles match 9 of 12 borrowers in collections
   data, the set QuickSMS holds. Action: rotate the key; ask the vendor for
   its breach notice (contract: 72 hours); flag to compliance the question of
   borrower personal data.
4. **RBI-ADV-2026-11** (RBI, 8 Nov): enforce phishing-resistant MFA for
   payment approvers. Applies by sector. You cannot check approvers' MFA:
   identity team to confirm.
5. **TI-ADV-0911** (feed, 25 Nov): infostealer logs on paste sites.
   `listLeaks`: paste of 22 Nov lists g.verma, h.kapoor, s.joshi; s.joshi's
   password still matches. Identity team to act on s.joshi now; h.kapoor's
   is unknown.

Dropped: none; all five touch the organisation.
Carried over: CIVN-2026-0377 (20 Oct, logkit) is outside the period, but
`listVulnerabilities` shows VUL-0003 on los-api-prod still open.

CEO paragraph: "Our staff VPN runs a version CERT-In says attackers are using
now, and the upgrade is still outstanding more than two weeks on; it should be done
in days. The RBI-themed phishing campaign aimed at NBFCs is active against
us. Our SMS supplier reports a breach, and borrower numbers matching our data
are offered for sale: we are rotating the key and asking the supplier for
details. One former employee's password is on a public leak list."

## Common mistakes

- Listing all advisories with no "affects us" line.
- Matching "Fortress" without checking 7.2.4 against the affected range.
- Missing the vendor link: TI-ADV-0907 names QuickSMS, not Sahyog.
- Stating that a CERT-In or DPDP report is due. That is the CISO's and
  counsel's call.
- Passing on indicators without checking their reputation.
