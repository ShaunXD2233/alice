# 10 分钟买家极速部署指南（Quickstart）

感谢购买 **Alice Radar**！整套系统采用纯 Python 3.12 标准库与静态前端，**不需要购买服务器、不需要安装 Node.js、也不需要任何付费依赖**。

---

## 第 1 步：上传或 Fork 到你自己的 GitHub 仓库（2 分钟）

1. 登录 GitHub，新建一个仓库（推荐 **Public 公开仓库**，GitHub Actions 免费额度无限；若选 Private 私有仓库，每月也有 2,000 分钟免费额度）。
2. 将本代码包全部推送到你的仓库 `main` 分支。

---

## 第 2 步：配置环境变量 Secrets（3 分钟）

打开你的 GitHub 仓库页面 → `Settings` → `Secrets and variables` → `Actions` → `New repository secret`。

至少配置 **1 个推送通道** 和 **1 个免费 AI Key**（不配 AI Key 也会自动走内置规则方案，同样能跑）：

### A. 推荐免费 AI（任选其一即可）
- **方案 1（推荐，完全免费）：Google Gemini API**
  - Secret 名称：`GEMINI_API_KEY`
  - 在 Google AI Studio 免费申请即可。
- **方案 2（推荐，每天 10,000 Neurons 免费）：Cloudflare Workers AI**
  - Secret 名称：`CF_ACCOUNT_ID`、`CF_API_TOKEN`
- **方案 3（国内直连超低价）：DeepSeek**
  - Secret 名称：`DEEPSEEK_API_KEY`

### B. 手机实时接收推送（任选其一）
- **微信推送（Server酱）**：`SERVERCHAN_KEY`
- **微信推送（PushPlus）**：`PUSHPLUS_TOKEN`
- **企业微信群机器人**：`WECOM_WEBHOOK_URL`
- **飞书群机器人**：`FEISHU_WEBHOOK_URL`
- **Telegram**：`TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`
- **Discord**：`DISCORD_WEBHOOK_URL`

---

## 第 3 步：开启 GitHub Actions 定时运行（2 分钟）

1. 进入仓库 `Settings` → `Actions` → `General`：
   - 在 **Workflow permissions** 勾选 **`Read and write permissions`**，点击 Save（这样机器人才能自动更新 `site/data/public_feed.json`）。
2. 点开顶部 **`Actions`** 标签 → 选择 **`Alice Radar Remote Automation`** → 点击右侧 **`Run workflow`** 手动触发第一次运行。
3. 看到绿色对勾后，你的手机就已经收到高分机会推送，同时 `reports/latest_digest.md` 和 `site/data/public_feed.json` 已自动更新。之后每 2 小时会自动巡检一次。

---

## 第 4 步：零成本上线你的展示网站（3 分钟）

### 使用 Cloudflare Pages（国内访问较友好，免费不限流量）
1. 登录 Cloudflare Dashboard → **Workers & Pages** → **Create** → **Pages** → **Connect to Git**。
2. 选择你的 GitHub 仓库。
3. 构建设置填：
   - **Framework preset**: `None`
   - **Build command**: 留空
   - **Build output directory**: `site`
4. 点击 **Save and Deploy**，1 分钟内获得 `https://xxx.pages.dev` 专属网站！

> 修改网站上的收款链接和微信号：直接编辑 `config/radar_config.json` 中的 `monetization` 字段并推送，下次运行会自动同步到页面。
