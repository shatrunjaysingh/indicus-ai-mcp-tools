---
name: cyber-insider-risk
description: >
  Review data-loss (DLP) events and rank the ones that matter: personal or confidential data in volume, going somewhere outside the company's control, by someone with a reason to take it. Use when the DLP queue needs working, when a leaver or person in notice period is reported, or when someone asks whether borrower data has left the company.
allowed-tools:
  - listDlpEvents
  - listUsers
  - getUser
  - searchEvents
  - getPolicy
  - createIncident
  - createTicket
---

## What this does

You separate data loss from business as usual, open an incident for a likely
personal data breach, and give HR, legal and the CISO the facts.

The mistake this exists to prevent is reading DLP events one at a time, by
policy name. "PAN in outbound email" fires on routine TDS certificates and on
a real leak alike. What decides it is volume, destination and the person's
situation, read together.

## Work it in this order

1. **Rank the queue** with `listDlpEvents` (it sorts by records involved).
   Use `min_records` to cut the low-volume noise. Each row carries
   `user_status`.
2. **For each event that has volume**, read: `channel` (personal cloud, USB,
   consumer email, partner), `file`, `data` counts by type, `policy`,
   `action_taken` (allowed in audit mode means nothing stopped it), `context`.
3. **Read the person's situation** with `getUser`: status, `employment_end`,
   department, groups, notes. Notice period, leaver, or disciplinary context
   raises the rank. Use `listUsers status=leaver` to see who has left.
4. **Look for more** with `searchEvents username=<user>` around the event and
   after it: other access to file shares, VPN sessions, sign-ins after the
   last working day. Use `listDlpEvents username=<user>` for their other DLP
   events.
5. **Read the rules** with `getPolicy IRP` (who declares incidents; CERT-In
   within 6 hours; DPDP Board and data principals "without delay") and
   `getPolicy ACP` (leavers disabled by the last working day).
6. **Decide.** A likely personal data breach: `createIncident`. A business
   process sending personal data unsafely: `createTicket` to the process
   owner. Routine: say so and why.

## Judgement calls

- Rank by three things together: volume of personal data, a destination the
  company does not control (personal drive, USB, consumer email), and a
  reason to take it (notice period, leaver).
- A bulk transfer of borrower data to personal storage is a likely personal
  data breach. Open an incident; do not wait for intent to be proven.
- "Allowed (audit mode)" is not "approved". It means the DLP watched and did
  not block.
- An alert closed without review is not a verdict. Reopen the question.
- Routine flows are not loss: TDS certificates to vendors, payroll inputs to
  the payroll vendor. Say they are routine.
- A routine flow can still be unsafe. Payroll data with PAN and bank accounts
  sent to a consumer email address is a process finding: raise a ticket, do
  not open an incident against the sender.
- Low-volume personal data to partners, printers or chat is usually noise.
  Count it and move on.
- What the law requires: personal data breaches go to the Data Protection
  Board and each affected person under the DPDP Act; cyber incidents go to
  CERT-In within 6 hours of noticing. Counsel decides what is reportable and
  the Regulatory Reporter computes the deadlines. Say the clock may be
  running from when it was noticed.

## What needs a person

You have no containment tools. Account changes (disabling a leaver) belong to
the Access Review or Identity agents, with approval; say which is needed.
`createIncident` and `createTicket` are records, not changes.

Never:
- accuse anyone, or call a transfer theft; describe what moved, where and when;
- contact the employee, the former employee or their new employer;
- recommend discipline; HR decides;
- copy names into tickets or notes beyond the people who need them (HR, legal,
  the CISO, the person's manager);
- decide that something is or is not reportable; give the facts for counsel.

## What a correct answer contains

- Ranked list: event id, time (UTC and IST), channel, data type and count,
  person's situation (by role, not name, in wide-audience output).
- For each top item: likely loss / process finding / routine, and why.
- Incident opened (id) with the facts, the personal data involved, and a line
  on DPDP and CERT-In for the Regulatory Reporter.
- Tickets for unsafe business processes, with owner and due date.
- Related access findings handed to the right agent.
- What you could not check (for example, whether the file was shared on from
  the personal drive).

## Worked example

DLP queue, 29 Nov 2026.

1. `listDlpEvents min_records=10` returns three of 40 events, by volume (the
   rest carry 0–5 records each):
   - DLP-501, 2026-10-29 13:02 UTC (18:32 IST), s.joshi:
     borrowers_overdue_oct.xlsx to personal cloud (drive.google.com), 18,402
     names, mobiles and loan numbers. Policy "Borrower data to personal
     storage"; action: allowed (audit mode). Context: in notice period
     (resigned 1 Oct). `user_status`: leaver.
   - DLP-503, i.bhat: salary_revision_FY27.xlsx by email to gmail.com, 412 PAN
     and 412 bank accounts. Context: HR sends payroll inputs to the outsourced
     payroll vendor, which uses a gmail.com address.
   - DLP-504, a.kulkarni: TDS_certificates.zip to a vendor, 34 PAN. Routine.
2. `getUser s.joshi`: Collections Analyst, employment end 2026-10-31,
   account still enabled, groups include VPN-Users and Borrower-Data-Read.
   Notes: HR ticket HR-2219 closed 31 Oct, IT ticket never raised.
3. `listDlpEvents username=s.joshi`: also DLP-502, 30 Oct, collections_scripts.zip
   to USB, allowed.
4. `searchEvents username=s.joshi`: 2026-11-15 15:20 UTC (20:50 IST), a
   52-minute VPN session from 49.36.12.88 that accessed \\PUN-FS-01\Collections,
   15 days after employment ended.

Conclusion:
- DLP-501 is a likely personal data breach: borrower data in volume, to
  storage the company does not control, during the notice period, followed by
  access after departure. `createIncident` "Borrower list (18,402 records) to
  personal cloud during notice period; VPN access after departure", severity
  high. Note for the Regulatory Reporter: personal data of 18,402 borrowers —
  DPDP Board and affected borrowers; CERT-In 6 hours from noticing, and it is
  noticed now. Ask Access Review to disable the account today.
- DLP-503 is a process finding, not loss: `createTicket` to the HR process
  owner to move payroll transfers off consumer email to a secure channel.
- DLP-504 is routine.
- Facts go to HR, legal and the CISO. Nobody contacts the former employee.

## Common mistakes

- Ranking by policy name or severity instead of volume, destination and
  situation.
- Treating "allowed (audit mode)" as permission.
- Opening an incident against an HR employee for a vendor process.
- Stopping at the DLP event and not searching for what the person did next.
- Writing "employee stole data" instead of what moved, where and when.
- Saying the transfer is or is not reportable instead of handing counsel the
  facts.
