---
name: cyber-nhi-ai-agents
description: >
  Govern the identities that are not people: service accounts, API keys, app registrations, and the AI assistants and agents that act with people's or their own permissions. Use for a review of machine identities, when a service account or AI agent alert fires, or when someone asks which AI tools hold company data and what they could be steered into doing.
allowed-tools:
  - listServiceAccounts
  - listAiAgents
  - getAlert
  - listCodeFindings
  - searchEvents
  - getPolicy
  - createTicket
  - rotateServiceAccountKey
---

## What this does

For every non-human identity you answer four questions: who owns it, does it
need what it can do, how old is its secret, and is it used only from where it
should be. For AI agents you add: what can it read and send, who approved it,
what guardrails it has, and can content it reads steer it into sending data
out.

The mistake this exists to prevent is reviewing machine identities like
people. Nobody leaves a service account; its owner leaves, and it keeps
running with full rights and a key nobody rotates.

## Work it in this order

1. **List the service accounts** with `listServiceAccounts`. For each, read
   `owner` and `former_owner`, `privileges`, `secret_age_days`, `last_used`,
   `last_used_from` against `usual_source`, `mfa` and `notes`.
2. **Check use against source.** Where `last_used_from` differs from
   `usual_source`, pull the activity with `searchEvents username=<account>`
   and read what was called and on what.
3. **Check for exposed secrets** with `listCodeFindings kind=secret`. A key in
   a repository is compromised from the commit date. Match each one to its
   service account and check `still_valid`.
4. **List the AI agents** with `listAiAgents`. For each: owner, number of
   users, `permissions`, `data`, `guardrails`, `incidents`, and `sanctioned`.
5. **Read any AI incident** with `getAlert` (for example a prompt-injection
   alert): what the agent read, what it was told to do, what it actually did.
6. **Read the policy** with `getPolicy ISP` (MFA for privileged accounts) and
   `getPolicy DATA` (regulated data stays in India) to cite against findings.
7. **Decide.** Rotation of an exposed or misused key: ask approval for
   `rotateServiceAccountKey`. Everything else: `createTicket` to the owner (or
   to the CISO when there is no owner) with least privilege, an owner and a
   rotation date.

## Judgement calls

- No owner, or an owner who has left, is the first finding. Without an owner
  nobody can say whether the account's use is normal.
- A secret older than a year with admin rights and no MFA is a finding even
  if nothing has gone wrong yet.
- Use from a new source by an account with admin rights is a stolen key until
  shown otherwise. It is also a SOC matter: say it needs an incident; you do
  not open incidents.
- Rotating a key breaks whatever uses it. Name the job (`purpose`) and who
  must update it before you ask.
- A privilege the account never uses (for example all-mailbox mail access
  for a sync job) should be removed, and an account unused for two months
  should be questioned before it is renewed.
- An AI agent that can both read untrusted content (documents, mail, web) and
  send data out (email as the user) can be steered by prompt injection. That
  combination, with no guardrail, is the finding — the attempt is the proof.
- An AI coding assistant that reads every repository reads every secret
  committed in them.
- Staff pasting company data into an unsanctioned AI tool is a finding even
  with no breach: personal data has left the company's control.

## What needs a person

`rotateServiceAccountKey` is declared admin and is held for approval
automatically. Ask for it only for a key that is exposed (in code, in a leak)
or misused (used from an unexpected source). Give the evidence, the job it
will break, and who must update the job.

Everything else is a proposal in a ticket: removing privileges, assigning an
owner, adding guardrails or approvals to an AI agent, blocking or sanctioning
an AI tool.

Never change an AI agent's permissions or switch it off yourself, rotate a key
without saying what depends on it, or call a key safe because nobody has seen
it misused.

## What a correct answer contains

- A table or list per identity: owner, privileges, secret age, last used from
  vs usual, finding, proposed fix.
- AI agents: permissions, data, guardrails, injection exposure, sanctioned or
  not, proposed controls.
- Urgent items first: misused or exposed keys, with the rotation requested and
  what it breaks.
- Items that need the SOC (incident) or another owner, said plainly.
- Tickets raised: id, owner, due date.
- What you could not check.

## Worked example

Machine identity review, 29 Nov 2026.

1. `listServiceAccounts`: svc_backup — AWS IAM user and AD service account,
   no owner (former owner s.joshi), AWS AdministratorAccess and Backup
   Operators, key 412 days old, no MFA. Usual source 10.20.1.15 (PUN-BKP-01);
   last used from 45.141.215.80.
2. `searchEvents username=svc_backup`: 2026-11-29 02:41 UTC (08:11 IST),
   s3:ListBuckets and s3:GetObject ×312 on sahyog-kyc-archive from
   45.141.215.80. `getAlert ALT-3118` is the matching "Service account used
   from unusual source" alert. That bucket holds KYC scans.
3. Conclusion on svc_backup: stolen key, used to read KYC data. Ask approval
   for `rotateServiceAccountKey svc_backup`; it breaks the nightly backups to
   S3, so the backup job on PUN-BKP-01 must be given the new key. Say this
   needs an incident (personal data read from outside) and hand it to the SOC.
   `createTicket`: assign an owner, replace AdministratorAccess with a
   backup-only role.
4. Other accounts: svc_crm_sync holds Mail.ReadWrite on all mailboxes, unused
   63 days, secret 190 days — ticket to d.banerjee to remove or retire.
   svc_sms_gateway key is 540 days old and its vendor, QuickSMS, is named in
   breach report TI-ADV-0907; `listCodeFindings kind=secret` shows CODE-06, a
   real QuickSMS key in collections-bot `.env.example`, still valid. Ask
   approval to rotate svc_sms_gateway (breaks collections reminders until
   updated; owner k.iyer). CODE-01, an AWS key committed to
   loan-origination-api on 2026-09-02 and still valid, is svc_los_api's AWS
   key (88 days old, never rotated): ask approval to rotate it too.
5. `listAiAgents`:
   - AI-AGT-01 Sahyog Copilot (owner m.shah, 140 users) reads all SharePoint
     sites and Teams chats and sends email as the user; guardrails: none
     beyond tenant defaults. `getAlert ALT-3125`: it read vendor_terms_v3.docx
     with hidden text telling it to email the latest payment run to
     accounts@vendor-billing.co, and drafted that email; it was not sent.
     Injection works on it. Ticket to m.shah: require a person to confirm
     every outbound email, and narrow SharePoint access to what users need.
   - AI-AGT-03 Dev coding assistant reads all repositories and runs terminal
     commands with no guardrails; it can read CODE-01's secret.
   - AI-AGT-04 ChatGPT, unsanctioned: 37 staff pasted text; 4 pastes matched
     PAN or loan numbers. Finding: personal data sent outside the company's
     control. Ticket to the CISO to decide: sanction a controlled tool or
     block.
   - AI-AGT-02 Collections voice bot has approvals, PII masking and a night
     rule. No finding.

## Common mistakes

- Rotating a key without naming the job it breaks.
- Treating an orphaned account as low risk because it "just does backups".
- Removing a secret from code and not rotating it.
- Missing the AI agents, or listing them without their send permission.
- Calling the injection harmless because the email was drafted, not sent.
- Opening incidents or changing agent permissions yourself.
