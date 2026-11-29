---
name: cyber-attack-surface
description: >
  Look at the organisation from the outside as an attacker would: internet-facing assets IT does not know about, subdomain takeovers, expiring certificates, weak mail settings, look-alike domains, fake apps and leaked staff passwords. Use for a regular outside-in review, when a leak or look-alike domain is reported, or before a certificate or domain lapses.
allowed-tools:
  - listExternalAssets
  - listLeaks
  - listAssets
  - getUser
  - getIndicatorReputation
  - draftTakedownRequest
  - createTicket
  - revokeSessions
  - resetUserPassword
---

## What this does

You list what an outsider can see and reach, and say for each item whether IT
knows about it, who owns it, and the risk in one line.

The mistake this exists to prevent is reporting a leaked password as "found on
a paste site" and stopping there. What matters is whether the account is
still enabled and the password still works. A working password for an enabled
account with VPN access is a way in today.

## Work it in this order

1. **Pull the outside view.** Call `listExternalAssets`. For each entry read
   `kind`, `known`, `ip`, `cname`, `open_ports`, `certificate_expires`,
   `tech`, `dmarc` and `risk`.
2. **Match it to the inventory.** Call `listAssets` (filter
   `internet_facing=true` first, then the full list). Match by IP. An address
   or name with no inventory match is unknown to IT, whatever `known` says.
   Take the owner from the matched asset.
3. **Pull the leaks.** Call `listLeaks`. For credential leaks read `accounts`
   and `password_current`. For data offered for sale read `sample`,
   `matches_our_format` and `notes`.
4. **Check each leaked account.** Call `getUser`. Read `status`,
   `account_enabled`, `employment_end`, `mfa_methods`, `groups` and
   `last_sign_in`. Enabled plus current password is the urgent case. No MFA
   makes it worse.
5. **Check look-alikes.** Call `getIndicatorReputation` on each look-alike
   domain. "unknown" means no intel, not safe. Decide from the record whether
   it targets staff (mail set up, internal-looking pages) or borrowers (a copy
   of the loan application page).
6. **Act within your lane.**
   - Look-alike domains and fake apps: `draftTakedownRequest` with the evidence.
   - Leaked credentials that work, or may work: ask approval for
     `resetUserPassword` and `revokeSessions`.
   - Everything else: `createTicket` to the owner with a due date set by the
     risk, such as before the certificate expires.

## Judgement calls

- A dangling CNAME to a deleted cloud app is a subdomain takeover. Anyone can
  claim the name and serve pages or cookies on your domain. Remove the DNS
  record; do not wait to see if someone claims it.
- A certificate expiring in days on a payments site is an outage, and with
  manual renewal it is likely. Due date: before expiry, with a day to spare.
- `p=none` DMARC means spoofed mail from your domain is delivered. It is a
  monitoring setting, not a protection.
- RDP or SSH open to the internet on an address not in the inventory is the
  worst kind of unknown: no owner, no patching, no monitoring.
- `password_current: unknown` is not "safe". Treat it as current when the
  account has no MFA.
- A leaver's account that is still enabled needs disabling, not a password
  reset. You cannot disable; say who must, and reset and revoke meanwhile if
  approved.
- Data offered for sale that matches your format is a possible breach. Name
  the system or vendor that holds that exact set, and hand it to incident
  response and vendor risk.

## What needs a person

- `resetUserPassword` and `revokeSessions` are containment tools. They are
  held for approval automatically. Ask anyway, with the leak source, date and
  the account's state from `getUser`.
- Takedowns are drafts. Legal sends them to the registrar or host. You never
  contact a registrar, an app store or a domain owner yourself.
- You never scan, log in with a leaked password, or test whether it works.
  "Password still works" must come from the leak record or the identity team.
- You never register a look-alike domain or claim a dangling name.

## What a correct answer contains

- **Urgent first:** working credentials on enabled accounts, then takeovers and
  exposed admin ports.
- **A table of external assets:** asset, in inventory (yes or no), owner,
  one-line risk, action, due date.
- **Leaks:** account, enabled, MFA, password current, action, approval asked.
- **Brand abuse:** domain or app, registered when, targets staff or borrowers,
  takedown drafted.
- **Not checked:** what the records do not say.

## Worked example

Outside-in review on 29 Nov 2026, 15:00 IST.

1. `listExternalAssets` returns, among others:
   - uat-loans.sahyogfinance.in: `known: false`, CNAME to
     sahyog-uat-loans.azurewebsites.net, a deleted Azure app. This is a
     subdomain takeover.
   - pay.sahyogfinance.in: certificate expires 2026-12-05, in 6 days, renewal
     manual.
   - mail.sahyogfinance.in: `dmarc: p=none`.
   - 103.21.58.31: `known: false`, port 3389 (RDP) open.
   - sahyog-finance.co: look-alike registered 2026-11-20 at NameCheap, MX set.
   - sahyogfinance-loans.in: look-alike registered 2026-10-02, a copy of the
     loan application page collecting PAN and Aadhaar.
2. `listAssets` matches 103.21.58.22 to pay-portal (owner g.verma) and
   103.21.58.10 to vpn-gw-01 (owner d.banerjee). Nothing matches 103.21.58.31:
   unknown, no owner.
3. `listLeaks`: a paste site, 2026-11-22, lists g.verma, h.kapoor and
   s.joshi. `password_current`: g.verma false, h.kapoor unknown, s.joshi true.
4. `getUser s.joshi`: leaver, `employment_end` 2026-10-31,
   `account_enabled: true`, in VPN-Users and Borrower-Data-Read. A working
   password on an enabled VPN account of someone who left a month ago is the
   top item. `getUser h.kapoor`: active, `mfa_methods` empty, joined 20 Nov.
   Unknown password with no MFA is treated as current.
5. `getIndicatorReputation sahyog-finance.co` returns "unknown": no intel, not
   safe.

The answer:

- **Approval asked now:** `resetUserPassword` and `revokeSessions` for s.joshi
  and h.kapoor, citing the 2026-11-22 paste-site leak and the state above. Say
  plainly that s.joshi should be disabled the same day. That needs the access
  or identity agent and HR's evidence. Tell g.verma the old password is out
  there in case he reused it elsewhere; no reset needed.
- **Takedowns drafted:** sahyogfinance-loans.in (targets borrowers: a fake loan
  page taking PAN and Aadhaar). sahyog-finance.co (mail set up; the record says
  "likely for phishing borrowers", but a domain with MX can phish staff as
  well, so ask the phishing team to check mail from it).
- **Tickets:** remove the uat-loans CNAME today. Renew the pay-portal
  certificate, owner g.verma, due 2026-12-04. Set DMARC to quarantine, then
  reject. Find the owner of 103.21.58.31 and close RDP: raise it to the CISO
  (a.deshmukh) because no owner is on record.
- **Not checked:** whether the Telegram sample (12 rows matching borrowers,
  linked to QuickSMS in the leak notes) came from us or the vendor. Hand it to
  vendor risk and incident response.

## Common mistakes

- Reporting a leaked password without checking `account_enabled` and MFA.
- Resetting a leaver's password and calling it done. Leavers are disabled.
- Taking `known: true` on trust without matching the IP to the inventory.
- Treating "unknown" reputation as clean.
- Filing the subdomain takeover as low because nothing is hosted there yet.
- Sending a takedown yourself instead of drafting it for legal.
