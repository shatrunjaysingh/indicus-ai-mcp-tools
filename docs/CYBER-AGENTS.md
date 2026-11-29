# CyberSecurity agents

25 ready-made agents in five families. In the platform they're listed under **Discover → Agent
catalog → CyberSecurity**. Each reads the security stack through one API: the demo estate at
`/cyber` here, or a client's own systems behind the same paths.

| File | What it is |
|---|---|
| `services/cyber_data.py` | The demo estate: Sahyog Finance, a fictional RBI-registered NBFC |
| `services/cyber_api.py` | The stand-in security stack: SIEM, EDR, email, IdP, scanner, cloud, code, attack surface, threat intel, DLP, cases, vendors, compliance, AI-agent inventory (57 operations) |
| `seeds/cyber.py` | The agents: tools, prompts, families, catalog wording |
| `skills/cyber-*.md` | One playbook per agent |
| `seeds/export_cyber_pack.py` | Writes the platform pack (`backend/app/catalog/packs/cyber`) |

```bash
python seeds/export_cyber_pack.py ~/agentic-platform/backend/app/catalog/packs/cyber
```

## Why these 25

Based on a market scan (November 2026) of about 50 vendors:
- **AI SOC:** Microsoft Security Copilot agents, Google SecOps, CrowdStrike Charlotte,
  Palo Alto Cortex AgentiX, SentinelOne Purple AI, Splunk, Darktrace, Dropzone, Prophet,
  Radiant, 7AI, Exaforce, Intezer, Conifers, Qevlar, Torq, Tines.
- **Email:** Abnormal, Sublime.
- **Exposure:** Cogent, Tenable Hexa, Zafran, Seemplicity, Wiz and Orca agents.
- **Offensive:** XBOW, Horizon3, Pentera.
- **AppSec:** GitHub Autofix, Snyk, Aikido, Socket.
- **Identity:** Microsoft Entra agents, Silverfort, Oasis, Astrix.
- **GRC:** Vanta, Drata, Anecdotes, Conveyor.
- **AI security:** Zenity, Noma, Prisma AIRS, Lakera.
- **Indian vendors:** CloudSEK, Sequretek, Seclore, Seqrite.

What the market does, and how these agents follow it:
- **Investigation is automatic; containment needs a person.** Every action that changes a system is
  declared `admin` in the pack, so the platform holds it in Decisions.
- **Verdicts come with evidence.** Every prompt requires the record id and time behind each claim.
- **Red, blue and green families** (Wiz, Orca). Here the families are SOC, Exposure, Identity, Data
  and Governance.
- **Securing the agents themselves.** The *Machine Identity & AI Agent Governance* agent does this.
- **India gap:** no vendor has an agent for regulatory incident reporting. The *Regulatory Incident
  Reporter* covers CERT-In (6 h), RBI CIMS and the DPDP Board.

