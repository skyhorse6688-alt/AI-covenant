# 发布到 GitHub 的步骤（给用户）

1. 打开 https://github.com 注册/登录账号（用户本人操作）。
2. 右上角 `+` → **New repository**：
   - Repository name: **`ai-covenant`**（或 `ai-yuefa`）
   - Visibility: **Public**
   - **不要勾选** Add a README / .gitignore / license（我们已经准备好了）
   - 点 Create repository。
3. 把仓库地址发给我（例如 `https://github.com/你的用户名/ai-covenant`）。
   - 我会 `git remote add origin <url>` 并 push；如果本机还没登录 GitHub，需要你用下面任一方式登录一次：
     - 方式 A：浏览器登录 GitHub 后，给我一个 **Fine-grained PAT**（只勾这个仓库的 Contents: Read and write；用完可在 GitHub 设置里 revoke）；
     - 方式 B：本机装 GitHub Desktop 登录并添加该仓库；
     - 方式 C：配置 SSH key（我可以生成并告诉你公钥，你贴到 GitHub 设置）。
4. 推送成功后建议在仓库 **About** 里填：
   - Description: `AI 约法 · The AI Covenant — 给每个 AI 一个身份证；AI 撒谎、暗改数据、后台暗降智，全球签署者拒用直到整改。`
   - Topics: `ai-safety`, `ai-governance`, `ai-agent`, `ai-id`, `ai-law`, `agent-skills`, `trust-and-safety`, `openclaw`, `claude-skills`, `convention`
5. 可选：开启 GitHub Pages 展示 `site/`（Settings → Pages → Branch main / folder `/site` 或根目录；或后续用自定义域名）。

> 安全：`.gitignore` 已排除 `data/salt.txt`、`data/registry.db`、日志；不要把这些推送上去。Demo 数据只保留在 `site/`、`extension/seed.json` 与公开日账本 JSON。
