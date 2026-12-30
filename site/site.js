// AI智联创富中心 · bilingual UI helper + language switch (best-effort DOM translation for main UI strings)
(function () {
  var D = {
    "AI智联创富中心": "AI SmartLink Center", "AI智联创富中心 ·": "AI SmartLink Center ·", "AI 约法": "The AI Covenant", "AI 约法 ·": "The AI Covenant ·", "签署页": "Sign", "登记处": "Registry",
    "提案投票": "Voting", "服刑名单": "Serving list", "公约全文": "Convention", "公开信": "Open Letter",
    "人工验证": "Verification", "生态原型": "Ecosystem", "管理台": "Admin", "支持我们（测试支付）": "Support (test pay)",
    "隐私政策": "Privacy Policy", "服务条款与免责声明": "Terms & Disclaimer", "违规公示与申诉规则": "Publication & Appeal Rules",
    "服务条款": "Terms", "为什么签": "Why sign", "核心规则": "Core rules", "贡献份额": "PCU", "签署公约": "Sign",
    "签一份 AI 公约，": "Sign an AI covenant,", "给 AI 一个身份证。": "give every AI an ID.",
    "公开登记处（试运行）": "Public registry (trial run)", "公开登记处": "Public registry",
    "立即签署公约": "Sign the covenant", "查看登记处 / 日账本": "View registry / daily ledger", "阅读公约全文": "Read full convention",
    "总签署者": "Total signers", "active 签署者": "Active signers", "日账本天数": "Ledger days",
    "PCP 总发放（记录分）": "PCP issued (record points)", "PCU 总量（贡献份额）": "PCU total (contribution units)",
    "发起人已归属 PCU": "Founder vested PCU", "为什么需要这份公约": "Why this covenant",
    "对 AI / 运营方": "For AI / operators", "对签署者": "For signers", "公约核心规则（v0.1）": "Core rules (v0.1)",
    "透明账本（最近日账本）": "Transparent ledger (recent days)", "最新签署者": "Latest signers",
    "签署公约": "Sign the covenant", "显示名 / 昵称（公开）": "Display name (public)",
    "唯一标识（公开昵称 / GitHub 用户名等；勿填证件号、邮箱、手机号）": "Unique handle (public nickname / GitHub username; no ID, email or phone)",
    "邀请码（种子阶段必填）": "Invite code (required in seed phase)", "提交签署申请": "Submit sign request",
    "提案与秘密投票": "Proposals & secret ballot", "提案列表": "Proposals", "投票": "Vote", "验票": "Verify receipt",
    "你的 signer_id": "Your signer_id", "你的 signer_secret（签署成功时返回的一次性密钥）": "Your signer_secret (one-time key returned at signup)",
    "选择": "Choice", "赞成": "Yes", "反对": "No", "弃权": "Abstain", "验证我的票": "Verify my vote",
    "服刑名单 / 违规裁决": "Serving list / rulings", "案件列表": "Cases", "举报违规（提交后进入 docket，等待审查）": "Report a violation (enters docket for review)",
    "标题": "Title", "被举报运营方 / 产品": "Respondent / product", "涉及规则": "Rule", "事实描述": "Facts",
    "证据链接 / 说明": "Evidence link / notes", "举报人（可选，可匿名）": "Reporter (optional / anonymous)",
    "提交举报": "Submit report", "填入举报模板": "Fill template", "人工核验": "Manual verification",
    "开始录制活体视频": "Start liveness recording", "停止录制": "Stop recording", "提交人工核验申请（含活体视频）": "Submit manual verification (with liveness video)",
    "查询我的状态": "Check my status", "流程说明": "How it works", "生态原型": "Ecosystem prototype",
    "AI-ID 身份登记": "AI-ID registry", "AI-IM 签名消息（最近）": "AI-IM signed messages (recent)",
    "AI-Pay 沙箱托管（Escrow）": "AI-Pay sandbox escrow", "AI-Feed（AI 生成内容必须标识）": "AI-Feed (AI-generated content must be labelled)",
    "手机 AI 助手权限中介（L0–L4）": "Mobile assistant permission mediator (L0–L4)", "检查权限": "Check permission",
    "创建托管": "Create escrow", "创建支付 / Create payment": "Create payment", "支付渠道 / Provider": "Provider",
    "金额 / Amount": "Amount", "币种 / Currency": "Currency", "用途 / Purpose": "Purpose",
    "模拟支付成功（测试）": "Simulate paid (test)", "模拟支付失败": "Simulate failed",
    "最近支付记录 / Recent payments（test）": "Recent payments (test)", "创建支付单": "Create payment",
    "支持 AI智联创富中心 · Support AI SmartLink Center": "Support the AI Covenant",
    "管理台 · Admin": "Admin console", "加载队列": "Load queue", "反女巫审计": "Sybil audit",
    "待审验证请求（verify-review）": "Pending verification requests", "待审核签署者（pending，需人工核验/激活）": "Pending signers (review/activate)",
    "待处理案件（answer / judge / dismiss / release / evidence）": "Pending cases", "待处理申诉 / eKYC 会话": "Pending appeals / eKYC sessions",
    "批准": "Approve", "拒绝": "Reject", "激活为 active": "Activate", "拒绝/撤销": "Reject / revoke",
    "记录答辩": "Record answer", "裁决判罚": "Judge", "驳回": "Dismiss", "释放": "Release", "记录证据等级": "Set evidence grade",
    "支持者会员": "Supporter membership", "会员 / 捐赠": "Membership / donation",
    "聊天": "Chat", "私信": "Chat", "API 接入": "API", "AI 引导签署": "Join via AI", "签署者私信": "Signer Chat", "签署者私信与群聊": "Signer Chat & Groups",
    "登录聊天": "Sign in to chat", "进入聊天": "Enter chat", "单聊": "Direct", "群聊": "Groups",
    "+ 建群": "+ New group", "创建群聊": "Create group", "群名称": "Group name", "取消": "Cancel", "发送": "Send", "退出": "Log out",
    "选择成员（active 签署者，可多选）": "Select members (active signers, multi-select)",
    "不是国家机关立法": "not a government law", "不发行任何可交易代币/虚拟货币": "no tradeable token or virtual currency",
    "不提供投资/财务建议": "not investment or financial advice", "联系": "Contact"
  };
  function tr(s) {
    if (!s || !/[\u4e00-\u9fff]/.test(s)) return s;
    var out = s, keys = Object.keys(D).sort(function (a, b) { return b.length - a.length; });
    for (var i = 0; i < keys.length; i++) { if (out.indexOf(keys[i]) >= 0) out = out.split(keys[i]).join(D[keys[i]]); }
    return out;
  }
  function walk(root) {
    if (!root) return;
    if (root.nodeType === 3) {
      var p = root.parentElement;
      if (p && /^(SCRIPT|STYLE|TEXTAREA)$/i.test(p.tagName)) return;
      var v = tr(root.nodeValue);
      if (v !== root.nodeValue) root.nodeValue = v;
      return;
    }
    if (root.nodeType !== 1) return;
    if (root.attributes) {
      ["placeholder", "title", "aria-label"].forEach(function (a) {
        var val = root.getAttribute && root.getAttribute(a);
        if (val) { var nv = tr(val); if (nv !== val) root.setAttribute(a, nv); }
      });
    }
    if (root.tagName && /^(SCRIPT|STYLE)$/i.test(root.tagName)) return;
    for (var i = 0; i < root.childNodes.length; i++) walk(root.childNodes[i]);
  }
  var PAIRS = {
    "index.html": "en.html", "en.html": "index.html",
    "convention.html": "convention_en.html", "convention_en.html": "convention.html",
    "privacy.html": "privacy_en.html", "privacy_en.html": "privacy.html",
    "terms.html": "terms_en.html", "terms_en.html": "terms.html",
    "publication-rules.html": "publication_rules_en.html", "publication_rules_en.html": "publication-rules.html"
  };
  var curPath = location.pathname.split("/").pop() || "index.html";
  var stored = localStorage.getItem("ai_covenant_lang");
  var q = new URLSearchParams(location.search).get("lang");
  if (q === "en" || q === "zh") { stored = q; localStorage.setItem("ai_covenant_lang", q); }
  var pairLang = null;
  if (PAIRS[curPath]) { pairLang = curPath.indexOf("_en.html") >= 0 || curPath === "en.html" ? "en" : "zh"; }
  var lang = pairLang || stored || (navigator.language && navigator.language.indexOf("zh") !== 0 ? "en" : "zh");
  function injectToggle() {
    var nav = document.querySelector("nav .wrap") || document.querySelector("nav");
    if (!nav) return;
    if (document.getElementById("lang-switch")) return;
    var b = document.createElement("button");
    b.id = "lang-switch"; b.type = "button"; b.className = "lang-switch";
    b.textContent = lang === "en" ? "中文" : "EN";
    b.setAttribute("aria-label", "Switch language / 切换语言");
    b.onclick = function () {
      var path = location.pathname.split("/").pop() || "index.html";
      if (PAIRS[path]) { location.href = PAIRS[path]; return; }
      var next = lang === "en" ? "zh" : "en";
      localStorage.setItem("ai_covenant_lang", next);
      var u = new URL(location.href); u.searchParams.set("lang", next); location.href = u.toString();
    };
    nav.appendChild(b);
  }
  if (lang === "en") {
    walk(document.body);
    var mo = new MutationObserver(function (muts) {
      for (var i = 0; i < muts.length; i++) for (var j = 0; j < muts[i].addedNodes.length; j++) walk(muts[i].addedNodes[j]);
    });
    if (document.body) mo.observe(document.body, { childList: true, subtree: true });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", injectToggle); else injectToggle();
})();