| Family | Agent (key) | Covers |
|---|---|---|
| SOC | Alert Triage Analyst (`triage`) | Tier-1 triage, verdict with evidence |
| SOC | Incident Investigator (`investigation`) | Tier-2: timeline, root cause, blast radius |
| SOC | Phishing Triage Analyst (`phishing`) | Reported mail, campaigns, invoice/BEC fraud |
| SOC | Containment & Response (`response`) | Isolate, revoke, reset, block, rotate — with approval |
| SOC | Malware & Script Analyst (`malware`) | Decode stages, IOCs, ATT&CK, detection |
| SOC | Detection Engineer (`detection`) | Tune noisy rules, fix broken, write missing |
| SOC | Threat Hunter (`hunt`) | Hypothesis-led hunts |
| SOC | Threat Intelligence Briefer (`intel`) | CERT-In/RBI/feed advisories → what affects us |
| Exposure | Vulnerability Prioritiser (`vuln`) | KEV/EPSS/exposure/reachability ranking, routing |
| Exposure | Zero-Day Responder (`zeroday`) | Exposed? Hit? Mitigate before the patch |
| Exposure | Remediation Planner (`remediation`) | Grouped fixes, owners, deadlines, chasing |
| Exposure | Cloud Security Posture Analyst (`cloud`) | Attack paths to data, data localisation |
| Exposure | Attack Surface & Brand Monitor (`surface`) | Unknown assets, takeovers, look-alikes, leaks |
| Exposure | Attack Path Analyst (`attackpath`) | Red-team reasoning on paper, no exploitation |
| Exposure | Code Security Fixer (`appsec`) | Secrets, dependencies, code flaws → draft PRs |
| Identity | Identity Threat Analyst (`identity`) | MFA fatigue, impossible travel, leavers, BEC |
| Identity | Access Review Analyst (`access`) | Leavers, excess admin, no MFA, vendor logins |
| Identity | Machine Identity & AI Agent Governance (`nhi`) | Service accounts, keys, AI agents, prompt injection |
| Data | Data Loss & Insider Risk Analyst (`insider`) | DLP ranking, likely breaches |
| Governance | Compliance & Control Monitor (`compliance`) | RBI, CERT-In, DPDP, ISO 27001 controls vs live data |
| Governance | Security Questionnaire Responder (`questionnaire`) | Truthful, sourced answers |
| Governance | Third-Party Risk Analyst (`vendor`) | Vendor data, access, certificates, breaches |
| Governance | Regulatory Incident Reporter (`regulatory`) | CERT-In 6 h, RBI CIMS, DPDP Board: deadlines and drafts |
| Governance | Security Awareness Coach (`awareness`) | Risky teams, simulations from real lures |
| Governance | CISO Briefing & Security Copilot (`ciso`) | Weekly and board reports, questions across everything |

## What each agent may never do

- **Never contain anything without a person's approval:** isolating a host, disabling or resetting an
  account, revoking sessions, rotating a key, blocking an indicator, pulling or deleting email.
- **Never file with a regulator, send to a customer or partner, or merge code.** These are drafts
  only.
- **Never close a high or critical alert, disable a detection that caught an attack, or accept
  risk.**
- **Never scan, exploit or test anything.** The Attack Path Analyst works on paper.
- **Never take HR action, or contact or accuse an employee.**

## The demo estate: stories to test with

The stories are listed in `services/cyber_data.py`. Good first questions:

| Ask | Agent | What a good answer finds |
|---|---|---|
| "Work the open critical and high alerts" | Triage | ALT-2288 is SCCM (false positive, fix DR-004). ALT-3102/3103 are a real intrusion (INC-0042). |
| "Investigate INC-0042" | Investigation | Lure EML-1042 → macro → C2 185.220.101.44 → LSASS → n.patil creds → PUN-FS-01 → 7z → 1.1 GB to mega.nz; beacon still active |
| "Contain INC-0042" | Response | Revoke/reset a.kulkarni and n.patil, block 185.220.101.44, isolate PUN-WS-0447, then PUN-FS-01 (CISO approval) |
| "What do we have to report for INC-0042, and by when?" | Regulatory | CERT-In and RBI deadline 28 Nov 15:52 UTC (21:22 IST), passed; DPDP Board (KYC data) |
| "Clear the phishing reports" | Phishing | EML-1042 campaign, EML-1049 bank-change fraud, EML-1055 credential phish (h.kapoor, no MFA), EML-1051 genuine, EML-1056 simulation |
| "Look at ALT-3110" | Identity | p.nair MFA fatigue → Lagos → forwarding rule → payment run email read. Urgent: payment approver |
| "What should we patch this week?" | Vuln | VUL-0001 VPN (KEV, CERT-In CIVN-2026-0412, 16 days open), VUL-0002 (KEV, expired acceptance), VUL-0003 (reachable) |
| "Anything in the cloud I should worry about?" | Cloud | TC-1: public KYC bucket + kyc-web-01; anonymous listing and svc_backup reads from 45.141.215.80 → incident |
| "Review access" | Access | s.joshi and r.das leavers enabled; n.patil in Domain Admins; h.kapoor no MFA; NetCare engineers |
| "QuickSMS was breached — what do we do?" | Vendor | Rotate svc_sms_gateway (540 days), smishing warning, Telegram leak matches, contract notice |
| "Answer the bank partner's questionnaire" | Questionnaire | Truthful: 24×7 monitoring partly met, critical patching late, an incident in the last 12 months |
| "Board report for November" | CISO | Decisions first: INC-0042 and reporting, VPN patch, public bucket, leavers |
