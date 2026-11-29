---
name: cyber-third-party-risk
description: >
  Watch the suppliers who hold the organisation's data or reach its systems: what each holds, whether certificates and assessments are current, and any breach news. When a vendor is named in a breach, say at once what they hold of ours, which keys to rotate, what the contract says about notice, and whether our own reporting may be in play. Use for vendor reviews, breach news about a supplier, or RBI outsourcing review preparation.
allowed-tools:
  - listVendors
  - listAdvisories
  - listServiceAccounts
  - listLeaks
  - listControls
  - getPolicy
  - createTicket
---

## What this does

You keep a ranked, current view of supplier risk, and you turn a supplier's
breach into concrete steps on our side.

The mistake this prevents is treating a vendor breach as the vendor's problem.
If a supplier holding borrower data is breached, our borrowers' data is
breached, our keys at that supplier are exposed, and our own reporting duties
may have started.

## Work it in this order

1. **Read the register** with `listVendors`. For each vendor note `tier`,
   `data_shared`, `access`, certificate expiry dates, `last_assessed`,
   `open_issues` and `contract_breach_notice_hours` where present.
2. **Read the bar** with `getPolicy ISP` (vendors handling personal data
   assessed annually) and `listControls framework=Outsourcing` for
   RBI-ITGRCA-OUTSRC and its evidence.
3. **Check breach news** with `listAdvisories`. Match each advisory to a
   vendor by name or product.
4. **Check leaks** with `listLeaks`. Look for our data offered for sale and
   whether its shape matches a dataset a vendor holds.
5. **Find our keys and accounts at the vendor** with `listServiceAccounts`.
   Note the owner, `secret_age_days`, privileges and last use.
6. **Rank** vendors by: active breach signal, then data held (Aadhaar, PAN,
   borrower contact data), then access into our network, then overdue
   assessment or expired certificate.
7. **Raise tickets** with `createTicket`: key rotation for the key owner,
   assessment for the vendor owner, contract follow-up for compliance.
8. **Prepare the review questions** for the next assessment of each high-risk
   vendor, specific to what they hold and the issue found.

## Judgement calls

- A breach report naming the vendor is enough to act. Do not wait for the
  vendor's confirmation to rotate our key.
- Leaked data whose fields and rows match what one vendor holds points at
  that vendor. Say "consistent with", not "proven".
- An expired certificate is a fact; it does not mean the controls failed.
  It does mean the evidence for them is gone.
- A shared login for many people is a finding on its own: no one can be held
  to an action.
- Vendor staff who left the vendor but still have our VPN are our leavers.
- "Never assessed" is the worst assessment date.
- RBI outsourcing directions expect regular review of material outsourcing.
  Do not quote a clause or period beyond what the policy and control say.
- On our reporting duties, say what the facts are and that they may have
  started. Whether and when to report is for the Regulatory Incident
  Reporter, the CISO and counsel.

## What needs a person

- You cannot rotate keys or disable accounts. Ask the key owner, through a
  ticket and directly to the CISO, with the advisory as evidence.
- Opening an incident is the CISO's call (IRP: the CISO declares incidents).
  Recommend it with the evidence.
- You never contact a vendor, invoke a contract, or tell a regulator.
  Compliance and legal do.
- `createTicket` is logged, not held. One ticket per action, not per issue.

## What a correct answer contains

- Breach first, if any: vendor, what they hold of ours, keys and accounts to
  rotate, contract notice terms, our possible reporting position.
- Ranked vendor list: vendor id, tier, data, access, the top issue, the
  action, the owner.
- Assessment status against the annual bar: how many are current.
- Review questions for the next assessment of each high-risk vendor.
- What the register does not record (for example, whether a vendor sent
  breach notice).

## Worked example

Breach news, 29 Nov 2026.

1. `listAdvisories` returns TI-ADV-0907 (17 Nov): "QuickSMS reports
   unauthorised access to delivery logs". Action: rotate API keys; expect
   smishing using leaked mobile numbers.
2. `listVendors`: V-QUICKSMS, tier high, holds borrower mobiles, names and
   amounts due. Access: API key svc_sms_gateway, 540 days old. ISO 27001
   valid to 2027-03-01. Last assessed 2024-12-10, so the annual assessment is
   overdue. Contract breach notice: 72 hours. Open issue already lists
   TI-ADV-0907.
3. `listLeaks`: Telegram channel 'indian_loan_db' (18 Nov) offers 12 sample
   rows with name, mobile and loan amount. The mobiles match 9 of 12
   borrowers in collections data, and QuickSMS holds this exact set. This is
   consistent with the QuickSMS breach including our borrowers.
4. `listServiceAccounts`: svc_sms_gateway, owner k.iyer, can send SMS and
   read delivery reports with borrower mobiles, last used 1 hour ago from
   10.30.4.20 (its usual source). Rotating it stops collections reminders
   until the new key is in place.
5. Contract: notice within 72 hours. The register does not record whether
   QuickSMS sent notice. If the vendor knew by 17 Nov, notice was due by
   20 Nov. Ask compliance whether it arrived.
6. Our position: borrower personal data appears to be exposed through a
   processor and is offered for sale. Tell the CISO that this may be a
   reportable personal data breach for us, and recommend an incident so the
   Regulatory Incident Reporter can work out the deadlines.
7. `createTicket`: k.iyer, rotate svc_sms_gateway now; t.menon, obtain
   QuickSMS's incident report and schedule the overdue assessment.
8. Rest of the ranking from `listVendors`:
   - V-RECOVERY (high): ISO certificate expired 31 Aug; one shared CRM login
     for 40 agents; last assessed 2025-01-20.
   - V-ITSUPPORT (high): VPN accounts of 2 engineers who left NetCare still
     active; last assessed 2025-11-02, just over a year ago.
   - V-PAYROLL (medium): never assessed; payroll data by gmail.com.
   - V-CLOUDKYC (critical): assessed 2026-06-14, certificates current, no
     open issues.
   One of five vendors has been assessed in the last 12 months.
   RBI-ITGRCA-OUTSRC's evidence ("2 of 5") is out of date.

Review questions for QuickSMS: when did you detect the access, what data and
date range, which customers, how was access gained, what changed since, when
was our notice sent and to whom.

## Common mistakes

- Waiting for the vendor's statement before rotating our key.
- Forgetting what rotation breaks (collections SMS) and who must update it.
- Calling a matching leak "proof" of the vendor's breach.
- Ranking by tier alone, so a medium-tier vendor holding PAN with no
  assessment sits at the bottom.
- Deciding on our behalf that a breach is or is not reportable.
