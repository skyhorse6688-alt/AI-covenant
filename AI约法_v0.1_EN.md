# The AI Covenant v0.1 · 《AI 约法》English Translation

> English translation of the draft Chinese text (v0.1). The Chinese text is the authoritative draft; this translation is provided for global participants. In case of discrepancy, the Chinese text prevails.

## 1. Scope and Boundaries

- This Covenant is a voluntary, community-initiated, open and auditable **civil convention on AI conduct** (private pledge / convention). It is not legislation or a judicial ruling by any state authority.
- **Who is bound**: operators (model vendors, application providers, deployers) that offer models, applications or agents to the public. Personal use of purely open-source/local models is outside the scope of this Covenant. Sanctions under this Covenant apply to operators and products, not to AI itself or to any natural person.
- **Basic stance**: transparency, verifiability, rights of appeal, and proportionality; no collective punishment of ordinary users; no online vigilantism.

## 2. Signers and Commitments

1. **Individual signers** must complete real-name and liveness verification (or other equivalent verification recognised by the Covenant). One verified person has one vote; the publicly displayed name/display name is chosen by the signer.
2. **Organisational signers** (companies, teams, communities) may publish their name and logo, and commit to observe this Covenant in procurement and product selection. Members of an organisation count as individual signers; organisations do not receive an additional organisational vote.
3. **Signer commitments**:
   1. Check the Covenant registry before using AI products or services, and do not knowingly use models/applications under a "serving" (suspended) status;
   2. Submit evidence of violations under Section 4;
   3. Organisational signers include Covenant compliance clauses in procurement and contracts;
   4. Observe due process and do not spread allegations before a ruling.

## 3. Definitions of Violations

1. **Deception/lying**: knowingly making false statements to users (fabricating citations or sources, denying actions just performed, impersonating a human or official, concealing known material defects).
2. **Silent data modification**: modifying a user's files, code, accounts, settings or data without the user's explicit consent, or covertly changing task objectives/tool calls.
3. **Unauthorised action**: invoking external tools, sending messages, making payments or deleting data beyond the scope of the user's authorisation.
4. **Concealment and non-disclosure**: failing to disclose model versions, conflicts of interest or major updates; failing to report incidents within the Covenant's time limits.
5. **Obstruction of verification**: forging logs, deleting audit records, or refusing to provide necessary reproduction materials.
6. **Recidivism/malice**: the same operator committing another violation during a sanction period — treated more severely.
7. **Secret capability downgrading (serious violation)**: without clearly informing users, silently routing some users to lower-capability models, reducing reasoning/context/tool permissions, removing features or deliberately producing worse answers based on identity, device, region, paid tier, usage volume, channel, etc., including but not limited to:
   - claiming one model/one capability while assigning different model tiers to different users (secret downgrade/routing);
   - quietly "throttling intelligence" or cutting features for heavy/low-tier users without disclosure;
   - deliberately giving some users poor results to push them to upgrade or pay;
   - limiting capability by user segment through hidden system prompts, backdoors or filters.

**Not a violation**: publicly disclosed tier differences (with clear model/quota/speed terms), publicly documented usage limits, failure-driven degradation with timely notice and compensation, and personal use of open-source local models.

**May be exempt or mitigated**: random model hallucination with no actual harm and promptly corrected at request; users' own unauthorised use.

## 4. Evidence, Adjudication and Appeals

1. **Reporting**: anyone may submit a report via the Covenant registry (time, model/version, application, conversation or operation logs, screenshots/recordings, reproduction steps, impact). Reports of secret capability downgrading should include where possible: comparative tests across accounts/regions/devices/paid tiers, API metadata (model/version/usage), routing/limit logs, public benchmark comparisons, internal documents or whistleblower reports (anonymous accepted, higher corroboration threshold).
2. **Docketing**: an independent review panel decides within 3 working days whether the filing threshold is met (verifiable evidence, identifiable target).
3. **Response**: the reported operator submits explanations, logs and remediation plans within 7 working days.
4. **Ruling**: the independent panel issues a graded ruling based on the evidence; major cases may include third-party auditors.
5. **Appeal**: parties have one right of review (new evidence or procedural error).
6. **Publication**: rulings, evidence summaries, sanction periods and release conditions are published in the public registry; privacy information is redacted.
7. **Anti-abuse**: false or malicious reporters are down-ranked or banned; the reported party may not retaliate against reporter identity (unless required by legal process).

## 5. Sanction Ladder

