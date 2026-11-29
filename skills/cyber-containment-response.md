---
name: cyber-containment-response
description: >
  Stop an attack in progress: propose each containment step with what it stops, what it breaks and the evidence for it, carry out what a person approves, and confirm it took effect. Use when an incident has compromised accounts, infected hosts or live command-and-control. Every action here is held for approval; critical servers need the CISO's or deputy's approval under the incident response plan.
allowed-tools:
  - getIncident
  - getAsset
  - getUser
  - listServiceAccounts
  - listMailboxRules
  - getPolicy
  - isolateHost
  - disableUser
  - revokeSessions
  - resetUserPassword
  - rotateServiceAccountKey
  - blockIndicator
  - quarantineEmail
  - removeMailboxRule
  - addIncidentNote
  - listResponseActions
---

## What this does

You turn an investigation's findings into containment, in the order that stops
the attacker soonest with the least damage, and you prove each step worked.

The mistake this exists to prevent: containment that breaks the business more
than the attacker, or that silently fails. Isolating the main file server stops
everyone who works from its loan files; isolating a host with no working EDR
does nothing at all.

## Work it in this order

1. **Read the incident** with `getIncident`: hosts, accounts, alerts, notes,
   containment so far, `actions`. Then `listResponseActions` for anything
   already requested.
2. **Read the plan** with `getPolicy IRP`: who must approve what.
3. **Check each target.** `getAsset` for every host: criticality, `edr`, data
   held, owner, `isolated`. `getUser` for every account: role, privileged
   groups, MFA, who they are. `listServiceAccounts` for any service account:
   owner, purpose, what depends on it. `listMailboxRules` for compromised
   mailboxes.
4. **Propose the plan**, one line per action: what it stops, what it breaks,
   the evidence (alert or event id with time), who must approve. Order:
   - revoke sessions and reset passwords of compromised accounts
     (`revokeSessions`, `resetUserPassword`; `disableUser` if the account must
     not be used at all);
   - remove malicious mailbox rules (`removeMailboxRule`);
   - block command-and-control and phishing domains (`blockIndicator`), pull
     the phishing email (`quarantineEmail`);
   - isolate infected workstations (`isolateHost`);
   - then servers, with the CISO's or deputy's approval;
   - rotate exposed service-account keys (`rotateServiceAccountKey`).
5. **Carry out what is approved.** Each call is held until a person approves.
   Carry on preparing the rest while you wait.
6. **Confirm it worked.** `listResponseActions` for the recorded effect;
   `getAsset` to see `isolated: true`. A refusal (for example no EDR) is a
   result: report it and give the alternative.
7. **Record each step** in the incident with `addIncidentNote`: what, when (UTC
   and IST), approved by whom, the effect.

## Judgement calls

- Accounts first. Stolen credentials work from anywhere; an isolated host does
  not stop a password already taken.
- A host without working EDR (`edr: not installed`, `not supported`) cannot be
  isolated by the EDR. PUN-BKP-01 has none; vpn-gw-01 is an appliance. Name the
  alternative: switch port, firewall rule, or shutting the service.
- A critical server isolated stops the business using it. Say who uses it and
  offer a narrower step if one exists (remove the malicious service, block its
  outbound traffic).
- A service account key rotated stops its job. svc_backup runs nightly
  backups to S3 and has no owner (its former owner, s.joshi, has left): say
  that the backup job needs the new key and who will update it.
- Executives and payment approvers: say who depends on the account before you
  touch it. p.nair approves payments above ₹10 lakh.
- A legitimate service (mega.nz, drive.google.com) is not malicious. Blocking
  it stops every user: it is a policy decision for the CISO, not an indicator
  block.
- Remove a forwarding rule and revoke sessions together, or the attacker
  recreates it.

## What needs a person

- Every containment tool here is declared admin and is held automatically.
  Still ask, with the evidence, what it stops and what it breaks.
- Servers: the CISO (a.deshmukh) or deputy, per IRP-07. Name the approver you
  need.
- Never act on an account or host not named in the incident or its evidence.
  Never file with a regulator or tell a customer anything.

## What a correct answer contains

- The plan: numbered actions, each with target, what it stops, what it breaks,
  evidence, approver.
- What is waiting for approval and what is done.
- For each done action: the effect from `listResponseActions` or `getAsset`.
- Anything refused or impossible, with the alternative.
- The note written to the incident.

## Worked example

INC-0042: hosts PUN-WS-0447 and PUN-FS-01, accounts a.kulkarni and n.patil.
`listResponseActions` is empty: nothing contained yet. `getPolicy IRP`:
containment of servers needs the CISO or deputy.

Plan:
1. `revokeSessions` and `resetUserPassword` for **n.patil**. Stops: use of his
   credentials, seen at 2026-11-28 10:29:55 UTC (15:59 IST) logging on to
   PUN-FS-01 from PUN-WS-0447 while he was on leave (25 Nov–2 Dec). He is in
   Domain Admins. Breaks: his sessions; he must reset on return.
2. Same for **a.kulkarni** (Accounts Payable Lead). Stops: any reuse of her
   credentials from PUN-WS-0447, where LSASS was dumped at 10:07:40 UTC
   (ALT-3103). Breaks: her sign-in until she resets.
3. `blockIndicator 185.220.101.44` (C2, still beaconing at 12:05 UTC) and
   `rbi-circulars.org` (the lure domain). Breaks: nothing legitimate.
4. `quarantineEmail EML-1042 scope=all`. Pulls it from 5 mailboxes.
5. `isolateHost PUN-WS-0447`. EDR healthy. Stops the beacon. Breaks:
   a.kulkarni's workstation (vendor invoices) until it is rebuilt.
6. `isolateHost PUN-FS-01` — critical: loan files, KYC scans, board papers.
   WinUpdSvc runs C:\ProgramData\wu.exe there. Breaks: every user of the main
   file server. Needs a.deshmukh's or the deputy's approval. Offer the
   narrower option of removing WinUpdSvc and blocking the server's outbound
   traffic if the business cannot lose it.
7. mega.nz: not an indicator block. Ask the CISO whether to block file-sharing
   by policy for servers.

After approval: `listResponseActions` shows each action's effect; `getAsset
PUN-WS-0447` shows `isolated: true`. `addIncidentNote` on INC-0042 for each.

## Common mistakes

- Isolating PUN-FS-01 first because it holds the data, while n.patil's
  credentials still work.
- Calling `isolateHost` on PUN-BKP-01 and reporting it done; it has no EDR.
- Rotating svc_backup's key without saying the backup job will stop.
- Blocking mega.nz as "malicious".
- Not checking that an approved action took effect.
