# Anywhere Rules（个人极致聚合版）

按**出口策略预编译聚合**的 Anywhere `3.1+` 原生 `.arrs` 订阅规则集，每天北京时间 `05:05` 通过 GitHub Actions 自动拉取上游、消解跨集冲突、执行前缀树与 CIDR 无损剪枝，并强制校验单项模拟 `ZPAYLOAD < 750 KB`（严守 Anywhere `CloudSync` `900 KB` 同步上限）。

> 本仓库仅含公开域名、网段与 macOS 进程名规则，**不含任何代理节点、订阅链接、凭据或个人私有公网 IP**。

## 6 个订阅规则集

| 规则集 | 推荐动作 / 层级 | 订阅链接 | 说明 |
| :--- | :--- | :--- | :--- |
| `AI · 专线` | 固定 AI 节点（Tier 2） | `https://raw.githubusercontent.com/HuYang-oss/anywhere-rules/main/rules/AI-Suite.arrs` | ChatGPT / Claude / Gemini / Grok / Muse / Perplexity / Cursor / Meta 全家桶 + macOS 进程锁 |
| `网盘 · Google Drive` | 固定网盘节点（Tier 2） | `https://raw.githubusercontent.com/HuYang-oss/anywhere-rules/main/rules/Drive-Suite.arrs` | Google Drive 桌面端进程 + Drive / Docs / Sheets / Slides 套件 |
| `主力 · 固定` | 固定主力节点（Tier 2） | `https://raw.githubusercontent.com/HuYang-oss/anywhere-rules/main/rules/Pinned-Proxy.arrs` | AppleProxy（保留 `apple.news`） / GitHub（无关键词） / Notion（含进程锁） |
| `拦截 · 净化` | 拒绝 `REJECT`（Tier 2） | `https://raw.githubusercontent.com/HuYang-oss/anywhere-rules/main/rules/Reject-All.arrs` | 广告 / AWAvenue / PCDN / 搜狗隐私 / 活跃模块 Reject 提权收口 + 防误杀白名单 |
| `直连 · 国内与学术` | 直连 `DIRECT`（Tier 2） | `https://raw.githubusercontent.com/HuYang-oss/anywhere-rules/main/rules/Direct-All.arrs` | Apple 精细直连 / 党政教育 / 法学学术 / 高频应用 / 国内大模型与 CN 域名 IP |
| `代理 · 国际补充` | 默认 `Default`（Tier 3） | `https://raw.githubusercontent.com/HuYang-oss/anywhere-rules/main/rules/Global-Proxy.arrs` | Microsoft / Cloudflare / Telegram（含 IPv6 DC） / 外文学术 / Z-Library |

## 如何增删个人规则

直接编辑 `custom/*.list` 并提交到 `main` 后，GitHub Actions 会自动在十余秒内重新编译并提交 `rules/*.arrs`（修改 `scripts/**` 或 `icons/**` 也会自动触发），随后在 Anywhere 内点击「更新」即可。若需立刻同步上游规则，也可手动触发 Actions（平时每天北京时间 `05:05` 自动同步）。
