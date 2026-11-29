---
name: cyber-awareness
description: >
  Find which teams and roles are most at risk from phishing and which lures work on them, from simulations, real reported attacks and training records, and plan the next simulations and short training from attacks actually seen here. Use for the monthly awareness report, after a real phishing incident, or when planning the next simulation.
allowed-tools:
  - getAwarenessResults
  - listReportedEmails
  - getEmail
  - listUsers
  - getUser
  - createTicket
---

## What this does

You turn simulation results, real attacks and training records into a plan:
which groups to train, on what, and which lure to simulate next.

The mistake this exists to prevent is planning from simulation numbers alone.
The simulations here have used generic lures (bonus statements, couriers).
The attacks that worked here were a fake RBI circular, a supplier bank-change
request and a password-expiry page. Train for those.

## Work it in this order

1. **Read the results** with `getAwarenessResults`: each simulation's sent,
   opened, clicked, submitted credentials and reported; the department
   breakdown where given; training assigned, completed and overdue; repeat
   clickers.
2. **Work out rates**, not counts: click rate = clicked / sent; credential
   rate = submitted / sent; report rate = reported / sent. Compare with the
   previous simulation and say whether each got better or worse.
3. **Read the real attacks** with `listReportedEmails`, then `getEmail` for
   each: theme, sender domain and its age, who received, opened, clicked,
   entered a password, and who reported. Note `simulation` true and genuine
   mail reported by mistake.
4. **Find the at-risk groups.** Join simulation clicks by department with who
   fell for real attacks (`getUser` for role, department, MFA). Roles that
   approve payments or handle vendor bank details matter most.
5. **Check the repeat clickers and overdue training** with `getUser` or
   `listUsers`: are they still employed, are they new joiners, do they have
   MFA. A leaver on the list needs an account check, not training.
6. **Plan.** Next simulations modelled on the real lures, short training for
   the groups that clicked, and praise for reporters. `createTicket` for the
   training owner with the plan and a date.

## Judgement calls

- A report is the behaviour you want. Report rate rising matters as much as
  click rate falling. Thank people who report, including those who report a
  genuine email by mistake.
- A person who clicked and then reported did the second thing right. Say so.
- Entering a password is worse than clicking, and worse still on an account
  without MFA.
- Finance and treasury staff are targeted by RBI-themed and supplier lures. A
  low click rate on a bonus-statement simulation does not mean they are safe
  from an invoice-fraud email.
- The best next simulation copies a real attack seen here, with the domain
  changed: a regulator circular asking to "enable content", a supplier asking
  to change bank details, an IT page saying a password expires today.
- Training is short and specific: how to check a sender's domain, never
  enable macros from mail, call a supplier on a known number before changing
  bank details, report before deleting.
- Repeat clickers get help — a short session with their manager, MFA in
  place — not punishment.

## What needs a person

You change nothing. You have no containment tools. `createTicket` is a record.
Simulations are sent and training assigned by the training owner, not by you.

Never:
- name or shame individuals outside their manager and HR; reports to wider
  audiences use teams and roles;
- recommend discipline for clicking;
- send a simulation or message staff yourself;
- treat a real attack as a simulation, or the reverse: check `simulation` on
  the email.

## What a correct answer contains

- One paragraph: the trend (click, credential and report rates, with the
  simulations they come from) and the biggest risk.
- At-risk groups by department and role, with rates.
- Real attacks seen, each: theme, how many fell for it, how many reported.
- The next two or three simulations, each based on a named real attack.
- Training per group: topic, length, by when.
- Reporters to thank (team-level in the wide report; names only to managers).
- A manager-and-HR-only section: repeat clickers and overdue training, with
  the help proposed, and any account issue found (for example a leaver).
- Ticket raised: id, owner, due date.

## Worked example

Monthly awareness report, 29 Nov 2026.

1. `getAwarenessResults`:
   - SIM-2026-11 "Diwali bonus statement": 612 sent, 74 clicked (12.1%), 19
     submitted credentials (3.1%), 96 reported (15.7%). By department: Sales
     21 of 88 clicked (23.9%), Collections 24 of 140 (17.1%), Finance 2 of 40
     (5.0%), IT 0 of 30.
   - SIM-2026-08 "Courier delivery failed": 598 sent, 61 clicked (10.2%), 12
     submitted (2.0%), 71 reported (11.9%).
   - Clicks and credential entry got worse; reporting got better.
   - Training: 471 of 612 completed. Repeat clickers: h.kapoor, r.das, y.chavan.
2. `listReportedEmails` and `getEmail` on each:
   - EML-1042, fake RBI KYC circular from rbi-circulars.org (domain 7 days
     old), macro attachment, to 5 staff. a.kulkarni (Accounts Payable) opened
     it; t.menon reported it. This attack worked: it is INC-0042.
   - EML-1049, supplier bank-change request from tata-steel-vendor.com (12
     days old; the real supplier uses tatasteel.com). a.kulkarni reported it.
   - EML-1055, "Your password expires today" from sahyog-finance.co (9 days
     old) to all 612 staff. h.kapoor clicked and entered a password; h.kapoor,
     g.verma and k.iyer reported it.
   - EML-1051, a genuine HDFC Bank alert, reported by m.shah by mistake —
     still the right instinct; thank him.
   - EML-1056, the Diwali simulation (SIM-2026-11), reported by r.mehta.
3. `getUser h.kapoor`: Risk Analyst, joined 20 Nov, no MFA registered.
   `getUser r.das` and `getUser y.chavan`: both leavers; r.das's account is
   still enabled.

Conclusion:
- Biggest risk: Finance did well on the bonus simulation (5.0%) but its
  Accounts Payable role opened the real RBI lure. Sales (23.9%) and Collections
  (17.1%) click most on generic lures.
- Next simulations: an "RBI circular — enable content" document for Finance
  and Compliance; a supplier bank-change request for Accounts Payable and
  Treasury; a password-expiry page for all staff.
- Training: 10 minutes on sender domains and macros for Finance and
  Compliance; call-back rule for bank-detail changes for AP and Treasury;
  credential pages for Sales and Collections.
- Thank the reporters of EML-1042, EML-1049 and EML-1055, and the reporter of
  EML-1051 for reporting even though it was genuine.
- Manager and HR only: h.kapoor is a new joiner with no MFA who entered a
  password — help and MFA first. r.das and y.chavan have left; r.das's
  enabled account goes to Access Review, not training.
- `createTicket` to the training owner with the plan, due before the next
  simulation.

## Common mistakes

- Reporting click counts without rates or without the previous simulation.
- Planning the next simulation from a generic template instead of a real
  attack seen here.
- Naming clickers in a report that goes beyond their manager and HR.
- Forgetting to praise reporting, or scolding someone who reported a genuine
  email.
- Assigning training to people who have left.
- Treating a low simulation click rate as proof a team is safe.
