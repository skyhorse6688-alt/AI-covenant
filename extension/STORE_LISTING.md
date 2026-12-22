# AI Law Check · 扩展商店上架资料（Chrome Web Store / Edge Add-ons）

> 版本：v0.2.1 · 打包文件：`dist/ai-law-check-v0.2.1.zip`（GitHub Release 也有）  
> 上架需要你本人：注册 Chrome Web Store 开发者账号（一次性 $5）、登录并提交审核；Edge Add-ons 免费。  
> 隐私政策 URL：`https://aicovenant.top/privacy.html`

## 1. 基本信息

- **名称**：AI 约法 · AI Law Check
- **摘要（≤132 字符）**：查询 AI 约法登记处：签署者状态、服刑名单、提案与日账本；当前网站命中服刑名单时提醒；可直达举报入口。
- **类别**：Productivity / 工具
- **语言**：中文（简体）
- **主页**：https://aicovenant.top/
- **支持**：https://github.com/skyhorse6688-alt/AI-covenant/issues

## 2. 详细描述

AI 约法（The AI Covenant）是一个开放、可审计的民间 AI 行为公约与信任登记处。本扩展让你在浏览器里快速查看公开登记信息：

- 查看登记处统计：签署者总数 / active、日账本天数、服刑中 / 案件总数
- 查询签署者：输入 signer_id 或名字，显示状态、验证等级、PCP/PCU、签署日期
- 查询案件：按被举报方 / 标题 / 规则查询，显示状态、证据等级、处罚与到期日
- 服刑中 / 最近案件列表
- 最近 5 条日账本哈希（哈希链）
- **当前标签页检查**：当当前网站域名命中服刑中案件的被举报方时，在弹窗中显示提醒（仅在你打开扩展弹窗时检查，不做后台监控、不记录浏览历史）
- 快捷入口：登记处、提案投票、服刑名单、签署页、举报违规、公约全文

说明：本扩展只读取公开的登记处 JSON，不上传你的浏览记录，不收集个人身份信息。PCP/PCU 不是货币/代币/证券。

## 3. 权限说明（审核用）

| 权限 | 用途 |
|---|---|
| `storage` | 记住你在弹窗顶部填写的登记处地址（默认 https://aicovenant.top） |
| `activeTab` | 仅在打开扩展弹窗时读取当前标签页域名，与公开服刑名单做匹配以显示提醒；不持续读取、不保存历史 |
| `host_permissions` (`https://aicovenant.top/*`, `https://www.aicovenant.top/*`, localhost) | 获取公开的 `/data.json` 与 API 数据 |

- **不收集**：浏览历史、位置、个人身份信息、财务信息、健康信息、个人通信、认证凭据等
- **不远程加载代码**：扩展包内只有本地 JS/HTML/JSON（seed.json 为公开示例数据）
- **单一用途**：查询 AI 约法公开登记处并在弹窗中提示服刑名单命中

## 4. 隐私实践申报（商店表单参考）

- 是否收集用户数据：**否**（仅使用 storage 保存用户自己输入的服务器地址；不上传）
- 是否使用远程代码：否
- 是否使用 Cookie：否（不主动设置；仅请求公开 JSON）
- 是否出售/转让数据：否
- 是否用于信用/贷款等用途：否
- 隐私政策链接：https://aicovenant.top/privacy.html

## 5. 截图与素材清单（需要你/我补图）

- [ ] 弹窗截图 1：首页统计 + 服刑中案件
- [ ] 弹窗截图 2：查询签署者结果
- [ ] 弹窗截图 3：当前页面命中服刑名单警示（可本地模拟）
- [ ] 图标 128×128（可从 `extension/` 现有图标/或纯文字图标生成）

> 截图可由 Chrome 打开 `chrome://extensions/` 加载扩展后弹窗截取；需要我帮忙准备文案/截图清单可以直接说。

## 6. 提交步骤（你操作）

### Chrome Web Store
1. 打开 https://chrome.google.com/webstore/devconsole/ 注册开发者账号（一次性 $5，需信用卡/支付）
2. 点击「新建项目」→ 上传 `dist/ai-law-check-v0.2.1.zip`
3. 填写名称/摘要/详细描述、类别、语言、截图、隐私政策 URL
4. 隐私实践表单：按上面第 4 节填写（不收集数据；无远程代码）
5. 提交审核（通常 1–3 个工作日）

### Microsoft Edge Add-ons
1. 打开 https://partner.microsoft.com/en-us/dashboard/microsoftedge/overview 登录（免费）
2. 创建扩展 → 上传 `dist/ai-law-check-v0.2.1.zip`
3. 填写同样资料与隐私政策 URL → 提交审核

## 7. 版本记录

- v0.2.1：默认连接正式站 `https://aicovenant.top`，新增正式站 host 权限
- v0.2.0：新增案件/服刑名单查询与当前页命中提醒、举报入口
