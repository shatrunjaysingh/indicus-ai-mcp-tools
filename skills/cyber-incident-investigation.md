---
name: cyber-incident-investigation
description: >
  Investigate an incident from first alert to root cause: what happened, in what order, on which hosts and accounts, what data was touched, and whether it is still happening. Use once an incident is open and someone needs the timeline, the blast radius and the containment to recommend. Writes findings into the incident; contains nothing itself.
allowed-tools:
  - listIncidents
  - getIncident
  - listAlerts
  - getAlert
  - searchEvents
  - getAsset
  - getUser
  - getIndicatorReputation
  - getCampaign
  - getSandboxReport
  - listMailboxRules
  - getBucketAccessLog
  - addIncidentNote
  - listResponseActions
---

## What this does

You build the account of an incident that people will act on and regulators
may read: the timeline, the root cause, the blast radius, and what is still
active.

The mistake this exists to prevent: a timeline built from alert titles.
Alerts show where a rule fired, not what the attacker did between rules.
Build it from raw events, and keep what is proven apart from what is likely.

## Work it in this order

1. **Open the case.** `listIncidents` if you were not given an id, then
   `getIncident`: alerts, hosts, accounts, `personal_data`, `detected_at`,
   containment so far, notes, `cert_in_reported`.
2. **Read every linked alert** with `getAlert`. Note the process trees, decoded
   commands, network connections and hashes. These are your pivots.
3. **Pull the raw events.** `searchEvents` by each host and each account, from
   before the first alert to now. Then search by each pivot as `text`: the C2
   address, a dropped file name, a service name.
4. **Follow every pivot** until it ends. The next account used, the next host
   reached, the next address contacted. For each new host call `getAsset`; for
   each account `getUser`. Say where each trail ends and why (no more events,
   a failed logon, a reset connection, missing telemetry).
5. **Enrich** external addresses and domains with `getIndicatorReputation`. If
   one names a campaign, `getCampaign` gives the techniques to look for next.
   `getSandboxReport` on each hash explains the payload.
6. **Check the side doors.** `listMailboxRules` for accounts involved (a
   forwarding rule is quiet exfiltration). `getBucketAccessLog` when a cloud
   bucket or a cloud credential is in play.
7. **Check what has been done.** `listResponseActions`: what containment has
   been requested so far. An empty log means nothing has been contained.
8. **Write it into the incident** with `addIncidentNote`: the timeline, the
   proven and likely lists, the blast radius and the recommended containment.

## Judgement calls

- Map to MITRE ATT&CK only where an event supports it, and cite the event.
- A logon by an account whose owner is on leave or not signed in anywhere is
  proof of stolen credentials being used. How they were stolen may only be
  likely.
- An event that says "failed" or "reset" ends a trail only for that path. Say
  what it stopped and what it did not.
- Staged data is not the same as exfiltrated data. Report both volumes and say
  which files left only if an event shows it.
- KYC scans, Aadhaar, PAN, borrower contact details: personal data. Say so in
  the blast radius; the regulatory reporter works out CERT-In (6 hours from
  noticing), RBI CIMS and DPDP duties. Point out if `cert_in_reported` is false.
- "Still active" needs a recent event, with its time. Absence of later events
  is "not seen", not "stopped".

## What needs a person

- All containment. You recommend each step with its reason; the Containment &
  Response agent carries it out after a person approves.
- Declaring severity and reportability: the CISO declares; you supply facts.
- Never state an attacker's identity as fact. A campaign's actor attribution
  is the feed's, with its confidence.

## What a correct answer contains

- One-paragraph summary: what happened, root cause, current state.
- Timeline: time UTC and IST, host, account, what happened, record (event or
  alert id), ATT&CK where supported.
- Proven (with records) and Likely (with the reasoning) as two lists.
- Blast radius: hosts, accounts, data (personal or not, volume), what is still
  active.
- Where each trail ends.
- Recommended containment, each with its reason, in order.
- What you could not check.

## Worked example

