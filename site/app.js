(function () {
  "use strict";

  const state = {
    items: [],
    source: "all",
    minScore: 0,
    query: "",
    sort: "score",
    monetization: {},
  };

  const els = {
    siteTitle: document.getElementById("site-title"),
    siteTagline: document.getElementById("site-tagline"),
    kpiTotal: document.getElementById("kpi-total"),
    kpiHigh: document.getElementById("kpi-high"),
    kpiPool: document.getElementById("kpi-pool"),
    kpiUpdated: document.getElementById("kpi-updated"),
    kpiSources: document.getElementById("kpi-sources"),
    feedAlert: document.getElementById("feed-alert"),
    feedList: document.getElementById("feed-list"),
    searchInput: document.getElementById("search-input"),
    sortSelect: document.getElementById("sort-select"),
    themeToggle: document.getElementById("theme-toggle"),
    vipCnLink: document.getElementById("vip-cn-link"),
    vipGlobalLink: document.getElementById("vip-global-link"),
    templateLink: document.getElementById("template-link"),
    templateGumroadLink: document.getElementById("template-gumroad-link"),
    wechatContact: document.getElementById("wechat-contact"),
    serviceIssueLink: document.getElementById("service-issue-link"),
    qrModal: document.getElementById("wechat-pay-modal"),
    qrModalTitle: document.getElementById("qr-modal-title"),
    qrImg: document.getElementById("qr-img"),
    qrFulfillLink: document.getElementById("qr-fulfill-link"),
  };

  function escapeHtml(str) {
    const text = str === null || str === undefined ? "" : String(str);
    return text
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showAlert(msg) {
    els.feedAlert.textContent = msg;
    els.feedAlert.classList.remove("hidden");
  }

  function copyText(text, btn) {
    if (!navigator.clipboard) {
      window.prompt("请复制以下内容:", text);
      return;
    }
    navigator.clipboard.writeText(text).then(function () {
      if (!btn) return;
      const prev = btn.textContent;
      btn.textContent = "已复制";
      setTimeout(function () {
        btn.textContent = prev;
      }, 1500);
    });
  }

  function sourceLabel(src) {
    const map = {
      github_bounty: "GitHub 赏金",
      hn_freelance: "HN 自由职业",
      remoteok: "RemoteOK",
      v2ex: "V2EX",
      eleduck: "电鸭社区",
      reddit_forhire: "Reddit Hiring",
    };
    return map[src] || src;
  }

  function renderMonetization(m) {
    if (!m) return;
    if (m.site_title) els.siteTitle.textContent = m.site_title;
    if (m.site_tagline) els.siteTagline.textContent = m.site_tagline;
    if (m.vip_payment_url_cn) els.vipCnLink.href = m.vip_payment_url_cn;
    if (m.vip_payment_url_global) els.vipGlobalLink.href = m.vip_payment_url_global;
    if (m.template_product_url) els.templateLink.href = m.template_product_url;
    if (m.gumroad_product_url && els.templateGumroadLink) {
      els.templateGumroadLink.href = m.gumroad_product_url;
    }
    if (m.wechat_contact_placeholder) {
      els.wechatContact.textContent = m.wechat_contact_placeholder;
    }
    if (m.wechat_pay_qr && els.qrImg) {
      els.qrImg.src = m.wechat_pay_qr;
    }
    if (m.contact_url) {
      if (els.qrFulfillLink) els.qrFulfillLink.href = m.contact_url;
      if (els.serviceIssueLink) els.serviceIssueLink.href = m.contact_url;
    }
  }

  function openQrModal(context) {
    if (!els.qrModal) return;
    const titles = {
      vip: "开通 Alice Radar VIP 微信/飞书实时推送（¥29/月）",
      template: "获取 Alice Radar 同款全套源码模板（¥39 / ¥99）",
      freelance: "预约 AI 自动化 / 爬虫 / Cloudflare 外包定制",
    };
    if (els.qrModalTitle) {
      els.qrModalTitle.textContent = titles[context] || "Alice Radar 微信扫码订阅 / 获取源码";
    }
    els.qrModal.classList.remove("hidden");
  }

  function closeQrModal() {
    if (!els.qrModal) return;
    els.qrModal.classList.add("hidden");
  }

  function renderStats(stats) {
    if (!stats) return;
    els.kpiTotal.textContent = String(stats.total_items || 0);
    els.kpiHigh.textContent = String(stats.high_score_count || 0);
    const pool = Number(stats.estimated_pool_usd || 0);
    els.kpiPool.textContent = "$" + pool.toLocaleString("en-US", { maximumFractionDigits: 0 });
    els.kpiUpdated.textContent = stats.updated_cst || stats.updated_utc || "--";
    if (stats.source_breakdown) {
      const parts = Object.entries(stats.source_breakdown).map(function (kv) {
        return sourceLabel(kv[0]) + " " + kv[1];
      });
      if (parts.length) els.kpiSources.textContent = parts.join(" · ");
    }
  }

  function getFilteredItems() {
    const q = state.query.trim().toLowerCase();
    const filtered = state.items.filter(function (item) {
      if (state.source !== "all" && item.source !== state.source) return false;
      if ((item.score || 0) < state.minScore) return false;
      if (q) {
        const hay = [
          item.title,
          item.summary,
          (item.tags || []).join(" "),
          item.ai_triage ? item.ai_triage.summary_zh : "",
        ]
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    filtered.sort(function (a, b) {
      if (state.sort === "budget") {
        return (b.budget_usd_est || 0) - (a.budget_usd_est || 0) || (b.score || 0) - (a.score || 0);
      }
      if (state.sort === "newest") {
        return String(b.created_at || b.fetched_at).localeCompare(String(a.created_at || a.fetched_at));
      }
      return (b.score || 0) - (a.score || 0) || (b.budget_usd_est || 0) - (a.budget_usd_est || 0);
    });
    return filtered;
  }

  function renderFeed() {
    const items = getFilteredItems();
    if (!items.length) {
      els.feedList.innerHTML =
        '<div class="empty-state">当前筛选条件下暂无匹配条目，试试降低评分阈值或切换渠道。</div>';
      return;
    }

    const html = items
      .map(function (item) {
        const scoreCls = (item.score || 0) >= 60 ? "badge-score-high" : "badge-score-mid";
        const triage = item.ai_triage;
        const tagsHtml = (item.tags || [])
          .slice(0, 6)
          .map(function (t) {
            return '<span class="tag">' + escapeHtml(t) + "</span>";
          })
          .join("");

        let triageHtml = "";
        if (triage) {
          const pitch = triage.pitch_draft || "";
          const plan = triage.action_plan || "";
          triageHtml =
            '<div class="triage-box">' +
            '<div class="triage-top">' +
            "<span><strong>AI 预研摘要:</strong> " +
            escapeHtml(triage.summary_zh) +
            "</span>" +
            "<span>难度: " +
            escapeHtml(triage.difficulty || "Medium") +
            " · 预估: " +
            escapeHtml(triage.estimated_hours || "2-6h") +
            " · 模型: <code>" +
            escapeHtml(triage.provider || "rule") +
            "</code></span>" +
            "</div>" +
            '<div class="triage-top"><span><strong>风险提示:</strong> ' +
            escapeHtml(triage.red_flags || "低风险") +
            "</span></div>" +
            '<details class="triage-details">' +
            "<summary>查看 3 步交付计划 &amp; 可直接发送的自荐/PR话术</summary>" +
            (plan ? '<pre class="triage-pre">' + escapeHtml(plan) + "</pre>" : "") +
            (pitch ? '<pre class="triage-pre">' + escapeHtml(pitch) + "</pre>" : "") +
            "</details>" +
            "</div>";
        }

        const copyBtnHtml = triage && (triage.pitch_draft || triage.action_plan)
          ? '<button class="btn btn-outline btn-sm copy-pitch-btn" type="button" data-id="' +
            escapeHtml(item.id) +
            '">一键复制自荐/PR方案</button>'
          : "";

        return (
          '<article class="opp-card">' +
          '<div class="opp-header">' +
          '<div class="opp-badges">' +
          '<span class="badge ' +
          scoreCls +
          '">' +
          escapeHtml(item.score) +
          " 分</span>" +
          '<span class="badge badge-budget">' +
          escapeHtml(item.budget_text || "Negotiable") +
          "</span>" +
          '<span class="badge badge-source">' +
          escapeHtml(sourceLabel(item.source)) +
          "</span>" +
          "</div>" +
          '<span class="opp-meta">评论/竞争: ' +
          escapeHtml(item.comments_count || 0) +
          "</span>" +
          "</div>" +
          '<h3 class="opp-title"><a href="' +
          escapeHtml(item.url) +
          '" target="_blank" rel="noopener noreferrer">' +
          escapeHtml(item.title) +
          "</a></h3>" +
          '<p class="opp-summary">' +
          escapeHtml(item.summary) +
          "</p>" +
          triageHtml +
          '<div class="opp-footer">' +
          '<div class="tags">' +
          tagsHtml +
          "</div>" +
          '<div class="card-actions">' +
          copyBtnHtml +
          '<a class="btn btn-primary btn-sm" href="' +
          escapeHtml(item.url) +
          '" target="_blank" rel="noopener noreferrer">查看原帖</a>' +
          "</div>" +
          "</div>" +
          "</article>"
        );
      })
      .join("");

    els.feedList.innerHTML = html;

    els.feedList.querySelectorAll(".copy-pitch-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const id = btn.getAttribute("data-id");
        const found = state.items.find(function (x) {
          return x.id === id;
        });
        if (!found || !found.ai_triage) return;
        const combined = [found.ai_triage.pitch_draft, found.ai_triage.action_plan]
          .filter(Boolean)
          .join("\n\n---\n");
        copyText(combined, btn);
      });
    });
  }

  function bindEvents() {
    document.querySelectorAll("#source-tabs .tab").forEach(function (tab) {
      tab.addEventListener("click", function () {
        document.querySelectorAll("#source-tabs .tab").forEach(function (t) {
          t.classList.remove("active");
        });
        tab.classList.add("active");
        state.source = tab.getAttribute("data-source") || "all";
        renderFeed();
      });
    });

    document.querySelectorAll(".pill-group .pill").forEach(function (pill) {
      pill.addEventListener("click", function () {
        document.querySelectorAll(".pill-group .pill").forEach(function (p) {
          p.classList.remove("active");
        });
        pill.classList.add("active");
        state.minScore = Number(pill.getAttribute("data-min-score") || 0);
        renderFeed();
      });
    });

    els.searchInput.addEventListener("input", function () {
      state.query = els.searchInput.value;
      renderFeed();
    });

    els.sortSelect.addEventListener("change", function () {
      state.sort = els.sortSelect.value;
      renderFeed();
    });

    els.themeToggle.addEventListener("click", function () {
      const root = document.documentElement;
      const isDark = root.getAttribute("data-theme") !== "light";
      root.setAttribute("data-theme", isDark ? "light" : "dark");
      els.themeToggle.textContent = isDark ? "深色模式" : "浅色模式";
    });

    document.querySelectorAll('[data-open-qr], a[href="#wechat-pay-modal"]').forEach(function (trigger) {
      trigger.addEventListener("click", function (ev) {
        const href = trigger.getAttribute("href");
        if (!href || href === "#wechat-pay-modal") {
          ev.preventDefault();
          openQrModal(trigger.getAttribute("data-open-qr") || "vip");
        }
      });
    });

    document.querySelectorAll('[data-close-modal="true"], #modal-close-btn').forEach(function (el) {
      el.addEventListener("click", closeQrModal);
    });

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {
        closeQrModal();
      }
    });
  }

  async function init() {
    bindEvents();

    if (window.location.protocol === "file:") {
      showAlert(
        "当前通过 file:// 直接打开本地文件，浏览器会拦截 fetch。请在项目根目录运行 `python -m http.server 8080 -d site` 后访问 http://localhost:8080，或直接部署到 Vercel / Cloudflare Pages。"
      );
      return;
    }

    try {
      const resp = await fetch("./data/public_feed.json", { cache: "no-store" });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const data = await resp.json();
      state.items = Array.isArray(data.items) ? data.items : [];
      state.monetization = data.monetization || {};
      renderMonetization(state.monetization);
      renderStats(data.stats);
      renderFeed();
    } catch (err) {
      showAlert(
        "暂时无法加载 ./data/public_feed.json（" +
          err.message +
          "）。请先运行 `python -m src.main --demo --dry-run` 生成初始数据。"
      );
    }
  }

  init();
})();
