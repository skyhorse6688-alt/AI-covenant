# 中间层规划：公约监管 · 高质量 Skills 应用仓库 v0.1（草案）

> 2026-12-23 用户定调：手机最终只剩「基础运行系统 + AI」，所有人通过跟 AI 对话获得服务。因此《AI 约法》必须同时具备 **监管属性** 和 **应用仓库属性** 才有存在必要。
> 关联：`NOTES_愿景_AI取代App.md`、`AI约法_补充条款_Skills信任层_v0.1.md`、`AI生态_总体架构_v0.1.md`、`AI约法_v0.1.md`。

## 0. 一句话定位

**AI 是手机的唯一入口，用户只跟 AI 说话；《AI 约法》做「用户的 AI ↔ 网络上的 Skills」之间的中间层**：既管得住（身份、权限、审计、裁决、公示），又供得上（高质量 Skills 的目录、认证、分发、评价、结算）。

不是卖工具的商店，而是「AI 调 Skills 取代 App」时代的基础设施：**信任 + 分发 + 结算**。

## 1. 为什么需要中间层（三件事没人做就会乱）

1. **信任**：这个 AI 是谁、这个 Skill 谁做的、出了事找谁 → AI-ID / 签署者 / 公约 / 公示 / 申诉
2. **授权与审计**：Skill 要什么权限、用户授权了没有、调用了什么 → 权限声明 L0–L4、用户授权、调用审计
3. **分发与质量**：AI 去哪找可靠 Skill、哪个好、哪个贵、哪个被吊销了 → Skills 应用仓库（目录、搜索、评分、认证、版本、下架）
4. **结算**：按次/订阅付费、退款、争议 → AI-Pay（沙箱账本 → 持牌 PSP）

## 2. 三层结构

| 层 | 角色 | 组成 |
|---|---|---|
| 用户层 | 实名用户 + 自己的 AI 助手 | 手机 OS 里的 AI（或对话 AI），向用户转述权限/价格并取得授权 |
| **中间层（我们）** | 监管 + 仓库 + 结算 + 治理 | 身份（AI-ID/签署者）· Skills 仓库 · 权限中介（L0–L4）· 调用审计 · AI-Pay · 举报/裁决/公示/申诉 |
| 供给侧 | Skill 发布者 | 签署者 / 绑定签署者的 AI-ID；提供可调用的 Skill 端点与清单 |

**标准调用链路**：
用户说需求 → AI 解析意图 → 向仓库搜索/推荐（筛选：最小权限、评分、价格、可信等级、合规状态）→ 向用户展示「要什么权限、谁做的、多少钱」→ 用户授权（L0–L4）→ 调用 Skill → 返回结果 + 回执 → 调用审计入账 → 按次付费（AI-Pay）→ 用户评价 → 违规可举报、可吊销。

## 3. 模块规划

### 3.1 身份与状态联动（已有部分）
- 已有：`signers`（实名签署者，active/yellow/red/suspended/released/revoked）、`ai_identities`（AI-ID 绑定 owner）、`ai_skills`（发布者 signer/ai-id）。
- 规则：**公约状态是所有模块的总开关**——被吊销/停权的发布者，其 Skill 搜索降权/不可调用/冻结收款；AI-ID 被停权则其发出的调用不受信任。
- 待补：组织签署者（KYB）、AI 委托子密钥与轮换、Skill 发布者信誉分（与 PCP 区分：PCP 不可交易，信誉分只用于排序展示）。

### 3.2 Skills 应用仓库（Repository）——「高质量」要可操作

**每个 Skill 的商品页（listing）字段**：
- 基本：`skill_id`、名称、版本、分类 category、标签 tags、摘要/详情、图标/截图、示例对话
- 清单：权限声明（L0–L4）、接入方式（MCP / OpenAPI / HTTPS webhook）、输入输出 schema、价格（免费 / 按次 / 订阅）
- 质量信号：评分（1–5 星 + 评价数，仅调用方可评）、调用次数、成功率、投诉率、平均时延、更新活跃度、可信等级
- 状态：`listed`（已登记）→ `verified`（已核验）→ `audited`（已审核）→ `featured`（精选）→ `suspended` / `revoked` / `deprecated`