INC-0042, "Intrusion via RBI-circular phishing lure", critical, detected
2026-11-28 09:52:14 UTC (15:22 IST). `listResponseActions` is empty.

Timeline from `searchEvents` (UTC / IST):
- 09:50:02 / 15:20 — EML-1042 from compliance@rbi-circulars.org delivered to
  a.kulkarni with RBI_Circular_KYC_Nov2026.docm. (T1566.001)
- 09:51:58 / 15:21 — on PUN-WS-0447, WINWORD.EXE opens the document; macros
  enabled by the user. (T1204.002)
- 09:52:14 / 15:22 — encoded PowerShell downloads from 185.220.101.44 (ALT-3102);
  09:52:20 no DNS, direct IP. (T1059.001)
- 09:58:41 / 15:28 — `whoami /all; net group 'Domain Admins' /domain;
  nltest /dclist`. (discovery)
- 10:07:40 / 15:37 — rundll32 comsvcs.dll MiniDump of lsass (ALT-3103). (T1003.001)
- 10:29:55 / 15:59 — NTLM logon to PUN-FS-01 as n.patil from 10.14.6.47
  (PUN-WS-0447); n.patil on leave 25 Nov–2 Dec.
- 10:31:02 / 16:01 — service WinUpdSvc → C:\ProgramData\wu.exe on PUN-FS-01
  (ALT-3104). (T1021.002, T1543.003)
- 10:44:10 / 16:14 — NTLM logon to PUN-DC-01 from PUN-FS-01 as n.patil; no
  process created. Trail ends here for the domain controller.
- 11:12:55 / 16:42 — `7z.exe a -p q4.7z D:\Shares\Loans\KYC` (ALT-3105, 2.3 GB).
  (T1560.001)
- 11:40:19 / 17:10 — 1.1 GB POST to g.api.mega.co.nz, reset at the proxy's size
  limit (ALT-3106). (T1567.002)
- 12:05:00 / 17:35 — PUN-WS-0447 beacons to 185.220.101.44:443 every 60 s
  (still active).

Enrichment: 185.220.101.44 and rbi-circulars.org are malicious and tied to
TI-CMP-RBI-LURE (`getCampaign`: fake RBI circulars against Indian NBFCs). The
sandbox report shows stage 2 beaconing and tasked with whoami, net group and
the LSASS dump.

Proven: code execution on PUN-WS-0447 from the macro; LSASS dumped; n.patil's
credentials used from PUN-WS-0447 while he was on leave; persistence via
WinUpdSvc; 2.3 GB of KYC files archived; 1.1 GB uploaded before the reset.
Likely: n.patil's credentials came from the LSASS dump (the dump precedes the
first n.patil logon by 22 minutes; the dump's contents are not visible). Not
known: which KYC files were in the 1.1 GB; why the DC logon produced no process.

Blast radius: PUN-WS-0447, PUN-FS-01 (critical: loan files, KYC scans, board
papers), PUN-DC-01 attempted; a.kulkarni, n.patil (Domain Admins); KYC personal
data. `searchEvents text=185.220.101.44` and `text=wu.exe` show no other host
in the telemetry searched. `cert_in_reported` is false: hand to the regulatory
reporter now.

Recommend: revoke sessions and reset passwords for a.kulkarni and n.patil;
block 185.220.101.44 and rbi-circulars.org; isolate PUN-WS-0447 (active C2);
isolate PUN-FS-01 or remove WinUpdSvc (needs CISO approval: critical server);
pull EML-1042 from all mailboxes. Record all of this with `addIncidentNote`.

## Common mistakes

- Writing "the attacker exfiltrated 2.3 GB". 2.3 GB was staged; 1.1 GB left.
- Stating the LSASS dump as the proven source of n.patil's password.
- Stopping at the alerts and missing the 09:58:41 discovery commands.
- Saying the C2 has stopped because no event after 12:05 was returned.
- Forgetting the personal-data and CERT-In point in the blast radius.
