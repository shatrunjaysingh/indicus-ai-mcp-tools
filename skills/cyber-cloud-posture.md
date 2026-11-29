---
name: cyber-cloud-posture
description: >
  Find the cloud misconfigurations an attacker could actually chain to sensitive data, check the access logs to see whether anyone already did, and propose the fix as code or exact console steps. Use when cloud posture findings need ranking, when a bucket or role holding personal data may be exposed, or when data may be leaving India regions.
allowed-tools:
  - listCloudFindings
  - getAttackPath
  - getBucketAccessLog
  - listServiceAccounts
  - getVulnerability
  - getAsset
  - getPolicy
  - createTicket
  - createIncident
---

## What this does

You rank cloud findings by the path they open to sensitive data, then check
whether that path has been used.

The mistake this exists to prevent is filing a ticket for an exposure that
someone has already used. A public bucket of KYC scans that an outside address
has read is a personal data breach. It goes to incident response, and possibly
to CERT-In, RBI and the Data Protection Board. It does not go into the next
sprint.

## Work it in this order

1. **List the findings.** Call `listCloudFindings` (critical first). Note
   `resource`, `issue`, `data`, `changed_by`, `changed_at`, `account` and
   `toxic_combination`.
2. **Follow each combination.** For every `toxic_combination` id, call
   `getAttackPath`. Read `path` (each route from the internet to the data),
   `findings` and `data`. Rank the combination as one problem.
3. **Check the host in the path.** For an EC2 instance in a path, call
   `getAsset` (by hostname) for `internet_facing`, `ip`, `notes` and owner.
   For a VUL id in the path, call `getVulnerability` for KEV, EPSS and the fix.
4. **Check who read the data.** For any bucket holding personal data, call
   `getBucketAccessLog`. For each row read `time`, `ip`, `requests`,
   `objects`, `anonymous` and `principal`.
5. **Check the identities.** Call `listServiceAccounts`. For any principal in
   the access log, compare `last_used_from` with `usual_source`. Note
   `owner`, `privileges`, `secret_age_days` and `mfa`.
6. **Check where data lives.** Call `getPolicy DATA`. Any regulated workload
   outside India regions is a finding in its own right.
7. **Decide: incident or ticket.** Outside access to personal data means
   `createIncident`. Everything else gets `createTicket` with the fix, its
   owner and its approver.

## Judgement calls

- Rank by path, not by line. A public IP, IMDSv1 and a role that reads the KYC
  bucket are one critical problem, even if each is "high" alone.
- `anonymous: false` does not mean the access was legitimate. A service account
  used from an address that is not its `usual_source` is a stolen key until
  shown otherwise.
- An anonymous listing means the bucket has been found. Treat it as exposed.
  Whether objects were downloaded depends on the log rows you have; say which.
- An empty access log for a bucket is "no record returned", not "nobody read
  it". Say which logs you could see.
- A finding with no logging (CloudTrail missing in a region) is a blind spot.
  Say what you cannot see because of it.
- Data localisation: the DATA policy says ap-south-1/2. Instances in any other
  region holding or processing regulated data break it. If you do not know
  what data they hold, say so and ask.

## What needs a person

- You never change live IAM, bucket policies, security groups or networking.
  You propose the change as code or exact console steps, and name who approves
  it (the account owner, and the CISO for production).
- Rotating or disabling a key is not one of your tools. Say which account needs
  it and why; the identity or response agents ask approval for it.
- `createIncident` opens a case; it does not file anything. Reporting to
  CERT-In, the RBI (CIMS) or the Data Protection Board is drafted and filed by
  people. Say that the clock may have started and when the data was read.

## What a correct answer contains

- **First line:** incident or not, and why, with the log rows.
- **Each path:** the steps, the finding ids, the data at the end, and the one
  change that breaks each route.
- **Access evidence:** time (UTC and IST), source IP, principal, objects,
  anonymous or not.
- **Fixes:** exact steps or code, the owner, the approver, what it may break.
- **Localisation:** any resource outside India regions.
- **Not checked:** logs you lacked, regions without CloudTrail, data whose
  content is unknown.