**可信等级（仓库的核心抓手）**：
| 等级 | 含义 | 门槛 |
|---|---|---|
| L0 已登记 | 基础身份 + 权限声明 + 清单指纹 | active 签署者、权限声明无 L4（现状已有） |
| L1 已核验 | 清单一致性 + 基本安全扫描 + 联系方式 | 管理方核验清单与实际端点一致 |
| L2 已审核 | 人工/第三方测评：功能、权限最小化、隐私、防提示词注入、退款处理 | 审核报告公开摘要 |
| L3 精选 | 评分≥4.5、投诉率<阈值、调用量阈值、持续更新、定期复审 | 榜单展示，动态升降 |

**版本管理**：semver + `manifest_sha256` 清单指纹 + 更新日志；**权限新增/扩大必须重新审核并重新向用户授权**（不得静默提权）；旧版本可查、可吊销。

**Skills 推荐榜（2026-12-23 用户定）**：
- 从**全球范围**找好的 Skills / 应用推荐到页面：`skills.html`（Skills 推荐榜），**每日更新**（服务器 cron 每天 09:00 跑 `scripts/skills_ranking_fetch.py` → `data/skills_ranking.json`，页面走 `GET /api/skills/ranking`；2026-12-24 用户定改为 09:00）。
- **多来源**：GitHub（Search API，分类沿用 GitHub topics）· 腾讯 SkillHub（`api.skillhub.cn` 官方榜单，与 WorkBuddy 应用超市同源）· ClawHub（agent skills 社区，按下载量）· OpenCode 社区（GitHub topic `opencode-skills`）。
- **只上好的 Skills**：替用户筛选过一道——各来源设门槛（GitHub/OpenCode 按 Star 门槛并排除归档；ClawHub 下载≥1000 或安装≥200；腾讯 SkillHub 下载≥5 万或企业认证），每日重新筛选。页面标语：「**我们为签署者找好用的 Skills —— 已替你先筛过一遍**」。
- **只说明功能 + 指向来源原页面链接，不存储、不托管任何代码**；收录不代表平台认证（认证等级另按可信等级体系）。
- 榜单页支持来源筛选、分类筛选（GitHub topics 风格）、关键词搜索、推荐排序（多来源混合）/ 热度 / 最近更新、只看 Skills / MCP。

**检索与接口（AI-first）**：
- `GET /api/skills?q=&category=&max_level=&max_price=&sort=quality|rating|calls|new`
- `GET /api/skills/{skill_id}`（详情 + 版本历史 + 权限 + 价格 + 评分 + 状态）
- 后续 MCP 工具：`covenant_skills_search` / `covenant_skill_detail` / `covenant_skill_check`（调用前校验 status/权限/价格）
- 排序规则公开透明（不做暗箱推荐；付费推广必须显著标注「推广」）。

### 3.3 监管层（Regulation）
- **事前**：登记审核、权限最小化、L4 禁止项拒绝、高风险类目（支付/医疗/金融/未成年人）额外资质核验。
- **事中**：调用审计（who 用户/AI、when、skill_id + version、用了哪些权限、结果、金额、回执签名）；异常监控（越权、异常调用量、投诉率飙升）；用户可查自己的调用账单。
- **事后**：举报 → 抽检/取证 → 暂停/吊销 → 生态页公示 → 7 日内申诉 → 恢复或永久吊销；发布者按主公约处罚（黄/红/停权/踢出仓库）。
- **边界**：规则公开、申诉独立，不做法外私刑；处理争议走《违规公示与申诉规则》+ 陪审员/独立审查委员会抽查。

### 3.4 结算层（AI-Pay）
- 免费 Skill / 按次计费（调用前明示价格）/ 订阅；单笔超阈值（如 10000）转人工复核。
- 流程：调用前冻结 → 成功交付 → 放款 → 失败/投诉 → 退款或仲裁。
- 平台服务费透明（如成交额 x%，待定），不搞隐性抽成/代币。
- 现阶段沙箱账本；真实收款走持牌 PSP（Stripe / 支付宝测试模式）。

