# AI 约法 · AI Law Check（浏览器扩展 v0.2）

Chrome / Edge、Manifest V3 弹窗扩展：查询 AI 约法登记处的签署者状态、PCP/PCU、日账本哈希、提案与服刑名单；支持按 signer_id / 名字查签署者，按被举报方 / 标题 / 规则查案件；当前标签页域名命中服刑名单被举报方时给出红色警示；提供举报入口。

## 安装（开发者模式加载）

1. 先启动本地登记处（或直接用线上 Pages）：
   ```powershell
   cd D:\workflow\ai-law
   python -X utf8 portal.py
   ```
2. 在 Chrome 打开 `chrome://extensions/`，右上角打开「开发者模式」。
3. 点「加载已解压的扩展程序」，选择文件夹 `D:\workflow\ai-law\extension`。
4. 点工具栏「AI 约法 · The AI Covenant · AI Law Check」图标。

- 默认登记处地址 `http://127.0.0.1:8765`，可在顶部输入框修改（例如线上 Pages：`https://skyhorse6688-alt.github.io/AI-covenant`）后点「刷新」。
- 未连上本地服务时显示扩展内置的 `seed.json` 示例数据（提示先启动 `portal.py`）。
- 如需连其他线上地址，把域名加进 `manifest.json` 的 `host_permissions`。

## 文件

- `manifest.json` — MV3 清单（permissions: storage, activeTab）
- `popup.html` / `popup.js` — 弹窗界面与查询/当前页面检查逻辑
- `seed.json` — 内置示例数据（由 `site/data.json` 复制）

## 当前功能（v0.2）

- 展示：总签署者 / active、日账本天数、PCP 总发放、服刑中 / 案件总数
- 查询 signer_id 或名字 → 状态 / 验证等级 / PCP / PCU / 签署日期
- 查询案件（被举报方 / 标题 / 规则）→ 状态 / 证据等级 / 处罚 / 到期日
- 服刑中 / 最近案件表（服刑中排前）
- 最近 5 条日账本（哈希链）
- **当前标签页检查**（activeTab）：当前网站域名命中服刑中案件被举报方时弹出红色警示；未命中不打扰
- 按钮：打开登记处 / 提案投票 / 服刑名单 / 举报违规（`cases.html#report`）/ 签署页 / 公约全文

## 待做

- 在页面内容上自动标注（需 content script + 更多 host 权限，或仅做弹窗检查）
- AI-ID 状态查询（黄标/红标/停权）与举报证据模板
- 定时后台同步登记处数据（目前为打开弹窗时拉取）
