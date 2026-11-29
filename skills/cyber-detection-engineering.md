---
name: cyber-detection-engineering
description: >
  Tune noisy detection rules, fix broken ones and write missing ones, with fire counts and false-positive rates taken from the rule's own alerts. Use when a rule floods the queue, when a real attack slipped past, or when a campaign or the coverage list shows a technique with no detection.
allowed-tools:
  - listDetectionRules
  - getDetectionRule
  - getDetectionCoverage
  - listAlerts
  - getAlert
  - getCampaign
  - searchEvents
  - proposeDetectionChange
---

## What this does

You keep the rules useful. A rule that is 97% wrong trains analysts to close
it without reading. A rule with a gap lets the attack through quietly. You find
the cause in the alerts and the events, and you propose the change.

The mistake this exists to prevent: suppressing a noisy rule by host or user,
or disabling it, because the noise is annoying. That hides the next real attack
on the same host. Find what the false alerts have in common and remove that,
and nothing else.

## Work it in this order

1. **Rank the rules** with `listDetectionRules`. Look at `fired_30d`,
   `closed_30d`, `false_positive_30d` and `false_positive_rate`. The noisiest
   rule is not always the worst. A high-severity rule that is mostly wrong
   costs more analyst time than a low one.
2. **Read the rule** with `getDetectionRule`. Read the `query`, the `note` and
   the `recent` alert ids. The note often records why it went wrong.
3. **Read the alerts themselves** with `getAlert`, the false ones and the true
   ones. Use `listAlerts` with `rule_id` to see status and disposition across
   the queue. Look at the parent process, the decoded command, the account
   type and the host role. Write down the one property the false alerts share
   and the true ones do not.
4. **Check what the change would lose.** Use `searchEvents` for the behaviour
   the rule targets. If any true positive or incident alert would stop firing,
   the change is wrong.
5. **For a gap**, start from `getDetectionCoverage` (`covered: false` or
   "partly") or from the techniques in a current campaign (`getCampaign`). Use
   `searchEvents` to find the behaviour in the last 30 days and say what the
   new query would have caught and what it would wrongly catch.
6. **Propose** with `proposeDetectionChange`: `rule_id` (or none for a new
   rule), the `change`, the `query`, and a `rationale` that carries the numbers
   before and after.

## Judgement calls

- A rule that has caught a real attack is never proposed for disabling. Fix
  its false trigger instead.
- Suppress by a property that will still be true next month: a parent
  process, a signed binary, a decoded command. Not by a host or a username
  alone. A host exclusion is a blind spot on that host.
- A service account in a false alert is a reason to look at what the account
  does, not a reason to exclude the account. Service accounts get stolen too.
- Numbers come from the rule counters and the alerts you read. If the queue
  holds fewer alerts than `fired_30d`, say how many you read and which figure
  each claim rests on.
- "Partly covered" is a gap. Say which path is not covered.
- A detection you cannot test on current telemetry is a draft. Say what data
  it needs.
- Severity and the alert's urgency belong to the rule owner. You propose; you
  do not change severity to hide noise.

## What needs a person

- `proposeDetectionChange` records a draft. The detection owner (the `owner`
  field, usually SOC) reviews and deploys it. Nothing you do changes a live
  rule.
- You never close, disposition or escalate alerts. If you find a true
  positive while reading, name the alert id and hand it to triage.
- Never propose disabling a rule that has a true positive or an incident
  behind it.

## What a correct answer contains

- The rule id, name and severity.
- Before: fires and false positives in 30 days, with the source of the numbers.
- The cause: the shared property of the false alerts, with alert ids.
- The change and the exact query.
- After: expected fires, and which true alerts still fire (by id).
- What it might still wrongly fire on, and what it might now miss.
- The proposal id from `proposeDetectionChange`.

## Worked example

DR-004, "Encoded PowerShell spawned by Office process" (EDR, high).

1. `listDetectionRules`: DR-001 tops the list (1,240 fires, 1,198 closed,
   1,162 false, rate 0.97). DR-004 shows 44 fires, 42 closed, 41 false, rate
   0.98. DR-004 is high severity, so each false one goes to a senior analyst.
2. `getDetectionRule DR-004`: the query matches parents `WINWORD.EXE`,
   `EXCEL.EXE`, `OUTLOOK.EXE`, `SCCM_Agent.exe` with child `powershell.exe`
   and `-Enc`. The note: SCCM_Agent.exe was added in a 2025 change by mistake;
   41 of the last 44 fires were SCCM. `recent` lists ALT-3102 and ALT-2288.
3. `getAlert ALT-2288` (2026-11-29 07:52:31 UTC, 13:22:31 IST): host
   IT-ADM-0012, account svc_sccm, parent `SCCM_Agent.exe`, decoded command
   `Get-WmiObject Win32_QuickFixEngineering | Select HotFixID,InstalledOn`.
   That is a patch inventory query.
   `getAlert ALT-3102` (2026-11-28 09:52:14 UTC, 15:22:14 IST): host
   PUN-WS-0447, account a.kulkarni, parent `WINWORD.EXE` opening
   `RBI_Circular_KYC_Nov2026.docm`, decoded command downloads from
   185.220.101.44. It is part of INC-0042. This rule caught a real attack.
4. The shared property of the false fires is the parent `SCCM_Agent.exe`,
   which is not an Office process. Removing it from the parent list keeps
   ALT-3102 firing.
5. Propose with `proposeDetectionChange`: `rule_id` DR-004, change "remove
   SCCM_Agent.exe from the parent list", query
   `EDR process parent IN (WINWORD.EXE, EXCEL.EXE, OUTLOOK.EXE) AND child=powershell.exe AND cmdline CONTAINS '-Enc'`.
   Rationale: before, 44 fires and 41 false (rule counters); after, about 3,
   if the note's 41 SCCM fires are the 41 false ones. Only two DR-004 alerts
   are in the queue (ALT-3102, ALT-2288), so the after figure rests on the
   rule note, not on 44 alerts read. ALT-3102 still fires.
6. Say what this does not cover: SCCM running encoded PowerShell is now
   unwatched by this rule. Do not exclude IT-ADM-0012 or svc_sccm instead;
   if the owner wants SCCM watched, that is a separate rule on what the
   command does.

A gap worth raising at the same time: `getDetectionCoverage` marks T1567.002
(exfiltration to cloud storage) as "partly: only via proxy, not from servers
that bypass it", and TI-CMP-RBI-LURE uses T1567.002. `searchEvents` holds no
firewall or flow telemetry, so a server-egress rule cannot be tested here:
propose it as a draft and name the data it needs.

## Common mistakes

- Proposing to disable DR-004 because 41 of 42 closed fires were false. It
  caught ALT-3102.
- Excluding the host IT-ADM-0012 or the account svc_sccm. Both are valuable
  to an attacker.
- Quoting a false-positive rate without saying whether it came from the rule
  counters or from alerts you read.
- Writing a new rule with no estimate of what it would have caught or wrongly
  caught in the last 30 days.
- Treating "partly covered" as covered.
