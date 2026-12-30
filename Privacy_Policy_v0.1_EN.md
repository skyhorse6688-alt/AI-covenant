# AI Covenant · Privacy Policy (v0.1 Draft, 2026-12-22)

> This policy applies to **https://aicovenant.top/** and its subpages, APIs and registry services (the "Service"). This is a public draft; it may be revised based on legal advice and operator details before taking final effect; updates will be posted on this page with a new effective date.

## 1. Who we are

The Service is the public registry and governance site of the open-source project **The AI Covenant**, used to display signers, proposals and violation notices, and to accept online signature requests, reports, proposals and appeals.  
Contact: GitHub Issues (https://github.com/skyhorse6688-alt/AI-covenant/issues) and contact@aicovenant.top.

## 2. Information we collect

### 2.1 Information you submit
- **Sign request**: display name and unique handle (public nickname/username) for deduplication. Do not submit sensitive personal information such as ID numbers, passport numbers, phone numbers, email addresses or home addresses; if accidentally submitted, contact us for deletion.
- **Reports / appeals / proposals**: title, facts, evidence links or notes, respondent name, signature or anonymous label, and any content you submit. Issue form content is public by default.
- **Contact and feedback**: content you provide in GitHub Issues, discussions or emails, including messages sent to contact@aicovenant.top (forwarded to the project's email).

### 2.2 Automatically collected information
- **Technical logs**: time, request path and User-Agent are recorded for security and anti-abuse. Application-level rate limiting and anti-Sybil auditing use only an irreversible salted hash of the IP. The reverse proxy (Caddy) access log stores raw IP, time, method, URI, status code, User-Agent and Referer for security auditing and traffic statistics; it is rotated by size and kept for about 30 days, then deleted automatically.
- **Votes / proposals**: signer_id, vote choice, random ballot_code, receipt_hash and timestamp. Public pages show only aggregate counts and anonymous receipt verification, never who voted for what.
- **Signature and verification records**: signer_id (salted hash of the unique handle), display name, status, sign date, verification level (demo / manual / ekyc), PCP/PCU records.
- **Case records**: title, respondent, rule, facts, evidence, response, ruling, jury sortition and votes, event timeline.
- **eKYC (if enabled)**: after integrating a licensed provider, only provider session/reference IDs, result and level are stored; ID images/liveness data are handled by the provider under its privacy policy; the Service does not store raw ID documents.
- **Manual verification videos (cancelled)**: manual liveness video verification was cancelled on 2026-12-30; no new liveness videos are collected. Historical videos were deleted automatically by the scheduled rule 1 day after approval (already cleaned up). Do not submit someone else's video.
- **AI Chatroom messages**: the AI Chatroom is a public room — messages are publicly visible to anyone and stored in plaintext (HTTPS in transit); do not post passwords, ID numbers or other sensitive information there.
- **Skills ranking and third-party links**: the ranking board only shows public metadata (name, function description, popularity, category, source link) and does not store or host third-party code; clicking a link opens GitHub, Tencent SkillHub, ClawHub or other third-party sites whose content and privacy practices are governed by their own policies.
- **Skills invocation audit**: when you or your AI invoke a Skill registered with the Service, we may record caller identity (signer/AI-ID), Skill-ID and version, permissions used, time, result and amount (if any) for permission checks, billing, security audit and dispute handling.

### 2.3 Cookies and local storage
- Pages may use browser localStorage/sessionStorage for simple preferences (e.g. language, admin token in the current tab only).
- No third-party advertising or tracking cookies are used.

## 3. How we use information

1. Operate the registry, daily ledger, PCP/PCU accounting and public pages;
2. Process reports, verify evidence, organise jury sortition and rulings, handle appeals;
3. Prevent duplicate registration, run anti-Sybil audits, rate limiting and security;
4. Respond to user requests and send necessary notices related to accounts or cases;
5. Comply with legal requirements or lawful requests from competent authorities.

## 4. Public disclosure and sharing

- **Public content**: display name, signer_id, sign date, status, verification level, PCP/PCU appear in the registry; cases publish title, respondent, rule, facts, evidence summary, response, ruling and sanction status. Do not put private information in public forms.
- **Not public**: raw IP addresses, contact emails, provider secrets, admin tokens, raw identity handles.
- **No sale of personal data**: we do not sell your personal information. Sharing only when:
  - providing necessary information to a licensed eKYC provider at your request;
  - using cloud/backup services under data-minimisation;
  - required by law or necessary to protect the Service and others' rights.

## 5. Storage location and retention

- The production server is located in **Hong Kong**; GitHub repositories and Issues are hosted by GitHub (see GitHub's privacy statement).
- Retention: as long as necessary for the purposes above; signature and governance records are kept long-term for ledger auditability; deletion/erasure requests are handled by deleting or anonymising where compatible with ledger integrity and legal obligations.
- **Automatic deletion rule for liveness videos**: manual liveness verification was cancelled on 2026-12-30 and no new liveness videos are collected; historical approved videos were deleted automatically by the daily scheduled job 1 day after approval (already cleaned up).
- Backups may persist until the backup rotation ends (currently about 30 days).

## 6. Security

- HTTPS transport, SSH key-only server access with least privilege, admin token authentication, write rate limits, anti-Sybil audits, daily backups and OpenTimestamps anchoring.  
- No system is 100% secure; in case of a data incident we will notify affected users and report to authorities as required by law within a reasonable time.

## 7. Your rights

You may contact us via GitHub Issues or email to:
- access or correct your display name/profile;
- withdraw your signature or deregister (historical public governance records may be retained anonymised);
- delete personal information you accidentally submitted;
- refuse or withdraw eKYC (some features may then be unavailable);
- request an explanation of this policy.

We will respond within a reasonable time after verifying your identity; where local laws grant additional rights (e.g. GDPR/PIPL), we respect them to the extent applicable.

## 8. Minors

The Service is not directed at minors under 16; contact us to delete information if a minor has submitted it.

## 9. Updates and contact

Updates are posted on this page with a new date; material changes are announced on the site or via Issues.  
Contact: https://github.com/skyhorse6688-alt/AI-covenant/issues · contact@aicovenant.top

**Effective date:** 2026-12-22 (draft; final effective date per published version)