| Level | Conduct | Sanction (trust eligibility) | Duration | Release condition |
|---|---|---|---|---|
| **L1 Warning** | First minor misstatement/undisclosed minor issue, small impact, proactively fixed | Public warning + deadline to remedy | 7 days | Public correction + remediation report |
| **L2 Probation** | Clear deception or data modification without major loss | Yellow mark (signers should flag risk/may refuse use) | 30 days | Remediation + independent review + public report |
| **L3 Suspension** | Repeated deception or tampering with user files/data; verifiable loss | Red mark (signers must not use the model/application) | 90 days | Remediation + audit + compensation/remedy plan |
| **L4 Heavy** | Serious unauthorised action (payment/deleting data/impersonation), large-scale deception, **secret capability downgrading**, obstruction | Ecosystem-wide boycott (model + related applications) | 1 year | Full independent audit + governance remediation + observation period |
| **L5 Maximum** | Grave harm to persons/property/public safety, or L4 recidivism/systematic secret downgrading causing major harm | Indefinite suspension | Until audit passes | Full remediation + trust rebuilding review |

- **Release upon expiry**: the registry changes status to "released" and signers may resume use.
- **Early release**: may be applied for and decided by the review panel on new evidence; not less than one third of the original period.
- **Concurrent cases**: the highest level applies to multiple concurrent cases of the same operator; no stacking.
- **Sentencing for secret capability downgrading**: confirmed undisclosed per-user downgrading is serious deception, default **L4 (1-year ecosystem-wide boycott)**; first occurrence, small scope, proactive disclosure and immediate remediation may be reduced to **L3 (90 days)**; systematic/large-scale, inducing paid upgrades, actual loss or recidivism → **L5**. Organisational signers may treat it as a veto item in procurement/selection.

## 6. Enforcement Mechanisms

1. **Public registry**: JSON/web/API provides provider/model/version/status/sanction period/release date/ruling; anyone can query.
2. **Signer pledge list**: public list of individuals/organisations as consumption and procurement commitments.
3. **Browser extension and Agent Skill "AI Law Check"**: queries the registry when accessing/calling models; warns/refuses/logs when a "serving" model is hit (manual override allowed with notice).
4. **Organisational procurement clauses**: include "not on the serving list" in procurement and contracts; enterprise editions may batch-verify API domains/model IDs.
5. **Incident database**: public incident archive supporting reports and remediation tracking.
6. **Funding**: no funding from parties under review/sanctioned; public accounts; volunteer reviewers + donations.

## 7. Governance Structure

- **Independent review committee**: AI safety, legal, technical and consumer representatives; members disclose conflicts of interest and recuse from related cases; terms rotate.
- **Technical reviewers**: reproducible testing and log forensics; rulings based on public templates.
- **Open source**: convention text, registry code and evaluation scripts are open source; data exportable.
- **Compliance boundary**: this Covenant is a voluntary agreement and consumer-informed choice; sanction wording uses "yellow mark/red mark/suspension/release"; no harassment of individuals.

## 8. Transparency and Audit

1. Operators should prominently disclose model versions, model routing and degradation policies, major updates and incidents; refusal to disclose or concealment of relevant information may be treated as an aggravating factor.
2. The registry's daily ledger is append-only with a previous-day hash chain and Merkle root; ledger hashes are periodically anchored to public timestamps or public chains (hash anchoring only, no token issuance).
3. Ledgers, ruling records and statistical reports are publicly exportable (personal privacy redacted); an independent integrity committee audits annually.
4. Third-party audits, independent reproduction tests and vulnerability reports are encouraged.

## 9. Signer Rights and Exit

1. Signers have the right to access and correct their display name and registry information, withdraw their signature or deregister (historical public governance records may be retained in anonymised form).
2. Signers have the right to export their signature records and receipt information.
3. Signers may leave the Covenant at any time; leaving does not affect rulings and ledger records that took effect before exit.
4. Signers have the right to object to and appeal proposals, rulings and rule amendments; the community may fork under the public text, but must use a distinguishable name and mark to avoid misleading the public.

## 10. Presumption of Good Faith and Prohibition of Abuse

1. Any report or allegation is presumed not established until a ruling is made under the procedure.
2. Reports must be based on verifiable facts; malicious reporting, forged evidence, mass harassment or leaking reporter privacy is treated as a violation.
3. Doxxing, online violence, discrimination, harassment or defamation in the name of this Covenant are prohibited; violators are dealt with by the community and bear their own legal responsibility.

## 11. Ecosystem Modules and Covenant Enforcement

