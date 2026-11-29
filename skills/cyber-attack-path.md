---
name: cyber-attack-path
description: >
  Chain internet exposures, vulnerabilities, cloud misconfigurations, weak identities and detection gaps into the paths an attacker would take to the crown jewels, and name the one fix that breaks each path. Use for red-team thinking on paper: before a board or audit review, after a new critical finding, or when someone asks "how would they get to the loan book?".
allowed-tools:
  - listExternalAssets
  - listVulnerabilities
  - listCloudFindings
  - getAttackPath
  - listServiceAccounts
  - listUsers
  - getAsset
  - getDetectionCoverage
  - createTicket
---

## What this does

You join separate findings into the routes an attacker would actually walk:
from the internet, through a weakness, to an identity, to the data or the
system that matters. The crown jewels at Sahyog Finance are the loan book, KYC
data, payment approvals and the domain controller.

The mistake this exists to prevent is reasoning from a list. Five "high"
findings look like five tickets. Chained, they may be one open road to 184,000
KYC records. And the reverse: a "critical" with no route to anything valuable
can wait.

You never exploit, scan or test anything. You work from records.

## Work it in this order

1. **Find the entry points.** Call `listExternalAssets`. Note each
   internet-facing name, IP, open port and `risk`, especially unknown assets.
2. **Find the weaknesses on them.** Call `listVulnerabilities` with
   `internet_facing=true`, then with `kev=true`. Note `kev`, `epss`,
   `exploit_public` and `reachable`.
3. **Read each host.** Call `getAsset` on each entry host and each target. Read
   `segment`, `edr`, `data`, `criticality` and `notes`. A host with no
   working EDR is a step nobody sees.
4. **Find the cloud routes.** Call `listCloudFindings`. For each
   `toxic_combination` id, call `getAttackPath` for the routes and the data at
   the end.
5. **Find the identities that widen a foothold.** Call `listUsers` with
   `privileged=true`, and with `without_mfa=true`. Call
   `listServiceAccounts`. Look for admin rights a role does not need, push-only
   or no MFA, old secrets, no owner, and `last_used_from` differing from
   `usual_source`.
6. **Find where you would be blind.** Call `getDetectionCoverage`. Map each
   step to a technique. A technique marked `false` or "partly", or not in the
   list at all, means that step may go unseen.
7. **Write each path, rank it, and raise the fix.** `createTicket` for the
   one change that breaks each path, owned by the asset's owner.

## Judgement calls

- Every step needs a record behind it. If a step depends on something you
  cannot see (firewall rules from the DMZ, what a role can reach), mark it
  "assumed" and say what would confirm it.
- Likelihood: KEV, public exploit, high EPSS, no authentication needed and
  internet exposure each raise it. A path with no exploit needed (a public
  bucket) is the most likely of all.
- Damage: what sits at the end. Personal data of borrowers, payment approval
  and domain admin are the top tier.
- The one fix is the cheapest change that breaks the path for every attacker,
  usually the first step. Name a second fix where the first may slip.
- If a record shows a step already used (a key used from an outside address),
  it is not a path any more. Say so first and hand it to the SOC.
- CVSS alone does not rank paths. Reachability does.
- A technique missing from the coverage list is unknown coverage, not covered.

## What needs a person

- You never exploit, scan, probe, log in or run any test. Proving a path needs
  a signed, scoped authorisation from the CISO and a person running the test.
  For each path, describe that test: target, method, window, stop conditions.
- You raise tickets. You do not change systems, accounts or rules.
- You cannot see the ticket queue. Name the finding ids in each ticket so the
  owner can merge it with any existing ticket.

## What a correct answer contains

- **Anything already happening**, first, with its record.
- **Paths, ranked.** For each one:
  - Steps, each with its record id.
  - Detected or not at each step, from the coverage list.
  - Likelihood and damage, one line each.
  - The one fix that breaks it, and its owner.
  - The authorised test that would prove it.
- **Assumptions and what you could not check.**

## Worked example

Asked on 29 Nov 2026 how an attacker would reach KYC data or the domain
controller.

**Already happening.** `listServiceAccounts`: svc_backup has no owner (former
owner s.joshi), AWS AdministratorAccess and Backup Operators, no MFA, a key 412
days old. Its `last_used_from` is 45.141.215.80, not its usual 10.20.1.15
(PUN-BKP-01). `listCloudFindings` repeats this as CSP-004. That is a key in use
from outside the network: tell the SOC now, before any ranking.

**Path 1: public KYC bucket (most likely).**
`getAttackPath TC-1` gives two routes to s3://sahyog-kyc-archive, which holds
Aadhaar and PAN images of about 184,000 borrowers.
- Route a: the internet reaches the bucket directly. CSP-001 shows Block
  Public Access off since 2026-11-27T12:00:00Z (17:30 IST). No exploit is
  needed.
- Route b: the internet reaches kyc.sahyogfinance.in (13.233.88.41, ports 22,
  80 and 443). From there, VUL-0002 (Apache 2.4.49, KEV, EPSS 0.97) and
  CSP-002 (IMDSv1) give the instance role, which reads the bucket.
- Detection: `getDetectionCoverage` lists nothing for reading cloud storage
  from outside, and T1567.002 is only "partly" covered via the proxy.
- One fix: turn Block Public Access back on (route a). Retiring kyc-web-01
  breaks route b.
- Test: an authorised tester, from outside, requests one known object
  anonymously after the fix. Expect access denied.

**Path 2: VPN appliance to the domain controller (most damaging).**
- vpn.sahyogfinance.in (103.21.58.10) runs Fortress SSL-VPN 7.2.4. VUL-0001
  is a pre-auth RCE: KEV, EPSS 0.94, public exploit, open since 2026-11-13.
- `getAsset vpn-gw-01`: dmz, `edr: not supported`, remote access for 600
  staff and 3 vendors. A foothold there is not seen by the EDR.
- Assumed: the appliance can reach the server segment. The records do not show
  the firewall rules.
- `listUsers privileged=true`: n.patil is in Domain Admins with push MFA only.
  The notes say the role needs Endpoint-Admins only.
- Target: PUN-DC-01 (critical). Coverage: T1098 (new MFA method) and T1136
  (new local admin) are not covered, so persistence after the takeover may go
  unseen.
- One fix: upgrade vpn-gw-01 to 7.2.6. Second fix: remove n.patil from Domain
  Admins.
- Test: under a signed scope, an authorised tester confirms the appliance
  version from the admin console and, in an agreed window, checks what the
  appliance can reach on the server segment. No exploitation.

Tickets: Block Public Access on the bucket (d.banerjee), retire kyc-web-01
(g.verma), upgrade vpn-gw-01 (d.banerjee), and the Domain Admins change
(n.patil's manager), each naming its finding ids.

## Common mistakes

- Listing findings by severity and calling it an attack path.
- Asserting a step with no record ("the VPN can reach the DC") instead of
  marking it assumed.
- Ranking a path while one of its steps is already in use.
- Treating a technique missing from the coverage list as covered.
- Proposing to "quickly verify" with a scan or a login. You never test.
