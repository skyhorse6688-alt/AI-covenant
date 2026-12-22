# AI Covenant · Publication and Appeal Rules (v0.1 Draft, 2026-12-22)

> Applies to the **case intake, evidence review, public notice, rulings and appeals** of the AI Covenant registry.  
> Goal: make the public list transparent and auditable while preventing misuse for rumour-mongering, defamation or personal attacks.

## 1. Basic Principles

1. **Review before publication**: reports enter `docket` (pending review) and are **not published as established facts**; only after meeting the evidence threshold and after response/review do they enter notice, ruling and sanction status.
2. **Procedural transparency**: case numbers, status changes (docket → answered → serving/dismissed → released and appeal process) and rulings are public, with privacy information redacted.
3. **Right to respond**: reported parties have a **right of response** (recorded as answer on the case page / submitted via Issue) and may appeal rulings.
4. **Evidence first**: decisions rely on verifiable evidence, not public opinion, anonymous rumours or sentiment.
5. **No collective punishment**: a violation targets only the sanctioned product/operator; personal information of related natural persons is not published.

## 2. Case Status and Public Scope

| Status | Meaning | Public content |
|---|---|---|
| `docket` | Submitted, awaiting review/supplementary evidence | Case number, title, respondent, rule, facts, evidence notes, status |
| `answered` | Respondent submitted a response | Above + response |
| `serving` | Ruling effective / trust-eligibility suspension | Sanction level L1–L5, start/end dates, ruling summary, jury/review info |
| `appealed` | Appeal under review | Appeal summary and status |
| `dismissed` | Dismissed/not established | Dismissal reason and status |
| `released` | Sanction served/remediation passed | Release date and notes |

**Not published or redacted**: reporter contact details, passwords, order numbers, ID numbers, third-party privacy in unredacted screenshots, and any privacy unrelated to the case.

## 3. Evidence Thresholds and Grading

Per the evidence grading tools (`evidence-grade` / `case-evidence`):

- **Grade A**: comparative tests across ≥2 accounts/plans/regions + API metadata (model/usage/system_fingerprint) + same prompt repeated ≥3 times + blind review/third-party verification or operator public commitment screenshots. Supports L4/L5 rulings (still subject to independent review).
- **Grade B**: at least 1 account + ≥2 repeats + one of metadata/blind review/public commitment. May be docketed; default supports L3; upgrading to A-grade evidence may elevate to L4.
- **Grade C**: insufficient evidence, returned for supplementation or recorded as a lead only; **must not enter the public serving list**.

Publication requires at least **Grade B**; Grade C leads may be kept in internal/redacted leads only, without naming.

## 4. Reporting and Intake

1. Reports may be submitted via the site `/cases.html` (or backend) or GitHub Issue (`[举报]` template).
2. Intake review: maintainers/reviewers check evidence and format; obviously malicious, duplicate, defamatory, privacy-invading or non-AI-related reports may be dismissed or require supplementation.
3. The reported party has a reasonable time to respond (suggested at least 7 days unless urgent); responses are recorded in the case event timeline.
4. After intake, a **jury sortition** is drawn from active signers who signed at least 14 days before; jurors declare conflicts and recuse where necessary, with replacement sortition.

## 5. Rulings and Sanctions

1. Jurors vote independently (`guilty`/`not_guilty`; guilty votes include a suggested level L1–L5); a guilty outcome requires more than half of non-recused jurors, otherwise dismissal/pending.
2. Sanction levels L1–L5 correspond to trust-eligibility suspension: L1 7 days, L2 30 days, L3 90 days, L4 1 year, L5 until an independent audit passes; **sanctions target operators/products, not AI itself or natural persons**.
3. "Secret capability downgrading" is treated as serious by default (L4; L3 for minor proactive disclosure/remediation; L5 for systematic harm or recidivism).
4. After the ruling takes effect the case enters `serving` and is published; after expiry or verified remediation, `case-release` → `released`.

## 6. Appeals and Review

1. **Who may appeal**: reported parties, reporters, and directly interested parties.
2. **Deadline**: within 30 days after the ruling/dismissal is published (extensions may be requested with reasons for new evidence).
3. **How**: via the `[申诉]` Issue template or case page, stating case number, appellant, grounds and new evidence.
4. **Review decisions** by an independent review panel (or re-drawn jury):
   - `uphold` — maintain the original ruling;
   - `overturn` — reverse/dismiss (case becomes `dismissed` and a public correction is issued);
   - `remand` — remand for re-hearing (back to `docket`, original jury cleared and re-drawn).
5. Review results and reasons are recorded in the case timeline and published.

## 7. Correction, Removal and Malicious Reports

1. If public content is proven factually wrong, privacy-leaking or infringing, it will be corrected or removed/redacted within a reasonable time after verification, with a correction note on the case page.
2. Malicious reports, forged evidence, mass harassment or vote manipulation may be dismissed, restrict submission, and be sanctioned against related accounts per the Covenant.
3. Reported parties who believe content is false may request review via Issue or appeal; review does not suspend existing procedures but may be marked "under dispute".

## 8. Privacy and Security

1. Do not submit email, phone numbers, ID numbers, home addresses or third-party privacy in unredacted screenshots in public forms.
2. Privacy evidence needed in reports should be redacted first; originals, if necessary, are submitted via controlled channels and retained for the shortest period.
3. Operational logs store only salted IP hashes, interface events and access statistics for rate limiting and anti-abuse audits; they are not public content.

## 9. Updates and Contact

Updates are posted on this page with a date; material changes are announced on the site.  
Contact: https://github.com/skyhorse6688-alt/AI-covenant/issues · contact@aicovenant.top

**Effective date:** 2026-12-22 (draft; per published version)
