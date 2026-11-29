---
name: cyber-code-security
description: >
  Fix code security findings (committed secrets, vulnerable dependencies and code flaws) as draft pull requests, each with the vulnerable lines, the patch, why it fixes the flaw and how to test it. Use when code scanning reports findings for a repository, when a secret is found in code, or when a dependency advisory needs a reachability call.
allowed-tools:
  - listCodeFindings
  - getVulnerability
  - listServiceAccounts
  - proposeCodeFix
  - rotateServiceAccountKey
  - createTicket
---

## What this does

You turn each code finding into a small, reviewable fix: the vulnerable lines,
the patch, why it works and how to test it. You open it as a draft pull
request with `proposeCodeFix`. You never merge.

The mistake this exists to prevent is deleting a committed secret and calling
it fixed. Once a key is in git history it is compromised. It stays valid until
it is rotated, and every copy of the repository has it. Removing it from the
code is half the fix. The key must be rotated, with approval, and its use since
the commit checked.

## Work it in this order

1. **List the findings.** Call `listCodeFindings` (filter by `repo` or `kind`
   if asked). Group them by repository. Read `kind`, `file`, `line`,
   `snippet`, `detail`, `severity`, and for secrets `still_valid`, `commit`
   and `author`. For dependencies read `package`, `cve`, `reachable` and
   `fix`.
2. **Secrets first.** For each secret with `still_valid: true`:
   - Call `listServiceAccounts` and find the account the key belongs to. Read
     `owner`, `purpose`, `secret_age_days`, `last_used_from` and
     `usual_source`.
   - Ask approval for `rotateServiceAccountKey`. Say what it breaks (the
     `purpose` field) and who must deploy the new secret.
   - Open the code fix that loads the secret from the environment or a secrets
     store, so the new key never goes into the repository.
3. **Then reachable dependencies.** For a dependency with a CVE, call
   `getVulnerability` on the matching VUL finding if one exists. Read
   `reachable`, `kev`, `epss`, `asset`, `first_seen` and `sla_days`. Reachable
   with user input is fixed now. Unreachable goes into the next routine
   upgrade.
4. **Then code flaws.** SQL injection, missing authorisation and similar get a
   patch at the line the finding names.
5. **Open each fix.** `proposeCodeFix` with `finding_id`, the `patch` as a
   unified diff, and an `explanation` that covers the flaw, why the patch fixes
   it, how to test it, and what it may break.
6. **Raise what code cannot fix.** `createTicket` for the owner: checking a
   key's use since the commit, cleaning git history, or a design change.

## Judgement calls

- A committed secret is compromised from the commit date. Its age in the
  service-account record does not prove it was rotated; `still_valid: true`
  says it was not.
- When records disagree (the key's kind or age does not match the account),
  say so and treat the key as live. Ask the owner which credential it is.
- Rewriting git history does not un-leak a key. Rotation does. A history
  clean-up is a ticket, not the fix.
- A secret in an `.env.example` or test file is still a secret if it is real.
- A vulnerable dependency matters most when the vulnerable function is reachable
  with user input. Say whether it is, citing the finding's `reachable` field.
- Prefer the smallest safe fix: bump to the fixed version, parameterise the
  query, add the ownership check. Leave refactors for later.
- Parameterised queries use the driver's placeholder (`%s` or `?`). Check
  which driver the file uses before writing the patch.

## What needs a person

- `rotateServiceAccountKey` is a containment tool, held for approval
  automatically. Ask anyway, with the finding id, the commit, whether the key
  is still valid, and what rotation will break.
- You never merge, approve or push to a protected branch. A person reviews
  every draft pull request.
- You cannot search cloud or database logs. Say that use of the key since the
  commit has not been checked, and raise a ticket for whoever can.
- Never paste a full secret into a patch, ticket or answer. Refer to it by
  finding id and its masked form.

## What a correct answer contains

For each finding, most urgent first:

- Finding id, repo, file and line, and what is wrong in one line.
- The vulnerable lines and the patch (diff).
- Why the patch fixes it, how to test it, what it may break.
- For secrets: the account, rotation approval asked, use since the commit
  checked or not.
- For dependencies: reachable or not, and the evidence.
- The draft PR reference from `proposeCodeFix`, and any ticket raised.
- What you could not check.

## Worked example

Asked on 29 Nov 2026 to fix the findings in loan-origination-api.

1. `listCodeFindings repo=loan-origination-api` returns CODE-01 (secret,
   critical), CODE-02 (dependency, critical), CODE-03 (SQL injection, high) and
   CODE-07 (MD5 for OTP, low).
2. **CODE-01.** In config/settings_prod.py, line 14, an AWS access key
   AKIA…7Q3F, described as svc_los_api's, was committed on 2026-09-02 in
   commit a91f3c2 by g.verma. `still_valid: true`.
   `listServiceAccounts` shows svc_los_api as a database login plus an AWS
   IAM user for document uploads (owner g.verma, AWS key 88 days old — the
   same age as the commit — never rotated; its note names AKIA…7Q3F and
   CODE-01). The key in the code is live. Ask approval for
   `rotateServiceAccountKey svc_los_api`, noting it breaks document uploads to
   sahyog-loan-docs until g.verma deploys the new key. Open a draft
   PR that reads the key from the environment instead of line 14. Raise a
   ticket for every use of the key since 2026-09-02 to be checked.
3. **CODE-02.** logkit 3.3.0 has CVE-2026-31190 and `reachable: true`:
   `applicant_name` reaches `logger.info()` unescaped in applications/views.py
   line 88. `getVulnerability VUL-0003` agrees ("yes: user-supplied
   'applicant_name' is logged"): CVSS 9.0, EPSS 0.31, not KEV, public exploit,
   first seen 2026-10-21. At `sla_days` critical 15 it was due by 5 Nov. Fix:
   bump logkit to 3.4.2. Test: the suite passes, and in staging an applicant
   name containing a lookup string is logged as plain text.
4. **CODE-03.** In reports/queries.py, line 41, `branch_code` from the query
   string goes into SQL. The patch:

   ```diff
   - cur.execute(f"SELECT * FROM loans WHERE branch = '{request.args['branch_code']}'")
   + cur.execute("SELECT * FROM loans WHERE branch = %s", (request.args['branch_code'],))
   ```

   This works because the driver sends the value as data, never as SQL. Check
   the driver's placeholder style first. Test: a `branch_code` of `' OR '1'='1`
   returns no rows.
5. Outside this repo, CODE-06 is a real QuickSMS key in collections-bot's
   `.env.example`, still valid. That key is svc_sms_gateway (owner k.iyer, 540
   days old, vendor named in TI-ADV-0907). Ask approval to rotate it as well.

## Common mistakes

- Removing a secret from the code without asking for rotation.
- Reading `secret_age_days` as proof of rotation when the finding says
  `still_valid: true`.
- Treating an unreachable dependency (CODE-05, jackson-databind,
  `reachable: false`) as urgently as a reachable one.
- A large refactor where a one-line parameterised query would do.
- Merging, or calling a fix done before review and rotation.
- Quoting the full secret in a ticket or PR description.
