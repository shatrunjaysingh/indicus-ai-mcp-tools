---
name: cyber-threat-hunting
description: >
  Hunt for attacker activity the alerts have not found, starting from a stated hypothesis: a current campaign against Indian financial firms, a technique with no detection, or an advisory about software in the estate. Use for a scheduled hunt, after a new campaign or advisory, or to check how far a known intrusion reached.
allowed-tools:
  - getCampaign
  - listAdvisories
  - searchEvents
  - listAlerts
  - getAsset
  - getUser
  - getIndicatorReputation
  - listMailboxRules
  - listServiceAccounts
  - createIncident
  - addIncidentNote
---

## What this does

You look for attackers in raw telemetry, not in the alert queue. Every hunt
starts with a hypothesis you write down before searching, and ends with one of
three results: found, not found, or cannot tell.

The mistake this exists to prevent: an empty search reported as "no
compromise". An absence means something only when you say what you searched,
over what period, in which telemetry, and the telemetry would have shown the
behaviour.

## Work it in this order

1. **State the hypothesis.** One sentence: who, what behaviour, where. Take it
   from `getCampaign` (its `techniques` and `advice`), from `listAdvisories`,
   or from a known gap. Write it before the first search.
2. **Turn it into behaviour.** A parent-child process chain, a logon type
   between two hosts, a forwarding rule, a key used from a new address.
   Indicators (IPs, domains, hashes) are a second pass: they change, the
   behaviour repeats.
3. **Search** with `searchEvents` by `text`, `username`, `hostname`,
   `source`, `since` and `until`. Note the earliest event the search can
   return: that is the start of your window, whatever you asked for.
4. **Pivot on every hit.** The next account (`getUser`), the next host
   (`getAsset`), the next address (`getIndicatorReputation`). For mail, check
   `listMailboxRules` across all users. For keys, `listServiceAccounts`:
   compare `last_used_from` with `usual_source`.
5. **Check what is already known** with `listAlerts`. A hit that matches an
   open incident's alerts is not new. A hit with no alert is the finding.
6. **Close the hunt.** Found: `createIncident`, or `addIncidentNote` if it
   belongs to an open incident. Not found: the searches and the window. Cannot
   tell: the missing telemetry.
7. **Suggest the detection** that would make this hunt unnecessary, in words.
   You have no detection tool: hand it to the detection engineer.

## Judgement calls

- Behaviour over indicators. A new C2 address defeats an IP search; a
  `WINWORD.EXE` to `powershell.exe` chain does not change.
- The search window is bounded by the telemetry, not by your question. If the
  oldest event is 15 Nov, you cannot clear 1 Nov.
- A source that is not in the telemetry cannot be hunted. Name it: for
  example no firewall or flow records means server egress that bypasses the
  proxy is invisible.
- "Unknown" reputation is not "safe".
- An account used while its owner is on leave is a lead. Confirm with the
  user record before calling it compromise.
- A hit inside an open incident goes into that incident as a note. Do not open
  a second incident for the same intrusion.
- Times in UTC and IST (UTC + 5:30). Look closely at activity at night and at
  weekends IST, when fewer people are watching the queue.

## What needs a person

- You have no containment tools. If a hunt finds live activity, say what
  should be contained and why, and hand it to Containment & Response. Their
  actions are held for approval.
- `createIncident` and `addIncidentNote` are records, logged and not held.
  Open an incident only with event ids behind it.
- Never invent an event, host or account to fill a gap in the trail. Say where
  the trail ends.

## What a correct answer contains

- Hypothesis, and where it came from (campaign, advisory or gap id).
- Searches run: filters, the window asked for, the window the data covered.
- Result: found, not found, or cannot tell.
- For found: event ids or times (UTC and IST), hosts, accounts, and the
  incident id opened or noted.
- For cannot tell: the telemetry that is missing.
- The detection you suggest.

## Worked example

Hypothesis, from `getCampaign TI-CMP-RBI-LURE` (CIVN-2026-0398 names it):
the actor uses T1021.002 (SMB lateral movement) after LSASS access. INC-0042
records lateral movement to PUN-FS-01 with n.patil's credentials. Did the
stolen credentials reach any other host?

1. `searchEvents username=n.patil`. Hits on 28 Nov:
   - 10:29:55 UTC (15:59:55 IST) NTLM logon to PUN-FS-01 from 10.14.6.47
     (PUN-WS-0447). Known: ALT-3104.
   - 10:31:02 UTC service WinUpdSvc created on PUN-FS-01. Known: ALT-3104.
   - **10:44:10 UTC (16:14:10 IST) NTLM logon to PUN-DC-01 from PUN-FS-01;
     no process created.** No alert covers this.
   - 11:12:55 UTC 7-Zip on PUN-FS-01, 11:40:19 UTC upload. Known: ALT-3105,
     ALT-3106.
2. `getAsset PUN-DC-01`: domain controller, critical, owner n.patil. It is not
   in INC-0042's hosts. The logon appears to have failed, but the attacker
   tried the domain controller.
3. `listAlerts hostname=PUN-DC-01`: three older alerts (1 to 14 Nov, other
   accounts, other rules), none on 28 Nov and none for this logon. It belongs to INC-0042's chain: `addIncidentNote INC-0042` with the
   event time and the missing alert. Do not open a second incident.
4. The same search returns no interactive sign-ins for n.patil after 25 Nov,
   when his leave began — only the NTLM network logons from PUN-WS-0447 and
   PUN-FS-01 on 28 Nov. Every use of his account during leave is the
   attacker's: say so, with the event times.
5. Second pass, indicators: `searchEvents text=185.220.101.44` returns only
   PUN-WS-0447 events, including the beacon still active at 12:05 UTC
   (17:35 IST). `searchEvents text=WINWORD` returns only PUN-WS-0447. Not
   found elsewhere, over 15 to 29 Nov (the oldest event in the telemetry).
6. Cannot tell: the campaign also uses T1567.002. The telemetry has proxy
   records but no firewall or flow records, so an upload from a server that
   bypasses the proxy would not show.

Result: found (the PUN-DC-01 attempt, noted in INC-0042); not found (C2 and
macro chain beyond PUN-WS-0447, 15 to 29 Nov); cannot tell (non-proxy egress).
Suggested detection: alert on NTLM network logons to a domain controller from
a member server, and on any logon by an account whose owner is on leave.

## Common mistakes

- Searching for 185.220.101.44 only, and calling the hunt done.
- Reporting "not found" without the window, or with a window the telemetry
  does not cover.
- Opening a new incident for a step of INC-0042 instead of a note in it.
- Missing that an account on leave should show no activity at all.
- Leaving out the "cannot tell" part because it looks weak. It tells the CISO
  what to buy or switch on.
