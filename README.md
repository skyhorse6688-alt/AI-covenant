# AI 约法 · The AI Covenant

> **正式站点：https://aicovenant.top/**（试运行；GitHub Pages 已跳转至正式站）
> **给每个 AI 一个身份证。**  
> AI 撒谎、偷偷改数据、后台暗降智 → 上「服刑名单」；所有签署者拒绝使用，直到刑满释放。

[![Status](https://img.shields.io/badge/status-Phase%200%20MVP-blue)](#roadmap)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![No Token](https://img.shields.io/badge/token-none%20·%20not%20a%20coin-black)](#-我们不做什么)
[![PRs](https://img.shields.io/badge/PRs-welcome-brightgreen)](#contributing)

**AI 约法（The AI Covenant）** 是一个开放、可审计的民间 AI 行为公约与信任基础设施：给每个 AI/应用分配可验证的 **AI-ID**，记录违规、裁决、处罚与释放；签署者用集体拒用（抵制）迫使运营方整改。  
它不是国家立法，不发行代币，不承诺投资回报。

![AI 约法 落地页](docs/screenshots/landing.png)

---

## ✨ 这是什么

- **AI-ID（类似 QQ 号的身份证）**：`AI-123456789` + 公钥 + 实名责任主体（owner）+ 公约状态（active / 黄标 / 红标 / 服刑 / 释放 / 封禁）。
- **违规与处罚**：撒谎、后台暗改数据、越权操作、后台差别降智（暗降能力）、冒充身份等 → L1–L5 处罚（警告 → 黄标 → 红标 → 全域抵制 → 无限期停权），刑满释放须整改+审计。
- **公开登记处**：签署者、日账本（Merkle root + 哈希链）、PCP/PCU 记录全部公开可导出、可验证。
- **一人一票**：实名+活体验证的签署者一人一票（免费，与付费脱钩）；修订采用**分层双门槛**（核心 ≥35% 参与且 ≥75% 赞成 + 两读/陪审/独立审查；普通 ≥25%+≥65%；技术 ≥15%+≥60%）。
- **反操纵**：实名+活体唯一哈希、资格快照、秘密投票+可验证票据、反买票/水军/女巫、独立完整性委员会与透明度报告。
- **AI 生态模块（规划中）**：AI-ID 身份 → AI-IM 通信 → AI-Pay 托管支付（持牌 PSP）→ AI-Feed 自媒体 → 手机 OS Agent 信任层。
- **贡献份额 PCU**：内部记账的贡献份额（**不是股权/证券/虚拟资产，不可转让/无价格/不承诺回报**）；总量 1,000,000 份，发起人 5%（4 年 vesting+1 年 cliff），95% 按签署者/API 接入/审计/资助/储备/团队分配。
- **公约贡献分 PCP**：每 active 签署者每日 0.0001 PCP（仅记录分，不可交易、不增投票权）。

## 🚀 快速开始（本地 Phase 0）

要求：Windows + Python 3.11+（标准库即可，无需 pip 安装）。

```powershell
cd D:\workflow\ai-law
python -X utf8 portal.py
# 浏览器打开 http://127.0.0.1:8765/
```

命令行：

```powershell
python -X utf8 ai_law.py init-db
python -X utf8 ai_law.py signer-add --display-name "Alice" --real-id "demo-alice"
python -X utf8 ai_law.py daily-run --export
python -X utf8 ai_law.py verify-ledger
python -X utf8 ai_law.py export
```

页面：

- `http://127.0.0.1:8765/` — 对外签署页 / 公约落地页（含签署表单）
- `http://127.0.0.1:8765/registry.html` — 登记处（签署者、PCP/PCU、日账本）
- `http://127.0.0.1:8765/vote.html` — 提案与秘密投票（查看提案/投票/ballot_code 验票）
- `http://127.0.0.1:8765/cases.html` — 服刑名单 / 违规裁决（公开案件列表 + 举报表单）
- `http://127.0.0.1:8765/convention.html` — 《AI 约法》全文

> ⚠️ Phase 0 为演示：`real_id` 只做本地盐哈希，不是真实 KYC/活体；请勿填真实证件号。正式实名+活体在 Phase 1 接入。

### 浏览器扩展：AI Law Check

`extension/` 是 Chrome/Edge MV3 扩展（v0.2）：查看登记处、查询签署者状态/PCP/PCU、日账本哈希；显示服刑中/案件数与最近案件；查询签署者或案件（被举报方/标题/规则）；**当前标签页域名命中服刑名单被举报方时弹出红色警示**；提供「举报违规」入口（`cases.html#report`）。  
安装：`chrome://extensions/` → 开发者模式 → 加载已解压的扩展程序 → 选择 `extension/` 文件夹（详见 `extension/README.md`）。
打包分发：`python -X utf8 package_extension.py` → 生成 `dist/ai-law-check-v0.2.0.zip`（解压后加载文件夹，用于发给别人安装）。  
GitHub Release 资产（可直接下载安装）：https://github.com/skyhorse6688-alt/AI-covenant/releases/tag/ai-law-check-v0.2.0 （`ai-law-check-v0.2.0.zip`，SHA-256 见 release 说明）。

### 贡献份额 / 治理命令

```powershell
python -X utf8 ai_law.py pcu-status
python -X utf8 ai_law.py pcu-vesting --date 2027-12-22
python -X utf8 ai_law.py pcu-distribute-signers --date 2026-12-22
python -X utf8 ai_law.py pcu-grant --pool team_pool --signer-id <id> --units 1000 --reason milestone
python -X utf8 ai_law.py pcu-ledger
```

### 提案与秘密投票（Phase 1 MVP，CLI）

```powershell
python -X utf8 ai_law.py proposal-create --title "提案标题" --tier technical --text "内容" --snapshot-date 2026-12-22 --start 2026-12-22 --days 14
python -X utf8 ai_law.py proposal-list
python -X utf8 ai_law.py vote-cast --proposal 1 --signer-id <id> --choice yes   # 返回 ballot_code（保存用于验票）
python -X utf8 ai_law.py vote-verify --proposal 1 --ballot-code <ballot_code>
python -X utf8 ai_law.py proposal-tally --proposal 1
python -X utf8 ai_law.py proposal-finalize --proposal 1
```

- 资格快照：`snapshot_date` 前登记满 14 天且 active 的实名签署者可投；每人每提案一票（重复拒绝）。
- 秘密票据：返回随机 `ballot_code` 用于验票；公开统计只输出 yes/no/abstain、参与率/赞成率/tally_hash，不公开 signer→vote 映射（Phase 2 升级盲签名/ZK nullifier）。
- 分层门槛：核心 ≥35% 参与且 ≥75% 有效赞成；普通 ≥25% 且 ≥65%；技术 ≥15% 且 ≥60%。

### 人工验证 / 反女巫审计（Phase 1）

```powershell
python -X utf8 ai_law.py verify-request --signer-id <id> --method manual --evidence "说明"
python -X utf8 ai_law.py verify-list
python -X utf8 ai_law.py verify-review --request-id 1 --approve --reviewer <审核员> --note "..."
python -X utf8 ai_law.py sybil-audit
```

- `verify_level`: demo / manual / ekyc（显示在登记处与扩展查询中）；人工复核流程 `verify-request / verify-review` 可直接用。
- 门户注册会记 `signup_events`（盐哈希 IP + UA），同 IP 10 分钟 >10 次新签会被拒（429）；`sybil-audit` 报告异常线索（人工复核，不自动处罚）。

#### 管理接口鉴权与限流（A4）

```powershell
python -X utf8 ai_law.py admin-init            # 生成 data/admin_token.txt（已 .gitignore；不回显进仓库）
python -X utf8 ai_law.py admin-init --force    # 轮换 token（重启 portal 生效）
```

- portal 读取 `data/admin_token.txt`（或环境变量 `AI_LAW_ADMIN_TOKEN`）；请求需带 `X-Admin-Token: <token>` 或 `Authorization: Bearer <token>`；未配置 token 返回 503，token 错误返回 401（constant-time 比较）。
- 管理 API（需 token）：
  - `GET /api/admin/queue` → 待处理验证请求 / 待处理案件（docket/answered/appealed）/ pending 申诉 / 待审 eKYC / 总量计数
  - `POST /api/admin/case` `{case_id, action: answer|judge|dismiss|release|evidence, note, actor, level, panel, grade}`
  - `POST /api/admin/verify-review` `{request_id, approve, reviewer, note}`
  - `GET /api/admin/sybil-audit` → 反女巫审计结果（等同 CLI `sybil-audit`）
- 管理台页面：`http://127.0.0.1:8765/admin.html`（`/admin`）——输入管理员 token（仅存浏览器 sessionStorage）后可查看队列、批准/拒绝验证、记录答辩/裁决/驳回/释放/证据等级、查看反女巫审计；GitHub Pages 静态副本 `docs/admin.html` 仅作展示提示（无 API）。
- 公开写接口限流（进程内滑动窗口，按盐哈希 IP 计）：`/api/vote` 30 次 / 10 分钟；`/api/case` 5 次 / 10 分钟；`/api/sign` 同 IP 10 分钟 >10 次新签拒绝（SQLite 级）。超限返回 429 + `retry_after` 秒数。
- portal 每次 sign/vote/case 写入 `request_events(at, ip_hash, endpoint, signer_id, ref, user_agent)`，供 sybil-audit 跨账号异常检测（不含原始 IP）。

#### 反女巫增强审计（A5）

`python -X utf8 ai_law.py sybil-audit` 输出 `risk_level`（low/medium/high）+ `summary` + `findings`：
- `same_ip_clusters`：全期同 IP 哈希多账号注册（≥2）
- `recent_ip_clusters_24h`：24 小时内同 IP 多账号注册
- `same_ua_clusters`：同 User-Agent 注册 ≥3 个账号
- `burst_minutes`：同分钟 ≥3 次注册
- `same_ip_votes`：同 IP 哈希出现 ≥2 个不同 signer 账号投票（来自 portal `request_events`）
- `burst_case_submissions`：同 IP 单日举报 ≥3 条
- `risk_level` 规则：`same_ip_votes` 或 `burst_case_submissions` 命中 → high；`recent_ip_clusters_24h` / `same_ua_clusters` / `burst_minutes` 命中 → medium；否则 low。全部只是线索，需人工复核 + 申诉，不自动处罚。

#### eKYC / 活体 adapter（占位，可接持牌供应商）

```powershell
python -X utf8 ai_law.py ekyc-start --signer-id <id> --provider demo|sumsub|onfido|veriff|aliyun|tencent
python -X utf8 ai_law.py ekyc-list
python -X utf8 ai_law.py ekyc-complete --session-id 1 --result approved --external-ref "<供应商流水号>" --note "..."
```

- 供应商配置来自环境变量（不写库、不回显密钥）：`AI_LAW_EKYC_PROVIDER` / `AI_LAW_EKYC_API_BASE` / `AI_LAW_EKYC_API_KEY` / `AI_LAW_EKYC_WEBHOOK_SECRET`。
- 未配置供应商时 `ekyc-start` 建 `demo_manual` 会话（提示先按人工复核走）；配置齐全时建 `awaiting_callback` 会话，等接入方调用供应商 SDK/回调后 `ekyc-complete --result approved`，通过后签署者 `verify_level=ekyc`。
- 真实 SDK 调用、活体检测、webhook 验签（HMAC）由接入持牌供应商时实现——本仓库不伪造供应商结果。

### 防机器人签署与账户安全（试运行/种子阶段）

- **邀请码**：2026-12-23 用户定取消邀请码制度（真人即可签署；命令与开关保留为可选：设 `AI_LAW_REQUIRE_INVITE=1` 可重新启用）。命令：
  ```powershell
  python -X utf8 ai_law.py invite-create --uses 20 --label "seed-batch-1" [--expires 2027-01-31]
  python -X utf8 ai_law.py invite-list
  python -X utf8 ai_law.py invite-revoke --id 1
  ```
- **工作量证明（PoW）**：`GET /api/challenge?purpose=sign|case|vote` 返回挑战；客户端（`site/pow.js`）求 SHA-256 前缀解；服务端校验签名、时效（900 秒）与一次性（`pow_used` 表）；`/api/sign`、`/api/case`、`/api/vote` 均需携带 `pow`。
- **新签署 = pending 隔离**：在线签署创建的状态为 `pending`，**不发 PCP、不能投票、不算 active**；管理员核验通过后变 `active`（`verify-review --approve` 或管理台 `/admin.html` 的待审核签署者按钮）。
- **signer_secret（一次性密钥）**：签署成功返回一次 `signer_secret`（只显示一次），数据库只存加盐哈希；投票必须同时提供 `signer_id + signer_secret`，防止别人看到公开的 signer_id 后冒名投票。
- **限流**：`/api/sign` 3 次/10 分钟/IP 哈希、`/api/case` 3 次/10 分钟、`/api/vote` 30 次/10 分钟、`/api/challenge` 120 次/10 分钟；超限返回 429 + `retry_after`。
- 管理接口：`GET /api/admin/queue` 返回 `pending_signers`；`POST /api/admin/signer-status` `{signer_id, status}` 可激活/拒绝/暂停签署者。

### 零服务器线上入口（GitHub Issue Forms + Actions，Phase 1）

GitHub Pages 是静态站，线上提交走 GitHub Issues（`.github/ISSUE_TEMPLATE/`）：
- 新建 Issue 可选 4 种表单：**举报违规**（`[举报]`）、**签署申请**（`[签署]`）、**提案**（`[提案]`）、**申诉**（`[申诉]`）
- `.github/workflows/issue-intake.yml` 在 issue opened/edited/reopened 时运行 `intake_issue.py`：
  - 解析 `### 字段` 正文 → 按类型校验必填项/隐私提醒（禁止在公开 Issue 填邮箱）
  - 加标签：`intake:report|sign|proposal|appeal`、`status:triaged` 或 `status:needs-info`
  - 发表/更新一条带隐藏标记的回复（含处理结果、下一步、维护者本地处理命令参考）
- 不存秘密、不改登记处数据库：维护者看到已校验 Issue 后在本地运行对应 `ai_law.py` 命令并回复编号
- 本地自测：`python -X utf8 intake_issue.py --self-test`；离线预览：`python -X utf8 intake_issue.py --dry-run --title "[举报] Demo" --body-file sample.md`

### 举报 / 裁决 / 服刑名单（Phase 1）

```powershell
python -X utf8 ai_law.py case-open --title "..." --respondent "..." --rule "§3.7" --description "..." --evidence "..." --reporter "..."
python -X utf8 ai_law.py case-list
python -X utf8 ai_law.py case-show --case-id 1
python -X utf8 ai_law.py case-answer --case-id 1 --actor "运营方" --note "..."
python -X utf8 ai_law.py case-judge --case-id 1 --level L3 --panel "陪审甲,陪审乙,陪审丙" --note "..."
python -X utf8 ai_law.py case-dismiss --case-id 1 --note "..."
python -X utf8 ai_law.py case-release --case-id 1 --actor "panel" --note "..."
```

- 状态：docket（立案）→ answered（答辩）→ serving（服刑中）/ dismissed；服刑期满整改后 case-release → released。
- 处罚期：L1 7 天 / L2 30 天 / L3 90 天 / L4 365 天 / L5 直到通过审计。
- API（portal.py）：`GET /api/cases`、`POST /api/case`；页面 `cases.html` 展示公开案件 + 举报表单；GitHub Pages 静态模式会回退读取 `data.json`（提交需本地 portal 或后续线上 API）。
- 陪审团抽签：`jury-draw --case-id N --size 3 --min-days 14 [--seed 42] [--force]`；`jury-list --case-id N`（从 active 且登记满 min-days 的签署者随机抽取；抽签结果写入 jury_assignments 与 case_events）。
- 陪审员回避/替换：`jury-declare --case-id N --signer-id S-... --status clear|recused --note "原因"`（回避后自动从 cases.panel 移除）；`jury-replace --case-id N --signer-id S-... --min-days 14 [--seed 42]`（仅可替换已 recused 的成员，从合格池中排除现任陪审与举报人后补抽）。
- 陪审员独立投票裁决：`case-jury-vote --case-id N --signer-id S-... --vote guilty --level L3 --note "..."` 或 `--vote not_guilty`（只有未回避陪审员可投，一案一人一票；判有罪需带 `--level L1..L5`）；`case-jury-tally --case-id N`（输出 eligible/voters/guilty/not_guilty/outcome/recommended_level）；`case-jury-finalize --case-id N [--default-level L2] --note "..."`（guilty 票 > 非回避陪审员半数 → `serving`，推荐等级取有罪票的众数、平票取较轻；not_guilty 过半 → `dismissed`；未过半 → `pending` 拒绝结案）。投票与裁决均写入 `case_events`，`case-show` 返回 `jury_votes`。
- 申诉/复审：`case-appeal --case-id N --appellant "谁" --reason "..."`（仅 serving/dismissed/released 可申诉，案件状态变 appealed，同一案件同时只允许 1 条 pending）；`case-appeal-list --case-id N`；`case-appeal-decide --appeal-id N --decision uphold|overturn|remand --by "复审小组" --note "..."`（uphold 恢复原判状态 / overturn 改判 dismissed / remand 发回 docket 重审并清空陪审团）。事件全部写入 `case_events`。
- 签署者状态变更留痕：`signer-status <id> <status> --actor <谁> --note "<原因>"` 会写入 `signer_events`；`signer-events <id>` 查看历史。
- 证据分级工具：`evidence-grade --accounts 2 --repeats 3 --metadata --blind-review [--public-claim] [--upsell]` 输出 A/B/C 建议与补证清单；`case-evidence --case-id N --grade A|B|C --reviewer ... --note ...` 把分级写入案件（显示在名单）。
- 举报报告生成器：`report-template --product "<产品>" --operator "<运营方>" --model "<模型>" --summary "<事实>" --accounts 2 --repeats 3 --metadata --blind-review [--reporter ...] [--out ...]` → 在 `reports/` 生成完整 Markdown 举报报告（含条款勾选、对照证据、复现步骤、证据自评等级）；`cases.html#report` 表单也有「填入举报模板」按钮。
- 种子签署邀请包：见 [`种子签署_邀请包_v0.1.md`](种子签署_邀请包_v0.1.md)（邀请对象/话术/登记步骤/台账模板/DoD/FAQ）。
- 日账本锚定：`anchor-ledger --date YYYY-MM-DD --method github|ots|local --ref <commit/说明> [--timeout 15]`
  - `local/github`：记录锚定引用，写入 `daily_ledger.anchor_*`、日账本 JSON 的 `anchor` 与 `data/anchors.jsonl`；不改变 `ledger_hash`，`verify-ledger` 仍校验 OK。
  - `ots`（真实 OpenTimestamps）：生成 `data/ots/<date>.txt`（含 date + ledger_hash），用 `opentimestamps-client` 库把文件 SHA-256 提交到公共日历（a.pool / b.pool / alice.btc / eternitywall / catallaxy 并发，收到 ≥1 个即成功），写出 `data/ots/<date>.txt.ots`，并把 ots 文件路径/SHA-256/成功日历记入锚定记录。首次使用需 `python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple opentimestamps-client`；本机直连日历不通时需带 `HTTP_PROXY/HTTPS_PROXY`（例如代理 `http://127.0.0.1:7897`）。已实测 2026-12-22：2 个日历合并成功，出具 PendingAttestation（等待比特币区块确认，可用 `ots info data/ots/2026-12-22.txt.ots` 查看）。
  - `ots-upgrade`：`python -X utf8 ai_law.py ots-upgrade [--date YYYY-MM-DD] [--timeout 10]` —— 读取 `data/ots/*.txt.ots`，向 pending 日历查询是否已获 Bitcoin 区块确认；有变化才重写 `.ots` 并对 `anchors.jsonl` 追加 `ots_upgrade` 记录，同时把最近检查结果写入日账本 JSON 的 `anchor.ots_upgrade`。未确认时输出 `pending` 数量与日历返回（如 `Pending confirmation in Bitcoin blockchain`），不改证明。已实测 2026-12-22 状态：pending=2，等待比特币确认。

## 🗺 Roadmap

- [x] **Phase 0**：公约 v0.1（§1–§15）；PCP 账本 + 日账本 Merkle/哈希链；PCU 账本/季度分配/vesting；落地页 + 签署门户；登记处页面；`AI Law Check` 扩展 v0.1；治理模拟与阈值方案。
- [~] **Phase 1**：已做：提案/秘密投票 CLI + Web 投票页/API（快照资格/一人一票/随机 ballot_code/tally_hash/分层门槛）；人工验证流程（verify-request/review，verify_level=manual）；eKYC/活体 adapter 占位（ekyc-start/list/complete + 供应商环境变量配置，未伪造供应商结果）；反女巫基础审计（signup_events + 同 IP 限流 + sybil-audit）；举报/答辩/裁决/服刑/释放流程（CLI + API + cases.html 服刑名单）；陪审团抽签 + 回避声明/替补抽签；证据分级工具与案件分级；**OpenTimestamps 真实外部锚定**（anchor-ledger --method ots → data/ots/*.txt + *.ots，2026-12-22 已出证待比特币确认）；申诉/复审（case-appeal / case-appeal-decide）；签署者状态变更留痕（signer-events）；举报报告生成器 report-template（表单可一键填入模板）；种子签署邀请包（邀请话术/登记步骤/台账/DoD）；**AI Law Check 扩展 v0.2 已发布 GitHub Release 资产**（https://github.com/skyhorse6688-alt/AI-covenant/releases/tag/ai-law-check-v0.2.0）；**零服务器线上提交入口**（Issue Forms 举报/签署/提案/申诉 + Actions 自动校验打标回复，已实测通过）；**管理接口鉴权与限流**（admin-init / X-Admin-Token / /api/admin/* / 429 限流 / request_events）；**反女巫增强审计**（risk_level + 同 IP 投票/同 UA/24h 聚集/单日批量举报）；**管理台页面 admin.html**（队列/验证审批/案件操作/审计展示）；对外内容草稿 3 篇。待做：对接真实持牌 eKYC 供应商、OTS 等待比特币确认后再次 `ots-upgrade`、执行首批种子邀请。
- [ ] **Phase 2**：AI-IM 消息闭环（签名消息、白名单）；手机 AI 助手权限中介原型（L0–L4 确认分级）；AI-Pay 沙箱托管。
- [ ] **Phase 3**：AI-Feed（邀请制，AI 生成标识/审核/版权投诉）；AI-ID / 认证 API、组织会员。
- [ ] **Phase 4**：独立委员会/陪审团、公开裁决库、审计。

## 📚 文档索引

| 文件 | 内容 |
|---|---|
| [`AI约法_v0.1.md`](AI约法_v0.1.md) | **公约主文档**：违规定义（含 §3.7 后台差别降智）、证据/裁决/申诉、L1–L5 处罚、治理 §12、贡献分 §13、财务 §14、PCU §15 |
| [`AI生态_总体架构_v0.1.md`](AI生态_总体架构_v0.1.md) | AI-ID 身份 / AI-IM 通信 / AI-Pay 支付 / AI-Feed 自媒体 / 公约共治；手机端 OS Agent 场景 |
| [`手机AI助手_行为规范_v0.1.md`](手机AI助手_行为规范_v0.1.md) | 手机 AI 助手行为规范：L0–L4 权限与确认分级、工具清单/权限中介/审计日志/撤销、AI 朋友消息、禁止清单、验收测试 |
| [`支付场景_餐厅买单_v0.1.md`](支付场景_餐厅买单_v0.1.md) | 线下餐厅买单：识别餐厅 AI-ID、签名账单、核对上菜、双重生物+语音验证、两阶段支付、防欺诈 |
| [`举报模板_后台差别降智.md`](举报模板_后台差别降智.md) | 后台差别降智/暗降能力举报模板（对照测试、证据清单、JSON 字段） |
| [`判定清单_后台差别降智.md`](判定清单_后台差别降智.md) | 受理门槛、构成判定、排除清单、证据 A/B/C、量刑建议、答辩/裁决/释放模板 |
| [`治理机制_阈值设计_v0.1.md`](治理机制_阈值设计_v0.1.md) | 修订门槛科学化与 A/B/C 方案对比（已采纳 B：分层双门槛） |
| [`治理阈值_蒙特卡洛模拟结果_v0.1.md`](治理阈值_蒙特卡洛模拟结果_v0.1.md) | 20,000 次/组合模拟结果（`scripts/governance_sim.py`） |
| [`治理机制_反操纵与投票完整性_v0.1.md`](治理机制_反操纵与投票完整性_v0.1.md) | 防女巫/水军/买票/胁迫：实名+活体、资格快照、秘密投票+票据、异常检测、处罚、透明度报告 |
| [`贡献分与透明账本_v0.1.md`](贡献分与透明账本_v0.1.md) | PCP 贡献分 0.0001/天，不可转让/无价格/不增投票权；哈希透明账本 |
| [`贡献份额_PCU_设计_v0.1.md`](贡献份额_PCU_设计_v0.1.md) | PCU 1,000,000 份、5%/95% 池分配、早鸟乘数、API 贡献评分、vesting、治理/法律边界 |
| [`数字货币模块_评估与建议_v0.1.md`](数字货币模块_评估与建议_v0.1.md) | 为什么不做可交易公约币（法律/女巫/通胀/治理/技术风险）与替代方案 |
| [`财务规划与成本核算_v0.1.md`](财务规划与成本核算_v0.1.md) | 阶段 0–2 成本估算、$1 年费测算、可持续收入结构（投票权与付费脱钩） |
| [`增长与冷启动方案_v0.1.md`](增长与冷启动方案_v0.1.md) | 冷启动楔子（AI Law Check + 实测榜内容）、90 天计划、商业化/OS 路径、风险清单 |
| [`extension/README.md`](extension/README.md) | AI Law Check 浏览器扩展安装与说明 |
| [`PUBLISHING.md`](PUBLISHING.md) | GitHub 发布步骤（用户注册账号后接入） |

## 🧱 仓库结构

```text
ai-law/
├─ ai_law.py                  # 登记处 CLI：签署者、PCP 日账本、PCU 账本/vesting/分配
├─ portal.py                  # 本地签署门户 HTTP 服务（/api/sign 等）
├─ templates/landing.html     # 对外签署页模板
├─ site/                      # 导出的静态页（index.html / registry.html / convention.html / data.json）
├─ extension/                 # Chrome/Edge MV3 扩展：AI Law Check
├─ scripts/governance_sim.py  # 治理阈值蒙特卡洛模拟
├─ data/                      # 本地 SQLite / 日账本 JSON（salt/db/日志 .gitignore）
├─ docs/screenshots/          # README 截图
├─ AI约法_v0.1.md             # 公约主文档
└─ ...                        # 生态/治理/财务/增长等文档
```

## ⚖️ 关键规则速览

- **处罚阶梯**：L1 警告 7 天 / L2 黄标 30 天 / L3 红标 90 天 / L4 全域抵制 1 年 / L5 无限期（直至通过审计）；**后台差别降智默认 L4，情节轻可 L3，系统性/造成损失 L5**。
- **修订门槛（方案 B）**：核心条款有效签署人参与 ≥35% 且有效票赞成 ≥75%（两读 ≥30 天 + 抽签陪审 25–50 人 + 专家/独立审查）；普通 ≥25% 且 ≥65%；技术附录 ≥15% 且 ≥60%；按实名人头一人一票，不按持币/持号加权；不得以解释/细则/紧急状态绕过。
- **反操纵**：实名+活体唯一哈希；资格快照（快照前登记 ≥14 天）；秘密投票+可验证票据；禁止买票/卖票/代投；女巫/水军查实清除+停权；独立完整性委员会+透明度报告。
- **财务**：投票权免费且与付费脱钩；自愿支持者会员 $5–20/年（困难减免/志愿抵扣）；收款进公约基金/非营利/托管账户，公开账本+年度审计。
- **PCU**：1,000,000 份，发起人 5%（4 年 vesting+1 年 cliff），95% 按 30/30/10/10/15/5 分池；早鸟乘数 10/5/2/1；签署者池每季度 ≤10%、单季每人 ≤1%、终身 ≤5,000；不可转让/无价格/不承诺回报。

## 🚫 我们不做什么

- **不做可交易代币/公约币/ICO/交易所/空投投机**：PCU 只是内部记账贡献份额；不做链上代币。
- **不冒充国家机关/法律**：这是民间自愿公约 + 公开登记 + 集体抵制；不是刑事判决。
- **不搞私刑/网暴/造谣/诽谤**：案例须可验证、给对方回应期、可申诉；不泄露举报人隐私。
- **不做接单苦力/上门安装**：只做可复用工具、协议与内容。
- **不收集真实证件/人脸**：Phase 0 仅本地盐哈希演示；正式 eKYC 在 Phase 1 接持牌/合规供应商并最小化存储。

## 🤝 Contributing

欢迎提交 Issue / PR：治理规则讨论、反女巫机制、AI-ID/通信/支付/内容模块、文档翻译、测试用例、漏洞报告。  
重大修改请先开 Issue 或按公约 §12 核心条款程序讨论；不要提交真实个人信息/密钥。

## 📄 License

[MIT](LICENSE) · 文档与代码可自由使用/修改/分发（保留版权与许可声明）。  
> 免责声明：本项目为民间开源倡议，不构成法律、投资、财务或税务意见；不承诺任何收益或代币价值；参与请遵守所在司法辖区法律。
