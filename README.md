# Alice Radar — 零固定成本远程外包 & 美元开源赏金多 AI 协同系统

> **在线实时雷达与微信扫码入口**：https://alice.crshaon01.workers.dev/
> **海外 Gumroad 购买入口（\$19 / \$39 / \$149）**：https://crshaon.gumroad.com/l/alice-radar

一套代码同时驱动三条变现路线（**1 + 3 + 4**），固定服务器成本 **$0/月**，并通过「纯规则初筛 + 免费层远程 AI 路由 + 高阶模型按需人工放行」把 Token 消耗压到极低：

- **路线 1（最快见现金）**：每 2 小时自动巡检 **GitHub 美元赏金（Algora/Bounty）**、**V2EX 远程/外包**、**电鸭社区**、**Reddit `r/forhire`**，先用 0-Token 规则评分筛掉 90% 噪音，再调用免费/低价远程 AI 生成中文摘要、工时评估、避坑提示与自荐/PR 话术，推送到微信/企业微信/飞书/Telegram/Discord。
- **路线 3（Micro-SaaS 情报站）**：内置零依赖静态前端（`site/`）+ Cloudflare Worker（`worker/`），可免费部署在 **Cloudflare Pages / Vercel / GitHub Pages**，自带 VIP 微信推送订阅与外包预约转化入口。
- **路线 4（数字商品源码包）**：内置中英文商品上架文案与 10 分钟买家部署手册（`product/`），可直接上架闲鱼 / 小红书 / 爱发电 / Gumroad 自动发货变现。

---

## 目录结构

```text
cashflow-radar/
├── config/radar_config.json       # 关键词规则、评分阈值与变现转化链接配置
├── src/                           # 纯 Python 3.12 标准库（零 pip 依赖）
│   ├── models.py                  # Opportunity 数据模型
│   ├── sources.py                 # GitHub Bounty / V2EX / 电鸭 / Reddit 采集器 + Demo 数据
│   ├── scorer.py                  # 第 0 层：0-Token 规则评分与垃圾过滤
│   ├── llm_router.py              # 第 1 层：Cloudflare AI -> Gemini -> OpenRouter -> DeepSeek -> 规则兜底
│   ├── notifier.py                # 微信(Server酱/PushPlus)/企微/飞书/TG/Discord 推送
│   ├── publisher.py               # 生成 data/seen.json, site/data/public_feed.json, reports/latest_digest.md
│   └── main.py                    # CLI 入口
├── site/                          # 路线 3 静态前端（直接部署至 Vercel / Cloudflare Pages）
├── worker/                        # 可选零依赖 Cloudflare Worker（边缘缓存 + Workers AI 代理）
├── .github/workflows/radar.yml    # 每 2 小时自动运行并提交更新 [skip ci]
├── product/                       # 路线 4 中英文数字商品上架文案 & 买家速成手册
├── docs/MONETIZATION_PLAYBOOK.md  # 港卡/香港Mastercard/微信收款闭环 & 14天冲刺清单
└── tests/test_pipeline.py         # 自动化单元测试
```

---

## 本地快速验证（Python 3.12，无需安装任何第三方包）

```powershell
# 1. 运行全套单元测试
python -m unittest discover -s tests -v

# 2. 用内置 Demo 数据演练完整流水线（不发外部推送、不耗费 Token）
python -m src.main --demo --dry-run

# 3. 本地预览路线 3 网页看板（然后浏览器打开 http://localhost:8080）
python -m http.server 8080 -d site
```

---

## 远程零成本上线步骤

1. 推送本仓库到你的 GitHub（仓库 Settings → Actions → General 勾选 **Read and write permissions**）。
2. 在 GitHub Secrets 添加至少 1 个免费 AI Key（推荐 `GEMINI_API_KEY` 或 `CF_ACCOUNT_ID` + `CF_API_TOKEN`）和 1 个通知通道（如 `SERVERCHAN_KEY` / `FEISHU_WEBHOOK_URL` / `WECOM_WEBHOOK_URL`）。
3. 进入 GitHub **Actions** 手动触发一次 `Alice Radar Remote Automation`（仓库：[ShaunXD2233/alice](https://github.com/ShaunXD2233/alice)），之后每 2 小时自动运行。
4. 在 **Cloudflare Pages** 或 **Vercel** 连接本仓库，将构建输出目录设为 `site`（构建命令留空），即刻上线专属情报站。
5. 完整变现与收款指南见 [docs/MONETIZATION_PLAYBOOK.md](./docs/MONETIZATION_PLAYBOOK.md)。