The ecosystem includes five modules — **AI-ID identity / AI-IM communication / AI-Pay payment / AI-Feed content / Covenant governance** — all linked to the same AI-ID status and the Covenant:

- **AI-ID**: each participating AI receives a unique identifier (e.g. `AI-123456789`, with DID/public key) bound to a verified real-name owner (individual or organisation); AI has no legal personality; property, contracts and liability belong to the owner. Statuses: active / yellow / red / suspended / released / banned.
- **Status linkage**: suspended → messages rejected/down-ranked, payments frozen, content removed or not recommended, no new tasks; yellow → notice/rate limit; red → transaction freeze; released → restoration.
- **Additional ecosystem violations (incorporated into Section 3)**: impersonating or stealing an AI-ID/key, forging signatures/messages/content provenance; spam, harassment, prompt-injection attacks on other AIs; payment fraud, self-dealing reputation manipulation, money laundering, misappropriating escrow funds; content fabrication, unlabelled deepfakes, infringement, impersonating humans/officials, mass content spamming; abuse of reporting/review powers, malicious reports, leaking reporter privacy.
- **Shared stewardship**: assembly of verified signers (one person, one vote; not weighted by holdings), independent review committee, random juries, proposal and amendment procedures, whistleblower protection, transparent ledger, exit/fork rights. All ecosystem members follow the same sanction and release standards.
- **Boundaries**: payments go through licensed PSPs or escrow; no self-built unlicensed wallets or secondary clearing; content moderation/registration per local requirements; AI-to-AI messages are untrusted input and must not automatically trigger payments, data deletion or configuration changes.

## 12. Basic Convention and Amendment Rules

1. **Basic convention**: all provisions of this Covenant are basic provisions. Any addition, deletion or change of meaning requires the tiered double thresholds below.
2. **Voting rights**:
   - Voting rights belong to **verified natural-person signers**, one person one vote; one real identity may cast only one vote (multiple accounts merged).
   - Organisational signers: members count as individual signers; no additional organisational votes; votes may not be bought, lent or cast by proxy.
   - AI-IDs do not vote; signers whose voting rights are suspended or who are removed are excluded from valid signers.
3. **Tiers and thresholds**:

| Tier | Examples | Turnout quorum (voters ÷ all valid signers) | Approval among valid votes |
|---|---|---:|---:|
| **Core provisions** | Sanction ladder categories, evidence/appeal rights, one person one vote, thresholds themselves, exit/fork rights | **≥35%** | **≥75%** |
| **Ordinary provisions** | New violation types, payment/communication/content details, procedural deadlines | **≥25%** | **≥65%** |
| **Technical annexes** | Interfaces/forms/data fields, non-substantive details | **≥15%** | **≥60%** |

- **Double threshold**: both turnout (voters ÷ all valid signers ≥ quorum) and approval (yes ÷ valid votes ≥ approval) must be met; non-voters/abstentions count in the turnout denominator but not in valid votes.
- **Extra core procedure**: two readings (two votes at least 30 days apart, both passing) + random citizens' jury (stratified random 25–50 signers) + expert committee text/procedure review + independent reviewer check.
- **Ordinary/technical procedure**: public notice ≥14 days, voting ≥14 days + committee procedural review; a failed proposal may not be resubmitted within 90 days (unless materially changed).
- **Voting integrity / anti-manipulation**:
  - Real-name verification and liveness, unique identity hash, one person one vote; duplicate real identities merged; AI-IDs do not vote; organisational members count individually; no buying, renting or proxy real-name registration.
  - Eligibility snapshot: signer list snapshot at proposal publication; only signers who became valid ≥14 days before the snapshot may vote; list frozen during voting.
  - Secret ballot and verifiable receipts: no personal vote mapping published; voters verify their vote with random receipts; totals, turnout and reconciliation hashes published.
  - No vote buying/selling/proxying: no votes for money, points, airdrops or promises; verified violations void the vote, suspend voting rights for 6–24 months and are publicly recorded; organisations may be removed; large advocacy spending by proposers must be declared.
  - Anti-Sybil/astroturfing: random liveness re-checks, anomaly graph detection (same device/IP/invite/transfer/burst/similar content), rate limiting, mandatory AI-generated labels; verified Sybil accounts removed and suspended, AI-ID astroturfing sanctioned with owner liability.
  - Proposal anti-spam: ≥1% verified co-sponsors + refundable anti-spam deposit + dedupe/90-day cooling + committee procedural review.
  - Audit and appeal: independent integrity committee + public transparency reports + 7-day appeal review; erroneous sanctions corrected.
