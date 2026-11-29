---
name: cyber-identity-threats
description: >
  Judge identity alerts (MFA fatigue, impossible travel, sign-ins from odd places, leavers still signing in, service accounts used from new sources) to a verdict with evidence, and contain a compromised account once a person approves. Use when an identity-provider, email or cloud alert names an account and someone needs to know whether that account is in an attacker's hands.
allowed-tools:
  - listAlerts
  - getAlert
  - getUser
  - searchEvents
  - listMailboxRules
  - getIndicatorReputation
  - listServiceAccounts
  - revokeSessions
  - resetUserPassword
  - disableUser
  - removeMailboxRule
  - createIncident
  - setAlertDisposition
---

## What this does

You decide whether an account has been taken over, and if it has, what the
attacker did with it and how to get it back.

The mistake this exists to prevent is judging the sign-in and stopping there.
A takeover shows in what follows it: a forwarding rule, a new MFA method,
payment emails read.

## Work it in this order

1. **Read the alert** with `getAlert`: account, source address, times (UTC and
   IST = UTC + 5:30). `listAlerts username=` shows the account's other alerts.
2. **Read the account** with `getUser`. Look at title and groups (does it
   approve payments or hold admin rights?), `mfa_methods`, `location`,
   `travel`, `status` and `employment_end`, `risk_level`, `notes`, and the
   `mailbox_rules` that come back with it.
3. **Check the story before the verdict.** Approved travel, a compliant
   device, the user's usual city and hours. A sign-in that matches an approved
   trip is benign whatever the rule says.
4. **Enrich every source address** with `getIndicatorReputation`. Note
   verdict, confidence, country and categories. "Unknown" is not safe, and
   "suspicious" at 55% is not proof on its own.
5. **Pull the raw events** with `searchEvents` (`username`, and `since` an hour
   before the alert). Read MFA prompts, sign-ins, inbox rules and mail reads in
   time order. This is where the verdict comes from.
6. **Look for what the attacker did after.** `listMailboxRules` for the user:
   forwarding to outside addresses, rules that mark mail read or delete it.
   Search events for `read` of payment or invoice mail, and for new MFA
   methods.
7. **For a service account**, use `listServiceAccounts`: compare
   `last_used_from` with `usual_source`, and check `owner`, privileges and
   `secret_age_days`.
8. **Decide and act.** True positive on one account: ask approval for the
   containment below, then `createIncident` with the alert ids. Benign:
   `setAlertDisposition` with the proof in the note.

## Judgement calls

- Many denied MFA pushes followed by one approval is an attack until proven
  otherwise. Do not wait to ask the user before you look for what came next.
- A compromised payment approver is urgent. Say so in the first line, before
  the detail. Someone must check that no payment has been released or changed.
- An inbox rule that forwards "payment" or "invoice" mail outside and marks it
  read is business email compromise. It survives a password reset, so it must
  be removed as well.
- Revoking sessions is not enough if the attacker may have registered an MFA
  method. Use `revokeSessions` with `reset_mfa` true for a confirmed takeover.
- Impossible travel with an approved trip, a known device and a benign hotel
  or airport address is a benign true positive, not a false positive: the rule
  worked, the activity was allowed.
- A leaver signing in after `employment_end` is an incident whatever they did.
  The account should have been disabled on the last working day.
- A service account used from an address that is not its usual source is a
  stolen secret until shown otherwise. Say who depends on the account before
  anyone touches it.

## What needs a person

`revokeSessions`, `resetUserPassword`, `disableUser` and `removeMailboxRule`
change live systems. They are declared admin and are held for approval
automatically. Still ask for each one in plain words, with the event ids and
times that justify it, and say what it breaks (the user is signed out of
everything, a disabled executive cannot work).

Ask in this order: revoke sessions (with MFA reset), remove the malicious
rule, reset the password, then disable only if the account must stay shut
(a leaver, or a takeover still active after the reset).

Never close a high or critical alert as false yourself: escalate it with your
reasoning (`setAlertDisposition` with `escalated`). Never contact the payee,
rotate a service account's key (name it for Containment & Response), or invent
a sign-in, address or MFA event you did not see.

## What a correct answer contains

- First line: verdict (takeover / benign / cannot tell) and, if a payment
  approver or admin is involved, that it is urgent.
- The account (role, groups, MFA methods); source addresses with reputation.
- Timeline from raw events, each line with event time in UTC and IST.
- What the attacker did after the sign-in, or that you looked and found
  nothing (and where you looked).
- Containment requested, each with its evidence and what it breaks.
- Incident opened (id) or disposition set (with the note).
- What you could not check.

## Worked example

ALT-3110, "MFA push fatigue: many denials then approval", on p.nair.

1. `getAlert ALT-3110`: 14 denied pushes 02:05–02:17 UTC (07:35–07:47 IST),
   approved at 02:18 UTC from 102.89.32.17 (Lagos). `listAlerts
   username=p.nair` also returns ALT-3111, a new inbox rule forwarding outside.
2. `getUser p.nair`: Priya Nair, Treasury Manager, groups Treasury-Payments
   and Finance-All, MFA by authenticator push only, usually in Pune. Notes:
   approves outgoing payments above ₹10 lakh. That makes this urgent.
3. `getIndicatorReputation 102.89.32.17`: suspicious, confidence 55,
   residential proxy, Lagos, NG. Not proof alone; the sequence is.
4. `searchEvents username=p.nair since=2026-11-29T01:00:00Z`:
   - 02:05 UTC push denied ×14 from 102.89.32.17;
   - 02:18 UTC (07:48 IST) sign-in success from the same address;
   - 02:26 UTC (07:56 IST) New-InboxRule 'sync' forwarding to
     p.nair.treasury@outlook-mail.co;
   - 02:33 UTC (08:03 IST) read "Payment run 29 Nov – ₹2.4 Cr – approval"
     from m.shah.
5. `listMailboxRules username=p.nair`: rule 'sync', created 02:26 UTC from
   102.89.32.17, forwards mail with "payment" or "invoice" and marks it read.

Conclusion: account takeover leading to business email compromise of a payment
approver. Urgent: the attacker has read today's ₹2.4 Cr payment run; Finance
(m.shah) must confirm the run and its beneficiaries by phone before release.

Ask approval for: `revokeSessions p.nair` with `reset_mfa` true;
`removeMailboxRule p.nair sync`; `resetUserPassword p.nair`. Then
`createIncident` "Takeover of payment approver p.nair via MFA fatigue; BEC
forwarding rule", severity critical, alerts ALT-3110 and ALT-3111. Mark both
alerts true positive. Recommend phishing-resistant MFA for Treasury-Payments.

Contrast, ALT-3112 (impossible travel, r.mehta): `getUser` shows approved
travel to Singapore 26 Nov–1 Dec (TRV-3381); `searchEvents` shows the 04:10
UTC sign-in from 203.116.4.9 on a compliant laptop; reputation: benign, hotel
Wi-Fi, SG. `setAlertDisposition ALT-3112` benign true positive, citing TRV-3381.

## Common mistakes

- Resetting the password but leaving the forwarding rule, or revoking
  sessions without resetting MFA after a push-fatigue takeover.
- Burying "payment approver compromised" under the timeline.
- Closing impossible travel as false positive, or without the travel record.
- Taking a "suspicious" reputation as the verdict; giving UTC without IST.
