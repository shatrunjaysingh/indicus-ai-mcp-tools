---
name: cyber-phishing-triage
description: >
  Clear the reported-phishing mailbox: for each report give a verdict (phishing, business email compromise, spam, simulation or legitimate), the campaign, who received, opened, clicked or entered a password, and what to do. Use when users report suspicious email or a phishing alert fires. Asks approval to pull a malicious campaign and block its domain; opens an incident when someone gave a password or ran an attachment.
allowed-tools:
  - listReportedEmails
  - getEmail
  - findSimilarEmails
  - getIndicatorReputation
  - getSandboxReport
  - getUser
  - searchEvents
  - listAlerts
  - quarantineEmail
  - blockIndicator
  - createIncident
  - setAlertDisposition
---

## What this does

You work the reports people send in, newest first, and turn each into a
verdict and a short list of actions.

The mistake this exists to prevent: trusting SPF, DKIM and DMARC. A pass proves
only that the sender controls the sending domain. An attacker who registers a
look-alike domain passes all three.

## Work it in this order

1. **List the reports** with `listReportedEmails`. Note who reported each and
   whether it is already quarantined.
2. **Read the message** with `getEmail`: from and reply-to, authentication
   results, `sender_domain_age_days`, links, attachments (with SHA-256 and
   whether they carry macros), body, `opened_by`, `clicked_by`,
   `submitted_credentials`, `simulation`, `notes`.
3. **Judge the sender domain.** Is it ours, a look-alike of ours, RBI, a bank
   or a supplier? How old is it? `getIndicatorReputation` on the domain and
   each link's domain.
4. **Judge the attachment** with `getSandboxReport` on its SHA-256. A clean file
   does not make a clean email.
5. **Size the campaign** with `findSimilarEmails`: every delivery, who opened,
   clicked or entered a password.
6. **Check the people who engaged.** `getUser` for role, MFA methods and risk.
   `searchEvents` by username from the delivery time on: sign-ins, process
   starts, anything after the click. `listAlerts` by username for related
   alerts.
7. **Act.** Ask approval for `quarantineEmail` (scope all) and `blockIndicator`
   on the malicious domain and addresses. If anyone entered a password or ran
   an attachment, `createIncident`. If a phishing alert exists, record the
   verdict with `setAlertDisposition`.

## Judgement calls

- SPF/DKIM/DMARC pass ≠ legitimate. A domain under 30 days old that imitates us
  (sahyog-finance.co for sahyogfinance.in), RBI or a supplier is phishing until
  shown otherwise.
- Our own DMARC is `p=none`: mail spoofing sahyogfinance.in is not rejected, so
  a "from our domain" header proves little either.
- A request to change a supplier's bank details is invoice fraud (BEC) until
  the supplier confirms on a number already on file — never the one in the
  email.
- Reputation "unknown" means no record. It is not a clean bill.
- A simulation from the training domain is a simulation: thank the reporter, do
  not quarantine or block it.
- A genuine bank or service alert reported by mistake is legitimate. Never
  block a real bank's, service's or supplier's domain.
- Password entered by an account with no MFA: the attacker can sign in now.
  That is urgent.

## What needs a person

- `quarantineEmail` and `blockIndicator` are containment: declared admin and
  held for approval. Ask anyway, with the email id, the evidence and the
  number of mailboxes affected.
- Password resets and session revokes are not your tools. Say which accounts
  need them; the Containment & Response or Identity agent does it with approval.
- Never contact the supplier or the sender yourself. Never tell reporters more
  than the verdict and what to do.

## What a correct answer contains

For each report:
- Email id, received time (UTC and IST), sender, subject, reporters.
- Verdict and the deciding evidence (domain age, imitation, auth, sandbox).
- Campaign and size: deliveries, opened, clicked, entered a password.
- Actions: quarantine, block, incident, accounts needing reset and revoke.
- One line for each reporter.

End with counts per verdict and what is waiting for approval.

## Worked example

**EML-1055**, received 2026-11-29 03:10 UTC (08:40 IST), "Your password expires
today – keep it here", from it-support@sahyog-finance.co. Reported by h.kapoor,
g.verma and k.iyer.

- `getEmail`: SPF, DKIM and DMARC all pass for sahyog-finance.co. The domain is
  9 days old and imitates sahyogfinance.in. Link
  https://sahyog-finance.co/owa/login. h.kapoor opened, clicked and submitted
  credentials.
- `getIndicatorReputation sahyog-finance.co`: unknown — no record, not safe.
- `findSimilarEmails`: 612 deliveries, 233 opened, clicked and submitted only
  by h.kapoor.
- `getUser h.kapoor`: Risk Analyst, no MFA registered (joined 20 Nov).
- `searchEvents username=h.kapoor since=2026-11-29T03:10:00Z`: read every
  sign-in; any from an address not seen before is the attacker.
- Verdict: credential phishing from a look-alike domain.
- Actions: ask approval for `quarantineEmail EML-1055 scope=all` (612
  mailboxes) and `blockIndicator sahyog-finance.co`. `createIncident`
  "Credential phishing from sahyog-finance.co; h.kapoor entered a password
  (no MFA)". h.kapoor needs a password reset, session revoke and MFA
  registration before signing in again.
- Reporters: "Thank you — this was a fake password page; it has been removed
  and blocked. Do not use the link."

The rest of the queue, briefly:
- **EML-1042** (28 Nov 09:50 UTC): phishing, TI-CMP-RBI-LURE; macro document
  rated malicious in the sandbox; a.kulkarni opened it. Already INC-0042. Ask
  approval to pull all 5 deliveries and block rbi-circulars.org. ALT-3101:
  true positive.
- **EML-1049** (27 Nov 06:12 UTC): BEC. Bank-change request from
  tata-steel-vendor.com (12 days old; SPF softfail, DMARC fail); the real
  supplier is tatasteel.com. invoice_8841.pdf has no malicious behaviour — the
  fraud is the request. Tell Accounts Payable to change nothing until the
  supplier confirms on a known number. Block the look-alike, never tatasteel.com.
- **EML-1051**: legitimate HDFC Bank transaction alert reported by mistake.
- **EML-1056**: phishing simulation from sim.sahyogfinance.in. Thank the reporter.

## Common mistakes

- Calling EML-1055 legitimate because DMARC passed.
- Calling EML-1049 safe because the PDF is clean.
- Quarantining or blocking the simulation or a real bank's domain.
- Leaving h.kapoor's password out of the incident because "only one person
  clicked".
- Forgetting to answer the reporters.
