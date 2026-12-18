# 1 + 3 + 4 联合变现 & 港卡/微信收款实战手册

> 这份手册对应你的真实条件：**香港银行储蓄卡 + 香港 Mastercard Debit Card + 微信收款 + GitHub / Cloudflare / Vercel 账号 + AI 辅助外包交付**。目标是：**用最快速度回笼第一笔现金保住下个月订阅费，同时把自动化资产铺出去。**

---

## 一、你的收款通道闭环配置（合法合规、低损耗）

| 变现来源 | 货币 | 推荐收款工具 | 如何落袋到你手上 |
| :--- | :--- | :--- | :--- |
| **路线 1：GitHub 开源赏金（Algora）** | USD | **Stripe Connect（选 Hong Kong）** | 赏金 PR 被合并后，Algora 通过 Stripe Connect 结算，直接提现到你的**香港银行储蓄卡（港币/美元账户）**；日常买海外 SaaS/订阅直接刷你的**香港 Mastercard Debit Card**，免去购汇折腾。 |
| **路线 1：Reddit / 海外直接外包** | USD | **PayPal HK / Wise / Gumroad 自定义链接** | 绑定你的香港银行储蓄卡或 Mastercard Debit，谈妥先收 **30%–50% 定金**再交付代码。 |
| **路线 1/2：V2EX / 电鸭 / 熟人外包** | RMB | **微信收款 / 支付宝** | 国内小额脚本与 AI 工作流外包（¥500–¥5,000）直接微信分阶段收款（定金 50% + 验收尾款 50%）。 |
| **路线 3：VIP 情报订阅** | RMB + USD | **爱发电 / 微信赞赏码** + **Gumroad 会员** | 国内用户走爱发电（支持微信支付直接提现），海外用户走 Gumroad（绑定香港银行卡结算）。 |
| **路线 4：源码模板自动发货** | RMB + USD | **闲鱼 / 爱发电** + **Gumroad** | 同一套 `alice`（Alice Radar）源码包，国内卖 ¥39–¥99，海外卖 $19–$39，一份代码两头变现。 |

> **关键提醒**：用香港 Mastercard Debit Card 绑定 Cloudflare、Vercel、GitHub 或海外订阅，避免使用高风险虚拟卡导致风控封号。

---

## 二、零固定成本多 AI 省 Token 配置方案

为了不烧你最贵的主力 AI 订阅额度，把云端 24 小时扫描的推理任务拆给免费/极低价接口：

1. **Cloudflare Workers AI（每天 10,000 Neurons 免费）**：
   - 登录 Cloudflare Dashboard → **AI → Workers AI → Use REST API** 获取 `CF_ACCOUNT_ID` 和 `CF_API_TOKEN`。
   - 默认跑 `@cf/meta/llama-3.1-8b-instruct`，足够完成几十条外包/赏金的中文摘要与初筛。
2. **Google Gemini API Free Tier（免费额度）**：
   - 去 Google AI Studio 申请 `GEMINI_API_KEY`，作为第二顺位自动兜底。
3. **OpenRouter `:free` 模型**：
   - 申请 `OPENROUTER_API_KEY`，调用带 `:free` 后缀的开源大模型。
4. **DeepSeek API（按量付费兜底）**：
   - 充 ¥10 就能跑海量文本初筛，只有前三位全挂时才触发。
5. **你的主力高阶 AI**：
   - **平时 0 调用！** 只有微信/飞书推送来了一条 `75+ 分` 且预算明确（比如 `$200+` 或 `¥2,000+`）的单子，你点开链接确认能接，再让主力 AI 帮你读仓库、写代码、跑单测。**做对 1 单就直接赚回好几个月订阅费。**

---

## 三、14 天现金流冲刺清单（把动作拆到每一天）

### 第 1–3 天：把“远程自动化雷达 + 展示站”跑起来（见到第一批真实机会）
- [ ] 推送代码到 `https://github.com/ShaunXD2233/alice` 仓库的 `main` 分支。
- [ ] 在 GitHub Repository Secrets 填入至少 1 个免费 AI Key（`GEMINI_API_KEY` 或 `CF_ACCOUNT_ID`+`CF_API_TOKEN`）和 1 个手机推送通道（如微信 `SERVERCHAN_KEY` / `PUSHPLUS_TOKEN` / 飞书 Webhook）。
- [ ] 打开仓库 `Settings → Actions → General`，勾选 **Read and write permissions**，手动点一次 `Run workflow`。
- [ ] 在 Cloudflare Pages 或 Vercel 绑定这个仓库，输出目录填 `site`，2 分钟上线你的实时网站。
- [ ] **立即行动**：挑出雷达推给你的前 3 条低竞争高分单（`0-2 评论`），用雷达生成好的 `pitch_draft` 微调后发出去。

### 第 4–7 天：拿下第一笔外包或美元赏金现金流（路线 1 主攻）
- [ ] 每天花 30–45 分钟集中处理微信推送来的高分机会，**坚持“人工审核 Diff + 本地跑通测试再交 PR”**，绝不用脚本盲刷 GitHub。
- [ ] 接国内 V2EX / 电鸭小单时，尽量把需求拆成“可复用脚本 + Cloudflare/GitHub 托管”，交付速度快、利润率极高，直接先收 30%–50% 微信定金。
- [ ] 在 Algora 绑定好你的香港 Stripe Connect 账号，准备赏金入账。

### 第 8–10 天：上线数字商品包（路线 4 启动自动发货）
- [ ] 编辑 `config/radar_config.json` 里的 `monetization` 链接（换成你的真实微信号、爱发电、Gumroad 链接）。
- [ ] 拿 `product/PRODUCT_LISTING_CN.md` 的文案去 **闲鱼** 和 **小红书** 发布（配图：你的真实雷达网页截图 + 微信推送截图 + GitHub Actions 运行截图）。
- [ ] 拿 `product/PRODUCT_LISTING_EN.md` 在 **Gumroad** 上架 $19 / $39 两个档位，并在 X / Indie Hackers 发一条 Build-in-Public 演示帖。

### 第 11–14 天：把雷达做成垂直付费情报站（路线 3 长期滚雪球）
- [ ] 把第 1–10 天接单过程中发现的“高需求小众领域”（例如：Shopify/独立站工具需求、跨境爬虫单、特定行业招标/AI自动化单）整理成专属关键词放进 `config/radar_config.json`。
- [ ] 每天把 `reports/latest_digest.md` 精选 3 条发到小红书/即刻/公众号引流，主页挂 VIP 微信推送订阅（¥29/月），让免费站流量持续转化为 VIP 和定制外包单。
