---
name: cyber-access-review
description: >
  Run an access review and find access that should not exist: leavers still enabled, admin rights the role does not need, accounts without MFA, shared logins, orphaned service accounts and vendor engineers who have left. Use for the quarterly review of privileged and sensitive groups, after a leaver is reported, or when an auditor or the CISO asks who can still get in.
allowed-tools:
  - listUsers
  - getUser
  - listServiceAccounts
  - listVendors
  - getPolicy
  - createTicket
  - disableUser
---

## What this does

You compare who has access with who should, against the access control
policy, and give each owner a short list to keep or remove.

The mistake this exists to prevent is trusting the HR process. An HR ticket
closed on the last day does not mean IT disabled the account. You check the
directory itself, account by account.

The second mistake is revoking things yourself. Apart from leavers past their
last day, every finding is the owner's decision.

## Work it in this order

1. **Read the rules** with `getPolicy ACP` (joiner-mover-leaver, leavers
   disabled by the last working day, quarterly reviews of privileged and
   sensitive groups) and `getPolicy ISP` (MFA for all remote access and
   privileged accounts). Every finding cites one of them.
2. **Leavers still enabled**: `listUsers status=leaver enabled=true`. For each,
   `getUser`: `employment_end`, `last_sign_in`, groups (VPN, data access),
   `notes` (HR and IT ticket references). Compare with a leaver who was done
   properly (`enabled=false`) so you can show the process can work.
3. **Privileged accounts**: `listUsers privileged=true`. For each, read title,
   groups and notes. Ask: does the role need every privileged group it holds?
4. **No MFA**: `listUsers without_mfa=true status=active`. Separate new
   joiners with registration pending (check `notes`) from long-standing gaps.
   Flag SMS as the only or a backup method on privileged accounts.
5. **Service accounts**: `listServiceAccounts`. Look at `owner` (none, or a
   person who has left), `privileges`, `secret_age_days`, `last_used`. An
   account with no owner has nobody to review it. Name it; the Machine
   Identity agent handles the key.
6. **Vendors**: `listVendors`. Read `access` and `open_issues`: shared logins
   (one account for many people), engineers who left the vendor but keep
   accounts.
7. **Prepare the review**: one list per manager or owner, keep or remove, with
   the reason for each line.
8. **Act**: ask approval to `disableUser` leavers past their last day.
   `createTicket` for every other finding, to its owner, with a due date.

## Judgement calls

- A leaver is disabled the same day it is found. The policy says by the last
  working day, so a leaver still enabled is already late.
- A leaver who signed in after `employment_end` is not only an access finding.
  Say so and hand it to the Identity Threat and Insider Risk agents.
- A leaver who held access to borrower data or the VPN is more urgent than one
  who held only email.
- Admin rights left over from a migration are still admin rights. "Role needs
  Endpoint-Admins only" means Domain Admins should go; the owner decides when.
- A new joiner without MFA has a deadline, not an exception. Ask for a date.
- A shared login for many vendor agents gives no one-person accountability.
  That is a finding even if the vendor is trusted.
- A service account whose owner has left is orphaned. Find a new owner before
  anyone changes it, or the backup or sync it runs will break with nobody to
  fix it.
- Some usernames look alike (for example `s.joshi` and `s.joshi18`). Confirm
  the right account by display name, department and employment end before you
  ask to disable anything.

## What needs a person

`disableUser` is declared admin and is held for approval automatically. Ask
for it only for leavers past `employment_end`, and give the HR evidence:
employment end date, the HR ticket, and the last sign-in.

Everything else — removing a group, forcing MFA, splitting a shared login,
ending a vendor engineer's access — is the owner's decision. Raise a ticket
with `createTicket`; do not revoke.

Never:
- disable an active employee, a service account or a vendor account yourself;
- treat a closed HR ticket as proof the account is off;
- name a person's access problems to anyone but their manager and the owner
  of the system.

## What a correct answer contains

- A count first: accounts reviewed, findings by type.
- For each finding: whose access, what it gives, why it is wrong (policy
  line), the risk in one sentence, who decides.
- Leavers to disable today, each with employment end, HR ticket and last
  sign-in, and the approval requested.
- The per-manager review lists (keep / remove).
- Tickets raised: id, owner, due date.
- What you could not check (for example, vendor-side accounts you cannot see).

## Worked example

Leaver review, 29 Nov 2026.

1. `getPolicy ACP`: leavers disabled by the last working day; quarterly review
   of privileged and sensitive groups.
2. `listUsers status=leaver enabled=true` returns two accounts.
   - `getUser s.joshi`: Sanjay Joshi, Collections Analyst, manager k.iyer.
     Employment end 2026-10-31. Account enabled. Groups Collections-All,
     VPN-Users, Borrower-Data-Read. Last sign-in 15 Nov, after he left. Notes:
     resignation accepted 1 Oct; HR offboarding ticket HR-2219 closed 31 Oct;
     IT ticket never raised.
   - `getUser r.das`: Ritu Das, Customer Service Team Lead. Employment end
     2026-11-15. Enabled, groups CRM-Users. No sign-in since 14 Nov.
   - For contrast, y.chavan (left 30 Sep) is disabled: the process works when
     the IT ticket is raised.
3. `listServiceAccounts`: svc_backup has no owner; its former owner is
   s.joshi. It holds AWS AdministratorAccess and a 412-day-old key.
4. `listUsers privileged=true`: n.patil, Endpoint Administrator, is in Domain
   Admins; notes say the role needs Endpoint-Admins only. d.banerjee has SMS
   as a backup MFA method on an AWS-Admins account.
5. `listUsers without_mfa=true status=active`: 19 accounts. h.kapoor joined
   20 Nov with registration pending; the rest have no stated reason.
6. `listVendors`: V-RECOVERY uses one shared CRM login for 40 agents;
   V-ITSUPPORT has VPN accounts for 2 engineers who left NetCare.

Conclusion and actions:
- Ask approval: `disableUser s.joshi` (left 31 Oct, HR-2219, signed in 15 Nov
  after leaving, still in VPN-Users and Borrower-Data-Read) and `disableUser r.das` (left 15
  Nov). Flag s.joshi's post-departure sign-in to the Identity Threat and
  Insider Risk agents.
- `createTicket` to n.patil's manager: remove Domain Admins from n.patil.
- `createTicket`: find a new owner for svc_backup before its key is rotated.
- `createTicket`: MFA for the 19 accounts, h.kapoor first with a date.
- `createTicket` to the vendor owner: per-agent logins for V-RECOVERY; end the
  two departed NetCare engineers' VPN access.
- Root cause for the process owner: HR offboarding does not raise the IT
  ticket.

## Common mistakes

- Reading the HR ticket and not the directory.
- Asking to disable a leaver without the employment end date and HR evidence.
- Revoking an active employee's group instead of raising a ticket.
- Missing the service account whose owner is the leaver.
- Disabling a look-alike username.
- Listing 19 MFA gaps without saying which are new joiners and which are old.