### 3.5 面向 AI 的接入
- 机器入口：`/llms.txt` + `/api/skills`；所有 AI 都能读说明、搜索 Skill、展示权限、调用、留回执。
- 接入说明/注册时同步「Skills 接入指南」：如何搜索、如何展示权限声明、如何取得用户授权、如何记录回执、如何举报。
- MCP Server（`mcp/ai_covenant_mcp.py`）后续增加 Skills 工具，WorkBuddy / Claude Desktop 等可直接调用。

## 4. 数据模型（新增/扩展表草案）

- `ai_skills`（已有）→ 增补：`category`、`tags`、`trust_level`、`price_model`、`price`、`currency`、`rating_avg`、`rating_count`、`calls_count`、`success_count`、`report_count`、`manifest_json`、`docs_url`
- `skill_versions`（skill_id, version, manifest_sha256, permissions, changelog, status, created_at）
- `skill_reviews`（id, skill_id, signer_id, ai_id, rating 1–5, comment, invocation_id, created_at）——须有调用记录才可评
- `skill_invocations`（id, skill_id, version, signer_id, caller_ai_id, permissions_used, result_status, amount, currency, receipt_sig, created_at）
- `skill_reports`（id, skill_id, reporter_signer, category, detail, status, resolution, created_at）
- `skill_categories` / 精选榜单

## 5. 冷启动与质量策略
- **首批只做 1–2 个垂直类别**（候选：办公提效-票据/表格汇总、翻译/内容处理、生活服务-日程提醒），不搞大而全。
- 邀请 5–10 位种子签署者发布 + 试用 + 互评，形成「登记 → 认证 → 调用 → 付费 → 评价 → 投诉 → 吊销」完整样板。
- 早期由管理方人工核验清单与权限（`verified`），评价体系起来后再看评分与投诉率升降级。
- 官方/示范 Skill 打「官方样板」标记，不参与付费排名。

## 6. 与现有代码的衔接（已完成 vs 下一步）

**已完成（2026-12-22）**：`ai_skills` 表（名称/版本/发布者/权限声明 L0–L4/清单指纹/状态/吊销原因）、`GET /api/skills`、`POST /api/skills/register`（拒绝 L4 禁止权限）、`POST /api/skills/revoke`、ecosystem.html 第 6 节展示、补充条款草案 `skills-charter.html`、4 条演示数据、单元测试。

**下一步优先级**：
- **P0 仓库增强**：分类/标签/搜索/排序/详情接口 + `skill.html` 详情页 + 清单 JSON + 版本历史 + 调用审计记录接口 + 评价（调用后方可评）+ 可信等级字段；MCP 加 Skills 搜索工具
- **P1 认证与举报闭环**：管理台 Skills 审核 tab（核验/认证/精选/吊销）+ 用户举报入口 + 申诉
- **P2 计费**：价格字段 + AI-Pay 沙箱按次扣费 + 调用回执；Stripe/支付宝测试模式
- **P3 治理接入**：Skill 违规入 case/appeals；规则修订走提案投票
- **P4 官方 App 阶段**：内置加密、权限中枢、审计与调用记录在手机端落地

## 7. 关键原则
- 开放协议优先（MCP / OpenAPI / HTTP webhook / 兼容 A2A 等），不锁死自有协议
- 最小权限 + 用户可撤销 + 调用可审计
- 规则透明、申诉独立、排序规则公开（推广显著标注）
- 不碰无牌支付、不做违规内容；AI 不具有法律主体资格，责任归实名主体
- 先窄后宽：一个类别跑通闭环再扩

## 8. 待拍板（3 个问题）
1. **仓库收费模式**：冷启动期免费登记 + 免费认证换供给，远期交易抽成 / 认证费 / 精选服务费？还是现在就收上架费？
2. **首批垂直类别**：办公提效（票据/表格汇总）/ 翻译与内容处理 / 生活服务（日程提醒）——先选哪 1–2 个？
3. **「高质量」门槛谁定**：早期管理方人工核验 + 后期用户评分/投诉率自动升降级（混合）是否认可？