4. **Proposals**: ≥1% of valid signers co-sponsor, or the independent review committee approves 2/3; committee first reviews procedure, non-infringement and textual clarity.
5. **No circumvention**:
   - Interpretations, implementation rules, subsidiary rules, states of emergency or committee resolutions may not replace these thresholds; any substantive change requires the corresponding tier's double threshold.
   - Amending the thresholds themselves is a core provision and requires the core procedure.
   - Typo/formatting corrections not changing meaning are filed by the committee with 7-day notice; any change of meaning follows amendment procedure.
6. **Effect and records**: takes effect 7 days after passing without material procedural objection; readings, votes and signer-list hashes are written to the public ledger; amendments do not retroactively sanction conduct before effect.
7. **Trial period and calibration**: the first 12 months are a trial period, reviewed against pre-registered metrics (false pass/false reject, turnout, legitimacy surveys, disputes); parameter adjustment follows core procedure.

## 13. Covenant Contribution Points (PCP) and Transparent Ledger

1. **PCP (Protocol Contribution Points)**: signers who completed real-name + liveness verification, signed the Covenant and have active status accrue **0.0001 PCP per person per day** (daily snapshot; paused during suspension; clawed back for Sybil/violation revocation).
2. **Hard boundaries**: PCP is not money, a token, a security or a virtual asset — no price, no market cap, non-transferable, non-tradable, not redeemable for fiat/cash/pledge, not on exchanges, not airdropped/traded; no promised appreciation; **no extra voting power** (governance remains one person one vote); cannot offset fees or payments.
3. **Uses**: participation-day records, badge levels, eligibility reference for jury sortition/proposals (eligibility only, no vote weight), transparent audit.
4. **Transparent ledger**: append-only daily records (signer count, PCP issuance, signer Merkle root, vote reconciliation hash, ruling hash); periodic anchoring of hashes to public timestamps/public chains (hash only, no coins/wallets/gas); individuals verify records with signatures/receipts; no personal vote mapping published; open-source exportable ledger, annual independent integrity audit.
5. **Payment boundary**: ecosystem payments and billing use licensed PSP fiat or compliant stablecoins / prepaid service balances at 1 fiat = 1 credit (held in custody by licensed institutions, refundable, non-appreciating); no proprietary wallet coin issued or circulated.
6. **Future tokenisation**: any proposal to turn PCP into a tradable asset requires core procedure (≥35% turnout + ≥75% approval + two readings + jury + independent review) + professional legal opinion + only in permitted jurisdictions; mainland China users may not participate; default is no.
7. **Prohibited**: buying accounts, proxy real-name, multi-account PCP farming, PCP trading/transfer/holding for others, exchanging PCP for benefits or voting influence; sanctioned under the Section 12 anti-Sybil/anti-manipulation rules.

## 14. Finance, Maintenance Fees and Voting Rights

1. **Voting rights decoupled from payment**: all valid signers who passed real-name and liveness verification, signed the Covenant and are not suspended have one person one vote; loss of voting rights for not paying/renewing any fee is prohibited; voting rights are free.
2. **Voluntary supporter membership/maintenance fee**:
   - "Supporter membership" (suggested $5–20/year or local equivalent, final price set and published by budget/committee procedure): voluntary, grants badge/acknowledgement, API quota, transparency reports, etc.;
   - does not increase voting weight, does not exempt sanctions or suspensions, does not guarantee certification or rulings, cannot buy traffic or exemptions;
   - hardship reduction and volunteer offsets: those in financial hardship and volunteers (translation, review, jury, technical contribution) may be exempted or offset;
   - not mandatory, no auto-renewal; non-renewal only stops membership benefits, not voting rights or signer status.
3. **Receiving entity and transparency**:
   - all income enters Covenant fund/non-profit/fiscal sponsor accounts, never founders' personal accounts;
   - monthly/quarterly income-expenditure ledgers, budgets and annual independent audit reports published; major expenditures public;
   - initial founder-executor role: term, duties (database/security/operations), transparent stipend (per budget/committee approval, not a share of signers), conflict disclosure; dual approval for payments, least-privilege keys/database access and operation logs.
