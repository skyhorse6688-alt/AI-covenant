# AI 约法 · AI Law Check（浏览器扩展 v0.1）

Chrome / Edge（Manifest V3）弹出页扩展：连接 AI 约法登记处，查看签署者状态、PCP/PCU、日账本哈希，支持按 signer_id/名字查询。

## 安装（开发者模式加载）

1. 启动本地登记处：
   ```powershell
   cd D:\workflow\ai-law
   python -X utf8 portal.py
   ```
2. 打开 Chrome → `chrome://extensions/` → 右上角打开「开发者模式」。
3. 点「加载已解压的扩展程序」→ 选择文件夹 `D:\workflow\ai-law\extension`。
4. 点工具栏「AI 约法 · The AI Covenant · AI Law Check」图标。

- 默认登记处地址 `http://127.0.0.1:8765`；可在弹窗顶部输入框修改后点刷新。
- 未连上本地服务时会显示扩展内置的 `seed.json` 示例数据（提示可运行 `portal.py`）。
- 若要连接线上部署的登记处：把该域名加入 `manifest.json` 的 `host_permissions`。

## 文件

- `manifest.json` — MV3 配置
- `popup.html` / `popup.js` — 弹窗界面与查询逻辑
- `seed.json` — 离线示例数据（`site/data.json` 副本）

## 当前功能（Phase 0）

- 显示总签署者/active、日账本天数、PCP/PCU 总量
- 搜索 signer_id 或名字 → 状态 / PCP / PCU / 签署日期
- 最近 5 天日账本哈希
- 快捷打开登记处 / 签署页 / 公约全文

## 待接（Phase 1）

- 接入 AI-ID 状态查询（黄标/红标/停权名单）
- 当前 AI 网站/模型页面状态检测与提示
- 一键举报 / 存证表单（举报模板）
- 服务商 API/认证徽章
