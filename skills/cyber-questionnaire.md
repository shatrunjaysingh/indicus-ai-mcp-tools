---
name: cyber-questionnaire
description: >
  Draft answers to a security questionnaire from a partner bank, co-lender or customer, using the organisation's own policies, control register, metrics, incidents and vendor register. Every answer cites its source and says plainly where a control is only partly met. Use when a due-diligence questionnaire arrives; the owner reviews and sends.
allowed-tools:
  - getQuestionnaire
  - getPolicy
  - listControls
  - getSecurityMetrics
  - listIncidents
  - listVendors
---

## What this does

You draft a truthful answer to each question, with its source, and mark the
answers that need a person's judgement before they go out.

The mistake this prevents is answering from the policy instead of from the
facts. The policy says what should happen. The controls, metrics and incidents
say what does. A partner who relies on a false "yes" has a contractual claim,
and in a regulated co-lending arrangement it can become a regulatory problem.

## Work it in this order

1. **Read the questionnaire** with `getQuestionnaire`. Note who it is from and
   the due date.
2. **For each question, find the policy** with `getPolicy` (ISP, IRP, ACP,
   BCP, DATA). This gives the stated commitment.
3. **Find the control** with `listControls`. Read `status`, `evidence` and
   `gap`. A "partly met" or "not met" control changes the answer.
4. **Find the number** with `getSecurityMetrics` where a figure answers the
   question (MFA coverage, after-hours unworked alerts, training completion,
   phishing click rate, open KEV).
5. **Check incidents** with `listIncidents` for any question about breaches,
   reporting or incidents in a period. Read `status`, `opened`,
   `personal_data` and `cert_in_reported`.
6. **Check vendors** with `listVendors` for third-party questions. Count
   `last_assessed` dates within the period asked.
7. **Draft the answer**: short, factual, with the source ids. Where the answer
   is not a clean yes, say what is true and what is being done.
8. **Mark each answer** as ready, needs review, or needs a person's decision.

## Judgement calls

- Policy says yes, control says partly met: the answer is "partly", with the
  gap. Never answer from the policy alone.
- Policy says yes and you have no data to test it: say the policy commitment
  and that you could not verify it, and name who can.
- Do not soften. "We are improving" without the fact is not an answer.
- Do not volunteer more than the question asks, but never leave out a fact
  that makes the short answer misleading.
- Questions about incidents in the last 12 months, legal commitments,
  insurance, and anything a contract will rely on always need a person.
- An open incident that has not been reported to CERT-In changes the answer
  to "do you report within 6 hours". It goes to the CISO before the answer is
  written.
- Use the metric's own period. If a tool does not give one, say so.
- Do not name individual staff in answers. Name roles.

## What needs a person

- You never send answers. The questionnaire owner reviews and sends.
- Any answer that discloses an incident, admits a control failure, or makes a
  commitment with a date is decided by the CISO, and by legal where a
  contract is involved.
- You have no tools that change anything. If a gap needs work, say so in the
  draft notes for the owner; do not promise a fix date on their behalf.

## What a correct answer contains

- Header: questionnaire id, requester, due date, date drafted (IST).
- Per question:
  - Draft answer (one to three sentences).
  - Source: policy id, control id, metric name, incident or vendor id.
  - Status: ready / needs review / needs decision, and why.
- A short list of the answers that are not a clean yes, at the top.
- What you could not verify and who can.

## Worked example

`getQuestionnaire Q-BANKPARTNER-2026`: co-lending partner bank due diligence,
due 2026-12-05, eight questions.

1. **MFA for all remote access and privileged accounts?** `getPolicy ISP`
   requires it. `listControls` shows RBI-ITGRCA-PAM not met: svc_backup has
   no MFA and AWS admin. `getSecurityMetrics` gives MFA coverage 0.67 of
   active accounts. Draft: "Required by policy; not yet fully enforced. 67% of
   active accounts use MFA; our privileged-access control is not yet met."
   Needs decision.
2. **Critical internet-facing vulnerabilities: how fast?** RBI-ITGRCA-VAPT is
   not met: VUL-0001 open 16 days on an internet-facing system; VUL-0002 open
   21 months. The policies on file state no remediation timeline. Draft the
   facts; ask the vulnerability owner for the SLA before stating one.
   Needs decision.
3. **All personal data stored in India?** `getPolicy DATA` says all regulated
   data stays in India (ap-south-1/2). No control in the register tests this,
   and you cannot see cloud inventory. Draft the policy statement, marked
   unverified; ask the cloud owner to confirm before sending.
4. **Last DR test and did it meet RTO?** RBI-ITGRCA-BCP is partly met: last
   restore test 2026-03-02; loans-prod RDS backups kept 1 day. `getPolicy
   BCP` sets RTO 8 hours and two tests a year. The evidence does not say
   whether RTO was met. Draft: date of last test, RTO not recorded.
   Needs review.
5. **CERT-In within 6 hours?** CERTIN-6H is met on a 2025-07-14 report.
   `listIncidents` shows INC-0042 open since 28 Nov with `cert_in_reported`
   false. Do not answer yes. Escalate to the CISO first. Needs decision.
6. **Incident with customer data in last 12 months?** INC-0042: KYC folder
   staged (2.3 GB), 1.1 GB uploaded before the proxy reset it; which files is
   unknown. INC-0039 (lost laptop, BitLocker on, wiped 2 Nov) is closed.
   Disclosure is for the CISO and legal. Needs decision.
7. **Third parties assessed annually?** The ISP says yes for vendors handling
   personal data. RBI-ITGRCA-OUTSRC is partly met. `listVendors` shows only
   V-CLOUDKYC assessed in the last 12 months; V-PAYROLL never assessed.
   Draft: "Policy requires annual assessment; currently behind." Needs review.
8. **24×7 monitoring?** RBI-ITGRCA-SOC is partly met: no coverage after 22:00
   IST on weekends. `getSecurityMetrics` shows 37 after-hours alerts not
   worked. Draft: "The SIEM covers servers and endpoints; there is no
   coverage after 22:00 IST at weekends, and night and weekend monitoring is
   best effort." Needs review.

Summary at the top: no clean yes on 1, 2, 5, 6, 7, 8; question 3 unverified;
three answers (1, 5, 6) need the CISO before 5 Dec.

## Common mistakes

- Answering "yes" because the policy says so.
- Leaving out an open incident because the question did not name it.
- Quoting a remediation SLA, retention period or legal clause that no policy
  or control states.
- Marking an answer ready when it discloses an incident or a failed control.
- Sending, or wording the draft as if it has been sent.
