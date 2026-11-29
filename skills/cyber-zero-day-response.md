---
name: cyber-zero-day-response
description: >
  When a newly exploited vulnerability is announced, answer within the hour: are we exposed, have we been hit, and what to do before the patch. Use when CERT-In, a vendor or a feed reports active exploitation of software that may be in the estate.
allowed-tools:
  - listAdvisories
  - listAssets
  - listVulnerabilities
  - listExternalAssets
  - getAsset
  - searchEvents
  - listTickets
  - proposeDetectionChange
  - createTicket
  - blockIndicator
  - createIncident
---

## What this does

You run the first hour after an exploited vulnerability lands. Three answers,
in this order: exposed or not, hit or not (or cannot tell), and what to do now.
You keep a status the CISO can forward.

The mistake this exists to prevent: waiting for the patch, or for proof of
compromise, before acting. An exploited flaw on an internet-facing system with
no telemetry is an open question, and an open question is handled as an
incident.

## Work it in this order

1. **Read the advisory** with `listAdvisories`: `cves`, `affected` (product
   and version range), `exploited`, `action`, and any indicators.
2. **Find affected assets by version.** `listAssets` (read `os`; filter by
   `internet_facing`), then `listExternalAssets` (the `tech` field shows what
   an outsider sees, including assets not in the inventory). Internet-facing
   first.
3. **Confirm with the scanner** with `listVulnerabilities` (filter `kev`,
   `internet_facing`). `first_seen` tells you how long the asset has been
   exposed since the scanner knew.
4. **Read each affected asset** with `getAsset`: owner, criticality, EDR
   state, last patched, what depends on it.
5. **Look for exploitation** with `searchEvents` by `hostname`, by `source`
   and by `text` for the product and its address, `since` before the
   advisory. Write down the oldest event the search returns: that is how far
   back you can see.
6. **Decide on an incident.** If exploitation is seen, or likely and cannot
   be ruled out, `createIncident` now.
7. **Mitigate before the patch.** Restrict access, a firewall or WAF rule,
   disable the affected feature. Block indicators only when the advisory or
   your events give them (`blockIndicator`, held for approval).
8. **Propose a detection** with `proposeDetectionChange`.
9. **Raise the patch ticket** with `createTicket`, due in days — after
   `listTickets` shows there is none already (else escalate that one).
10. **Write the status.**

## Judgement calls

- Match the version against the affected range exactly. Out of range is not
  exposed; say so and stop.
- `listExternalAssets` can show the product on an address the inventory does
  not know. Treat it as affected until shown otherwise.
- A network appliance has no EDR (`edr: not supported`). No EDR events does
  not mean no activity. Its own logs may not reach the SIEM.
- If the telemetry starts after the advisory, you cannot say "not hit". Say
  "cannot tell" and name what to collect.
- Pre-auth RCE, exploited, internet-facing, unpatched past the advisory date:
  exploitation is likely enough to open an incident.
- Never invent an indicator to block. An advisory without indicators means
  mitigation by access, not by blocklist.
- Do not mix stories. A leaver's VPN session is a real problem, but it is not
  evidence of exploitation.
- Check `listTickets` before raising one: if a patch ticket exists (SEC-881
  for vpn-gw-01), escalate it with the new facts rather than raising a second.
- Reporting to CERT-In or RBI is the CISO's decision under the incident
  plan. Flag the question in the status; do not state a deadline as owed.

## What needs a person

- `blockIndicator` is containment: declared admin and held for approval
  automatically. Ask anyway, with the indicator, its source and what it might
  break.
- Interim mitigations on a critical appliance (closing a port, a firewall
  rule) are for the owner and the CISO. You propose them with what they stop
  and what they break.
- `createIncident`, `createTicket` and `proposeDetectionChange` are records:
  logged, not held.
- Never take an appliance offline or block a legitimate service yourself.

## What a correct answer contains

- **Exposed**: assets, versions, internet-facing or not, owner; or "not
  exposed" with the evidence.
- **Hit**: found / not found (with the window) / cannot tell (with the
  missing logs).
- **Now**: incident id; mitigations proposed, with what each stops and
  breaks; indicators blocked or "none given".
- **Detection** proposal id; **patch ticket** id and due date.
- **Status for the CISO**: five lines, time-stamped in IST.

## Worked example

CIVN-2026-0412 (CERT-In, 12 Nov): Fortress SSL-VPN 7.0.0–7.2.5,
CVE-2026-24471, `exploited: true`. Action: upgrade to 7.2.6 or later; reset
credentials of VPN users if exposed. No indicators given.

1. `listAssets`: vpn-gw-01 runs Fortress SSL-VPN 7.2.4, in range. Network
   appliance, critical, internet-facing, DMZ, 103.21.58.10, owner
   d.banerjee, EDR "not supported", last patched 160 days ago.
2. `listExternalAssets`: vpn.sahyogfinance.in, 103.21.58.10, ports 443 and
   10443, risk "version affected by CVE-2026-24471 (KEV)". No other Fortress
   address seen from outside.
3. `listVulnerabilities kev=true internet_facing=true`: VUL-0001, CVSS 9.8,
   EPSS 0.94, pre-auth RCE, first seen 13 Nov, open. Exposed for 16 days.
4. `getAsset vpn-gw-01`: remote access for 600 staff and 3 vendors. Taking
   it down stops remote work.
5. `searchEvents hostname=vpn-gw-01`: nothing. `searchEvents source=VPN`:
   one event, s.joshi's 52-minute session from 49.36.12.88 on 15 Nov,
   15:20 UTC (20:50 IST). That is the leaver problem, not exploitation. The
   oldest event in the telemetry is 15 Nov, after the advisory. Result:
   **cannot tell**. The appliance's own logs are the evidence; they must be
   collected before they roll over.
6. `createIncident`, severity high: "Possible exploitation of CVE-2026-24471
   on vpn-gw-01: exposed 16 days, no appliance telemetry".
7. Mitigations to propose to d.banerjee and the CISO: limit who can reach
   the portal while the upgrade is scheduled; ask whether 10443 needs to be
   public; reset VPN users' credentials, as the advisory says. No
   `blockIndicator`: the advisory gives none.
8. `proposeDetectionChange` (new rule): send vpn-gw-01 logs to the SIEM and
   alert on new administrator sessions and configuration changes. Say it
   cannot be tested on current data.
9. `createTicket`: "Upgrade vpn-gw-01 to Fortress SSL-VPN 7.2.6
   (CVE-2026-24471, CIVN-2026-0412, VUL-0001)", owner d.banerjee, due
   within two days; detail notes it covers the same fix as any existing
   patch ticket.

Status (29 Nov, 15:00 IST): Exposed: yes, vpn-gw-01, 7.2.4. Hit: cannot tell,
no appliance logs in the SIEM. Incident opened. Mitigations proposed,
awaiting owner and CISO. Patch ticket due in two days.

## Common mistakes

- Reporting "no evidence of compromise" from an empty EDR search on an
  appliance with no EDR.
- Waiting for the maintenance window instead of opening an incident.
- Blocking an address because it appears in a different story.
- Reading s.joshi's VPN session as the exploit.
- A patch ticket due in weeks.
- Leaving out the version check and treating every Fortress device as
  affected, or none.
