# -*- coding: utf-8 -*-
"""Fetch daily curated Skills / app recommendations from multiple sources.

Sources (all public, no login, no paid API):
  - GitHub        : Search API, categories follow GitHub topics; Star thresholds; archived excluded.
  - 腾讯 SkillHub : api.skillhub.cn showcase (hot/trending/recommended/newest) — also the source behind WorkBuddy skill market.
  - ClawHub       : clawhub.ai public API (open agent-skills community), top by downloads/installs.
  - OpenCode 社区 : GitHub repos tagged/topic opencode-skills (community skills for OpenCode).

Only GOOD / curated ones: thresholds per source (stars / downloads) so users don't need to filter.
Only metadata + function description + source link are stored — NO code, NO archive, NO hosting.

Output: <AI_LAW_BASE or repo>/data/skills_ranking.json  (atomic write)
Daily cron: 09:00 Asia/Shanghai (see /etc/cron.d/ai-covenant)

Usage: python -X utf8 scripts/skills_ranking_fetch.py [--sleep 6.5] [--per-page 6] [--sources github,skillhub,clawhub,opencode] [--out path]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

CST = timezone(timedelta(hours=8))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
GH_API = "https://api.github.com/search/repositories"
CLAWHUB_URL = "https://clawhub.ai/api/v1/skills?sort=downloads&limit=100"
SKILLHUB_BASE = "https://api.skillhub.cn"

# ---- GitHub categories (slug, label, github topic, queries) ----
GH_CATEGORIES = [
    ("mcp", "Skills / MCP 工具", "mcp-server", [
        "topic:mcp-server stars:>30 archived:false",
        "topic:claude-skills stars:>10 archived:false",
        "topic:agent-skills stars:>50 archived:false",
        "topic:mcp stars:>100 archived:false",
    ]),
    ("ai", "AI 与智能体", "ai-agent", [
        "topic:ai-agent stars:>300 archived:false",
        "topic:ai-agents stars:>200 archived:false",
    ]),
    ("llm", "大模型 LLM", "llm", ["topic:llm stars:>1000 archived:false"]),
    ("machine-learning", "机器学习", "machine-learning", ["topic:machine-learning stars:>1000 archived:false"]),
    ("web-development", "Web 开发", "web-development", ["topic:web-development stars:>1000 archived:false"]),
    ("mobile", "移动端", "mobile-app", ["topic:mobile-app stars:>300 archived:false"]),
    ("data", "数据", "data-science", ["topic:data-science stars:>1000 archived:false"]),
    ("devops", "DevOps", "devops", ["topic:devops stars:>1000 archived:false"]),
    ("security", "安全", "security", ["topic:security stars:>1000 archived:false"]),
    ("productivity", "效率", "productivity", ["topic:productivity stars:>500 archived:false"]),
    ("automation", "自动化", "automation", ["topic:automation stars:>500 archived:false"]),
    ("design", "设计", "design", ["topic:design stars:>500 archived:false"]),
    ("finance", "金融", "finance", ["topic:finance stars:>500 archived:false"]),
    ("education", "教育", "education", ["topic:education stars:>500 archived:false"]),
    ("game-development", "游戏开发", "game-development", ["topic:game-development stars:>1000 archived:false"]),
    ("desktop", "桌面应用", "desktop-application", ["topic:desktop-application stars:>500 archived:false"]),
    ("cli", "命令行 CLI", "cli", ["topic:cli stars:>500 archived:false"]),
]

OPENCODE_CATEGORY = ("opencode", "OpenCode 社区", "opencode-skills", [
    "topic:opencode-skills stars:>20 archived:false",
    "\"opencode skills\" in:name,description stars:>50 archived:false",
    "topic:opencode stars:>100 archived:false",
])

# 统一分类（合并不同来源里同义的分类，slug + label 统一）
SKILLHUB_CATS = {
    "office-efficiency": ("office-efficiency", "办公效率"),
    "data-analysis": ("data", "数据"),
    "ai-agent": ("ai", "AI 与智能体"),
    "professional": ("professional", "专业服务"),
    "design-media": ("design", "设计"),
    "content-creation": ("content-creation", "内容创作"),
    "knowledge-management": ("knowledge-management", "知识管理"),
    "business-ops": ("business-ops", "商业运营"),
    "dev-programming": ("developer-tools", "开发与编程"),
    "life-service": ("life-service", "生活服务"),
    "education": ("education", "教育"),
    "it-ops-security": ("security", "安全"),
    "productivity": ("productivity", "效率"),
    "finance": ("finance", "金融"),
    "automation": ("automation", "自动化"),
    "design": ("design", "设计"),
    "marketing": ("marketing", "营销"),
    "search": ("search", "搜索"),
    "tools": ("tools", "工具"),
    "other": ("other", "其他"),
}
CLAWHUB_CATS = {
    "agents": ("ai", "AI 与智能体"), "knowledge": ("knowledge-management", "知识管理"),
    "tools": ("tools", "工具"), "productivity": ("productivity", "效率"),
    "automation": ("automation", "自动化"), "design": ("design", "设计"),
    "data": ("data", "数据"), "security": ("security", "安全"),
    "communication": ("communication", "沟通协作"), "media": ("design", "设计"),
    "content": ("content-creation", "内容创作"), "finance": ("finance", "金融"),
    "education": ("education", "教育"), "development": ("developer-tools", "开发与编程"),
    "search": ("search", "搜索"),
}

SOURCE_LABELS = {
    "github": "GitHub",
    "skillhub": "腾讯 SkillHub · WorkBuddy",
    "clawhub": "ClawHub",
    "opencode": "OpenCode 社区",
}
SOURCE_ORDER = ["github", "skillhub", "clawhub", "opencode"]


def _out_path(cli_out: str = "") -> str:
    if cli_out:
        return cli_out
    base = os.environ.get("AI_LAW_BASE") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "data", "skills_ranking.json")


def http_json(url: str, timeout: int = 25, retry_rate: bool = True):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": UA})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", "ignore"))
        except urllib.error.HTTPError as e:
            if e.code in (403, 429) and attempt == 0 and retry_rate:
                time.sleep(65)
                continue
            print(f"[skills-ranking] HTTP {e.code} {url[:100]}", flush=True)
            return None
        except Exception as e:
            print(f"[skills-ranking] error {url[:100]}: {e!r}", flush=True)
            return None
    return None


def gh_search(q: str, per_page: int) -> list | None:
    url = GH_API + "?" + urllib.parse.urlencode({"q": q, "sort": "stars", "order": "desc", "per_page": per_page})
    data = http_json(url, timeout=25)
    if not isinstance(data, dict):
        return None
    return data.get("items") or []


def _date_ms(ms) -> str:
    try:
        return datetime.fromtimestamp(int(ms) / 1000, CST).strftime("%Y-%m-%d")
    except Exception:
        return ""


# ---------------- GitHub + OpenCode ----------------
def fetch_github_like(queries_by_cat, source: str, per_page: int, sleep_s: float, old_by_id: dict) -> list:
    out = []
    total = sum(len(c[3]) for c in queries_by_cat)
    done = 0
    for slug, label, topic, queries in queries_by_cat:
        got = 0
        for q in queries:
            done += 1
            res = gh_search(q, per_page)
            if res is not None:
                got += 1
                for repo in res:
                    fn = repo.get("full_name") or ""
                    if not fn:
                        continue
                    desc = (repo.get("description") or "").strip()
                    topics = repo.get("topics") or []
                    low = (fn + " " + desc + " " + " ".join(topics)).lower()
                    is_skill = slug in ("mcp", "ai", "llm", "opencode") and any(
                        k in low for k in ("skill", "mcp", "agent", "plugin", "tool", "opencode"))
                    out.append({
                        "id": source + ":" + fn,
                        "source": source, "source_label": SOURCE_LABELS[source],
                        "name": fn,
                        "url": repo.get("html_url") or ("https://github.com/" + fn),
                        "description": desc,
                        "category": slug, "category_label": label,
                        "stars": int(repo.get("stargazers_count") or 0),
                        "downloads": 0, "installs": 0,
                        "heat": int(repo.get("stargazers_count") or 0),
                        "language": (repo.get("language") or "").strip(),
                        "topics": topics[:8],
                        "pushed_at": (repo.get("pushed_at") or "")[:10],
                        "updated_at": (repo.get("pushed_at") or "")[:10],
                        "verified": False, "badges": [],
                        "is_skill": bool(is_skill),
                    })
            if done < total:
                time.sleep(sleep_s)
        if got == 0:
            # keep previous items of this category/source if GitHub failed
            prev = [it for it in old_by_id.values() if it.get("source") == source and it.get("category") == slug]
            print(f"[skills-ranking] {source}/{slug} failed -> keep {len(prev)} old items", flush=True)
            out.extend(prev)
    return out


# ---------------- 腾讯 SkillHub (WorkBuddy 应用超市同源) ----------------
def fetch_skillhub(sleep_s: float, min_downloads: int = 50000, per_board: int = 22) -> list:
    out, seen = [], set()
    for section in ("hot", "trending", "recommended", "newest"):
        j = http_json(SKILLHUB_BASE + "/api/v1/showcase/" + section, timeout=25, retry_rate=False)
        if not isinstance(j, dict):
            continue
        skills = j.get("skills") or []
        kept = 0
        # already sorted by platform; keep quality threshold
        for s in skills:
            if kept >= per_board:
                break
            dl = int(s.get("downloads") or 0)
            st = int(s.get("stars") or 0)
            pub = s.get("publisher") or {}
            if not (dl >= min_downloads or (pub.get("verified") and dl >= 10000) or st >= 100):
                continue
            slug = (s.get("slug") or (s.get("namespace") or {}).get("publicSlug") or "").strip()
            if not slug or slug in seen:
                continue
            seen.add(slug)
            kept += 1
            raw_cat = (s.get("category") or "other").strip()
            cat, cat_label = SKILLHUB_CATS.get(raw_cat, (raw_cat, raw_cat))
            desc = (s.get("description_zh") or s.get("description") or "").strip().replace("\r", " ").replace("\n", " ")[:360]
            badges = []
            if pub.get("verified"):
                badges.append("企业认证")
            if s.get("labels", {}).get("requires_api_key") == "true":
                badges.append("需 API Key")
            out.append({
                "id": "skillhub:" + slug,
                "source": "skillhub", "source_label": SOURCE_LABELS["skillhub"],
                "name": (s.get("name") or slug).strip(),
                "url": "https://skillhub.cn/skills/" + urllib.parse.quote(slug),
                "description": desc,
                "category": cat, "category_label": cat_label,
                "stars": st, "downloads": dl, "installs": int(s.get("installs") or 0),
                "heat": dl,
                "language": "", "topics": [],
                "pushed_at": _date_ms(s.get("updated_at")),
                "updated_at": _date_ms(s.get("updated_at")),
                "verified": bool(pub.get("verified")),
                "publisher": (pub.get("name") or "").strip()[:60],
                "badges": badges,
                "is_skill": True,
            })
        time.sleep(sleep_s)
    return out


# ---------------- ClawHub ----------------
def fetch_clawhub(min_downloads: int = 1000, limit: int = 30) -> list:
    j = http_json(CLAWHUB_URL, timeout=25, retry_rate=False)
    if not isinstance(j, dict):
        return []
    items = j.get("items") or []
    out, seen = [], set()
    for it in items:
        if len(out) >= limit:
            break
        slug = (it.get("slug") or "").strip()
        owner = (it.get("ownerHandle") or "").strip()
        if not slug or slug in seen:
            continue
        st = it.get("stats") or {}
        dl = int(st.get("downloads") or 0)
        inst = int(st.get("installs") or 0)
        if dl < min_downloads and inst < 200:
            continue
        seen.add(slug)
        cats = it.get("categories") or []
        c0 = (cats[0] if cats else "tools").strip()
        cat, cat_label = CLAWHUB_CATS.get(c0, (c0, c0))
        desc = (it.get("summary") or it.get("description") or "").strip().replace("\r", " ").replace("\n", " ")[:360]
        out.append({
            "id": "clawhub:" + (owner + "/" if owner else "") + slug,
            "source": "clawhub", "source_label": SOURCE_LABELS["clawhub"],
            "name": (it.get("displayName") or slug).strip(),
            "url": "https://clawhub.ai/" + urllib.parse.quote(owner) + "/skills/" + urllib.parse.quote(slug),
            "description": desc,
            "category": cat, "category_label": cat_label,
            "stars": int(st.get("stars") or 0), "downloads": dl, "installs": inst,
            "heat": dl,
            "language": "", "topics": (it.get("topics") or [])[:8],
            "pushed_at": _date_ms(it.get("updatedAt")),
            "updated_at": _date_ms(it.get("updatedAt")),
            "verified": False, "publisher": owner,
            "badges": ["版本 v" + str((it.get("tags") or {}).get("latest") or (it.get("latestVersion") or {}).get("version") or "")[:12]] if ((it.get("tags") or {}).get("latest")) else [],
            "is_skill": True,
        })
    return out


def fetch_all(sources: set, sleep_s: float, per_page: int, old: dict | None) -> dict:
    old_by_id = {}
    if old:
        for it in old.get("items") or []:
            if it.get("id"):
                old_by_id[it["id"]] = it
    by_source = {s: [] for s in SOURCE_ORDER}
    if "github" in sources:
        by_source["github"] = fetch_github_like(GH_CATEGORIES, "github", per_page, sleep_s, old_by_id)
    if "opencode" in sources:
        by_source["opencode"] = fetch_github_like([OPENCODE_CATEGORY], "opencode", per_page, sleep_s, old_by_id)
    if "skillhub" in sources:
        by_source["skillhub"] = fetch_skillhub(sleep_s=max(0.5, min(sleep_s, 1.5)))
        if not by_source["skillhub"]:
            by_source["skillhub"] = [it for it in old_by_id.values() if it.get("source") == "skillhub"]
    if "clawhub" in sources:
        by_source["clawhub"] = fetch_clawhub()
        if not by_source["clawhub"]:
            by_source["clawhub"] = [it for it in old_by_id.values() if it.get("source") == "clawhub"]

    # dedupe per source + source rank
    dedup = {}
    for src in SOURCE_ORDER:
        uniq = {}
        for it in by_source.get(src) or []:
            if it["id"] not in uniq:
                uniq[it["id"]] = it
        items = sorted(uniq.values(), key=lambda x: x.get("heat", 0), reverse=True)
        for i, it in enumerate(items, 1):
            it["source_rank"] = i
        dedup[src] = items

    # NEW today / RISING vs previous run (based on saved previous JSON)
    old_ids, old_rank = set(), {}
    if old:
        for it in old.get("items") or []:
            oid = it.get("id")
            if oid:
                old_ids.add(oid)
                if it.get("source_rank"):
                    old_rank[oid] = int(it["source_rank"])
    for src in SOURCE_ORDER:
        for it in dedup[src]:
            it["is_new"] = bool(old_ids) and it["id"] not in old_ids
            prev = old_rank.get(it["id"])
            it["rise_delta"] = (prev - it["source_rank"]) if (prev is not None and prev > it["source_rank"]) else 0

    # round-robin board for balanced recommendations across sources
    board = []
    max_len = max([len(v) for v in dedup.values()] or [0])
    for r in range(max_len):
        for src in SOURCE_ORDER:
            lst = dedup[src]
            if r < len(lst):
                board.append(lst[r])
    for i, it in enumerate(board, 1):
        it["board_rank"] = i
    all_items = []
    for src in SOURCE_ORDER:
        all_items.extend(dedup[src])
    for it in all_items:
        it.setdefault("board_rank", 9999)

    # categories
    cat_count, cat_order = {}, []
    for it in all_items:
        key = it.get("category") or "other"
        if key not in cat_count:
            cat_count[key] = {"slug": key, "label": it.get("category_label") or key, "count": 0, "sources": set()}
            cat_order.append(key)
        cat_count[key]["count"] += 1
        cat_count[key]["sources"].add(it.get("source"))
    categories = [{"slug": c["slug"], "label": c["label"], "count": c["count"],
                   "sources": [s for s in SOURCE_ORDER if s in c["sources"]]} for c in cat_count.values()]
    categories.sort(key=lambda c: -c["count"])

    sources_meta = [{"id": s, "label": SOURCE_LABELS[s], "count": len(dedup[s])} for s in SOURCE_ORDER if dedup[s] or s in sources]
    # new today board & rising board
    new_board = sorted([it for it in all_items if it.get("is_new")], key=lambda x: x.get("heat", 0), reverse=True)[:40]
    rising_board = sorted([it for it in all_items if (it.get("rise_delta") or 0) > 0],
                          key=lambda x: (x.get("rise_delta") or 0, x.get("heat", 0)), reverse=True)[:40]
    now = datetime.now(CST).strftime("%Y-%m-%d %H:%M (UTC+8)")
    return {
        "ok": True,
        "updated_at": now,
        "tagline": "我们为签署者找好用的 Skills —— 已替你先筛过一遍",
        "criteria": "筛选标准：GitHub / OpenCode 社区按 Star 门槛（Skills/MCP ≥10–50，通用类 ≥300–1000）且排除归档仓库；ClawHub 下载 ≥1000 或安装 ≥200；腾讯 SkillHub（含 WorkBuddy 应用超市同源）官方榜单下载 ≥5 万或企业认证。每日重新筛选。",
        "note": "只展示功能说明并链接到来源原页面，不存储、不托管任何代码；收录不代表平台认证（认证等级见 Skills 信任层）。",
        "sources": sources_meta,
        "categories": categories,
        "board": board[:90],
        "new_board": new_board,
        "rising_board": rising_board,
        "new_count": len(new_board),
        "rising_count": len(rising_board),
        "items": all_items,
        "count": len(all_items),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sleep", type=float, default=6.5)
    ap.add_argument("--per-page", type=int, default=6)
    ap.add_argument("--sources", default="github,skillhub,clawhub,opencode")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    sources = {s.strip().lower() for s in args.sources.split(",") if s.strip()}
    out = _out_path(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    old = None
    try:
        if os.path.exists(out):
            old = json.loads(open(out, encoding="utf-8").read())
    except Exception:
        old = None
    data = fetch_all(sources, max(0.0, args.sleep), max(1, args.per_page), old)
    if not data.get("count") and old:
        print("[skills-ranking] fetched 0 items; keep old file", flush=True)
        return 0
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, out)
    print(f"[skills-ranking] wrote {out}: {data['count']} items, {len(data['categories'])} categories, sources={[(s['id'], s['count']) for s in data['sources']]} @ {data['updated_at']}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