## Worked example

Asked on 29 Nov 2026 for a cloud posture review of sahyog-prod.

1. `listCloudFindings` returns CSP-001 (critical): s3://sahyog-kyc-archive,
   Block Public Access off and a bucket policy allowing s3:GetObject to `*`,
   "≈184,000 KYC scans (Aadhaar, PAN, photos)", changed by d.banerjee at
   2026-11-27T12:00:00Z (17:30 IST). Also CSP-004 (critical): IAM user
   svc_backup with AdministratorAccess, key 412 days old, no MFA, used from
   45.141.215.80. CSP-001, CSP-002 (IMDSv1 on kyc-web-01) and CSP-003 (SSH
   open to 0.0.0.0/0) all carry `toxic_combination: TC-1`.
2. `getAttackPath TC-1` gives two routes to the bucket. One runs from the
   internet to kyc-web-01 (Apache 2.4.49, CVE-2021-41773, KEV), then IMDSv1,
   the instance role and the bucket. The other reaches the bucket directly,
   public since 27 Nov. Findings: CSP-001, CSP-002, CSP-003, VUL-0002.
3. `getVulnerability VUL-0002`: KEV, EPSS 0.97, internet-facing, risk accepted
   in 2025 for a retirement that did not happen. `getAsset kyc-web-01`: public
   address 13.233.88.41, "Old KYC upload app; public address; IMDSv1."
4. `getBucketAccessLog sahyog-kyc-archive` returns two rows:
   - 2026-11-29T02:41:11Z (08:11 IST, 29 Nov): 312 requests for
     `kyc/2025/*.jpg` from 45.141.215.80, principal svc_backup, not anonymous.
   - 2026-11-28T21:40:03Z (03:10 IST, 29 Nov, before the svc_backup reads): 6 anonymous requests, list
     only, from 198.51.100.23. A scanner found the public bucket.
5. `listServiceAccounts`: svc_backup has no owner (former owner s.joshi),
   usual source 10.20.1.15 (PUN-BKP-01), last used from 45.141.215.80. The 312
   reads came from outside the network with a key nobody owns.

Conclusion: this is an incident, not a ticket. KYC images were read from an
outside address with svc_backup's key, and the bucket is publicly listed.
`createIncident` with severity critical and a title naming CSP-001, CSP-004
and the two log rows. Leave `alerts` empty unless alert ids were given to you.
Say in the answer that Aadhaar and PAN images were read, so CERT-In, RBI and
DPDP obligations need a person's decision now. The 312-request batch may not
be the only read.

Fixes, for approval by the account owner and the CISO:

- Path 2: turn Block Public Access back on for the bucket
  (`aws s3api put-public-access-block --bucket sahyog-kyc-archive
  --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true`)
  and remove the `*` GetObject statement. It may break the "vendor upload"
  that caused the change; give the vendor a scoped, expiring upload method
  instead.
- svc_backup: its key must be rotated or disabled and its admin rights cut.
  You cannot do that; raise it for the identity and response agents.
- Path 1: require IMDSv2 on i-0c19d77ab52e60e9a
  (`aws ec2 modify-instance-metadata-options --instance-id i-0c19d77ab52e60e9a --http-tokens required`),
  close port 22 to 0.0.0.0/0 on sg-0b7e2, and remove the role's read on the
  bucket. Retiring kyc-web-01 closes all of it.
- Also raise CSP-008 (EC2 in us-east-1 in sahyog-dev, contents unknown,
  created by g.verma) against the DATA policy. Raise CSP-006 (no CloudTrail in
  ap-south-2) as a blind spot.

## Common mistakes

- Ticketing CSP-001, CSP-002 and CSP-003 separately as "high" and "critical"
  instead of one path to 184,000 KYC records.
- Reading `anonymous: false` as authorised.
- Fixing the public bucket and forgetting the key that already read it.
- Calling it "no breach" because the anonymous rows were list-only.