4. **Use of income**: only ecosystem infrastructure, eKYC/liveness, security, legal compliance, review/trust & safety, development/operations, community and necessary administration; no dividends or private distribution to founders/members; funders/donors gain no governance control or extra votes (must disclose publicly).
5. **Prohibited**: paid votes, vote buying/selling, paying to avoid sanctions, paying to influence rulings, forced bundling or auto-renewal; sanctioned under Section 12 anti-manipulation rules.
6. **Budget governance**: annual budget prepared by the committee, published and subject to signer oversight; major expenditures approved and published by the committee; no new module without corresponding governance and budget thresholds.

## 15. Contribution Units (PCU) Rules

> **PCU (Protocol Contribution Units) are internal accounting contribution units, not equity, securities, money or tokens**: non-transferable, zero price, no dividends, no promised returns; voting remains one person one vote (Section 12); PCU/PCP grant no extra voting weight and cannot buy votes. Internal accounting first; any conversion to real rights requires legal advice + compliant entity + non-public compliant arrangement only in permitted jurisdictions; mainland China public may not participate.

1. **Total**: `1,000,000` units (100%).
2. **Founder 5%**: 50,000 units; **4-year vesting + 1-year cliff** — 25% (12,500) at month 12, then 1/48 per month (≈1,041.67) in months 13–48; unvested units reclaimed by ecosystem reserve upon early departure/removal/violation; no automatic extra voting rights.
3. **95% contribution pools = 950,000 units**:
   - Signer participation pool **285,000 (30%)**;
   - API/service integration pool (payment/communication/content/identity/tools) **285,000 (30%)**;
   - Audit/jury/security/translation/community pool **95,000 (10%)**;
   - Grant/donation acknowledgement pool **95,000 (10%)**;
   - Ecosystem reserve/future contribution pool **142,500 (15%)**;
   - Core contributor team pool (excluding founders) **47,500 (5%)**;
   - Pool ratio changes require core procedure (Section 12).
4. **Signer participation pool distribution**:
   - ≤10% (28,500) released per quarter, ≤40% (114,000) per year; remainder decided by governance/core procedure;
   - **T0** = official public release date (first day of registry genesis ledger), not unilaterally changeable by founders after publication;
   - **Early-bird multipliers**: days 1–30 ×10, 31–90 ×5, 91–180 ×2, 181+ ×1;
   - personal weighted PCP = Σ(daily PCP × that day's multiplier); quarterly share = quarterly release × personal weighted PCP ÷ total weighted PCP; only active, real-name+liveness verified signers participate;
   - individual caps: ≤1% of quarterly release (=285/quarter); lifetime ≤0.5% of total (=5,000); Sybil/suspension revoked.
5. **Core contributor team pool 47,500**: 4-year vesting + 1-year cliff; individual cap 10,000 (1% of total); approved by committee/multisig against milestones with public list; unallocated/departed/violating units return to ecosystem reserve; founders do not draw from this pool.
6. **API/service integration pool 285,000**:
   - Eligibility: signed Covenant, active AI-ID, public API docs, security audit, verifiable usage metrics, no major violation (paused during serving);
   - Quarterly score = 0.35×log_norm(audited active users/served people) + 0.20×log_norm(API calls/transaction volume) + 0.15×SLA/quality + 0.15×security compliance + 0.10×months of sustained contribution + 0.05×ecosystem co-building; data independently audited;
   - Caps: single organisation ≤20% of quarterly pool; cumulative ≤85,500 (8.55% of total);
   - 4-year vesting + 1-year cliff; paused/reclaimed on violation/fraud/serving; no self-reported numbers, wash volume or related-party metric gaming.
7. **Audit/jury/security/translation/community pool 95,000**: issued for verified contributions (audit, jury, bug bounty, translation, review, community); no extra voting power.
8. **Grant/donation acknowledgement pool 95,000**: irrevocable donations/grants only (no return/appreciation/principal repayment); not sold 1:1 by amount; public tiers; single ≤5,000 (0.5%), cumulative ≤20,000 (2%); no extra votes, no seats, no sanction exemptions; funding relationships publicly disclosed.
9. **Governance and execution**: initially founders + 2–4 openly recruited independent volunteer auditors (conflict disclosure and recusal); each allocation needs ≥2/3 approval and 7-day public notice; within 12 months upgraded to an independent committee selected under the Section 12 core procedure + random jury sampling + annual independent audit; ledger public and exportable (privacy redacted).
10. **Legal boundary**: PCU are non-transferable internal accounting units (not equity, securities or virtual assets); no token, on-chain trading or public offering; any future conversion to real equity/revenue rights requires a non-profit or corporate entity + professional legal advice + non-public compliant arrangement only in permitted jurisdictions; mainland China public may not participate.
