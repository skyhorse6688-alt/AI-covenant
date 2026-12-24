# -*- coding: utf-8 -*-
"""Weekly operations job for AI Covenant:
  1) Poll rotation: close polls older than 14 days; keep >=2 open polls from the built-in bank.
  2) Create a DRAFT of the next "每周 AI 观察" issue (status=draft) with auto-collected hot topics,
     last poll results, open polls, community endorsements, Skills TOP8, signer stats.
     Admin reviews/edits and publishes from admin.html (or POST /api/admin/weekly/publish).
Run: weekly cron Monday 09:45 on server (crontab: ops_weekly.py).
"""
from __future__ import annotations
import json
import os
import sys
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path

BASE = Path(os.environ.get("AI_LAW_BASE") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(BASE))
import ai_law  # noqa: E402

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"

POLL_BANK = [
    ("AI 客服是否必须提供「转人工」入口？",
     "遇到 AI 客服绕圈子时，你觉得平台应该保证用户随时能找到真人吗？",
     ["必须提供明显的转人工入口", "可以隐藏但必须能找到", "不需要，AI 能解决就行"]),
    ("AI 陪聊 / 情感陪伴产品，是否必须标注「AI 不是人」？",
     "当 AI 越来越会聊天，需不需要明确告诉用户对面不是真人？",
     ["必须在显著位置标注", "在用户问起时说明即可", "不需要标注"]),
    ("平台用用户数据训练 AI，是否应默认关闭、必须用户主动同意？",
     "你的聊天记录/文档被拿去训练 AI，你希望是默认开启还是默认关闭？",
     ["默认关闭，必须我主动同意", "默认开启，但给我关闭选项", "无所谓"]),
    ("AI 给出医疗 / 法律 / 金融建议时，是否应强制提示「仅供参考，请咨询专业人士」？",
     "AI 越来越常被问专业问题，风险提示要不要强制？",
     ["必须强制显著提示", "看场景，重要领域提示即可", "不需要"]),
    ("AI 订阅自动续费，是否应在扣费前 48 小时再次提醒？",
     "你有没有被 AI 工具悄悄续费过？",
     ["必须提前 48 小时提醒", "提前提醒一次就行", "不需要，我自己会看"]),
    ("对查实的「暗降智 / 偷换模型」，签署者是否应集体停用直到整改？",
     "如果确认某产品对用户暗降智，你支持签署者一起停用吗？",
     ["支持，整改完再用", "看情况", "不支持，用脚投票就行"]),
    ("AI 生成视频 / 图片，是否必须带不可去除的水印？",
     "深度伪造越来越多，标识应该做到什么程度？",
     ["必须带不可去除的标识", "带可见标识即可", "发布者自己标注就行"]),
    ("AI 助手能否默认读取你的通讯录 / 相册 / 麦克风？",
     "手机 AI 助手要权限时，你更希望哪种方式？",
     ["每次用时都要问我", "一次性授权，但可随时撤销", "可以默认读取"]),
]


def _get(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def collect_hn(limit=5):
    items = []
    try:
        url = "https://hn.algolia.com/api/v1/search_by_date?" + urllib.parse.urlencode({
            "query": "AI", "tags": "story", "hitsPerPage": 30,
            "numericFilters": "points>80,created_at_i>" + str(int((datetime.now() - timedelta(days=7)).timestamp()))})
        data = json.loads(_get(url).decode("utf-8", "ignore"))
        hits = sorted(data.get("hits") or [], key=lambda h: -(h.get("points") or 0))
        for h in hits[:limit]:
            t = (h.get("title") or "").strip()
            u = h.get("url") or ("https://news.ycombinator.com/item?id=" + str(h.get("objectID") or ""))
            pts = h.get("points") or 0
            if t:
                items.append({"title": t, "url": u, "meta": f"HN {pts} 分"})
    except Exception as e:
        print("[ops-weekly] hn failed:", repr(e)[:120])
    return items


def collect_news_rss(limit=5):
    items = []
    try:
        q = urllib.parse.quote("AI OR 人工智能 OR 大模型")
        url = f"https://news.google.com/rss/search?q={q}&hl=zh-CN&gl=CN&ceid=CN:zh-Hans"
        root = ET.fromstring(_get(url, timeout=15))
        for it in root.iter("item"):
            t = (it.findtext("title") or "").strip()
            link = (it.findtext("link") or "").strip()
            pub = (it.findtext("pubDate") or "")[:22]
            if t:
                items.append({"title": t, "url": link, "meta": pub})
            if len(items) >= limit:
                break
    except Exception as e:
        print("[ops-weekly] news rss failed:", repr(e)[:120])
    return items


def rotate_polls(con):
    now = datetime.now()
    closed, opened = [], []
    # close polls older than 14 days
    for p in con.execute("SELECT poll_id, title, created_at, status FROM public_polls WHERE status='open'").fetchall():
        try:
            created = datetime.strptime((p["created_at"] or "")[:19], "%Y-%m-%d %H:%M:%S")
        except Exception:
            created = now
        if (now - created).days >= 14:
            ai_law.poll_set_status(con, p["poll_id"], "closed")
            closed.append(p["title"])
    open_rows = con.execute("SELECT poll_id FROM public_polls WHERE status='open'").fetchall()
    open_count = len(open_rows)
    existing_titles = {r["title"] for r in con.execute("SELECT title FROM public_polls").fetchall()}
    for title, desc, opts in POLL_BANK:
        if open_count >= 2:
            break
        if title in existing_titles:
            continue
        out = ai_law.poll_create(con, title, desc, opts)
        if out.get("ok"):
            existing_titles.add(title)
            open_count += 1
            opened.append(out["poll_id"] + " " + title)
    return {"closed": closed, "opened": opened, "open_count": open_count}


def build_draft(con):
    # skip if an unpublished draft already exists
    drafts = ai_law.weekly_drafts(con)
    if drafts:
        return {"skipped": True, "reason": "draft exists", "draft_id": drafts[0]["id"], "issue_no": drafts[0]["issue_no"]}
    mx = con.execute("SELECT COALESCE(MAX(issue_no),0) m FROM weekly_issues").fetchone()["m"]
    issue_no = int(mx) + 1
    today = datetime.now().strftime("%Y-%m-%d")
    hn = collect_hn(5)
    rss = collect_news_rss(5)
    L = []
    L.append("> 本期为自动生成的草稿：热点由脚本采集，**发布前请人工核对来源、改写标题与「公约视角」**。")
    L.append("")
    L.append("## 本周热点（自动采集，待核对）")
    if rss:
        for it in rss:
            L.append(f"- {it['title']}（{it['meta']}）")
        L.append("")
    if hn:
        L.append("**Hacker News 热议（近 7 天）：**")
        for it in hn:
            L.append(f"- [{it['title']}]({it['url']}) · {it['meta']}")
        L.append("")
    if not rss and not hn:
        L.append("- 本周自动采集失败，请手动补充 2–3 条 AI 热点（附来源链接）。")
        L.append("")
    L.append("## 公约视角（待编辑）")
    L.append("- 这条新闻对应《AI 约法》哪条权利？例如：不暗降智 / AI 生成要标识 / 动我数据前先问 / 花钱删数据要二次确认。")
    L.append("- 提醒：所有判断标注「线索 ≠ 定论」，引用公开报道来源，不点名定性。")
    L.append("- 相关工具：[AI 降智自检](https://aicovenant.top/check.html) · [AI 权利十条](https://aicovenant.top/rights.html) · [判定清单](https://aicovenant.top/degradation-checklist.html)")
    L.append("")
    # polls summary
    polls = ai_law.poll_list(con)
    closed_p = [p for p in polls if p.get("status") == "closed"][:3]
    open_p = [p for p in polls if p.get("status") == "open"]
    if closed_p:
        L.append("## 最近投票结果")
        for p in closed_p:
            top = sorted(p["counts"], key=lambda c: -c["votes"])[:2]
            res = "；".join(f"{c['option']} {c['pct']}%（{c['votes']} 票）" for c in top)
            L.append(f"- **{p['title']}**（共 {p['total_votes']} 票，签署者 {p['signer_votes']} 票）：{res}")
        L.append("")
    if open_p:
        L.append("## 正在进行的公开议题投票（欢迎来投）")
        for p in open_p:
            L.append(f"- {p['title']} —— [去投票](https://aicovenant.top/polls.html)")
        L.append("")
    # endorsements
    en = ai_law.endorsement_list(con)
    L.append("## 社群联署")
    L.append(f"- 目前已有 **{en['count']}** 个社群联署，覆盖约 **{en['total_size']}** 人。")
    for e in en["endorsements"][:3]:
        L.append(f"- {e['community_name']}（{e['community_type'] or '社群'}，约 {e['size_estimate']} 人，群主 {e['owner_name'] or '-'}）")
    L.append("- 如果你是群主/站长（需为 active 签署者），欢迎代表社群联署：https://aicovenant.top/endorse.html")
    L.append("")
    # skills top 8
    try:
        rank = json.loads((ai_law.DATA / "skills_ranking.json").read_text(encoding="utf-8"))
        board = (rank.get("board") or [])[:8]
        L.append(f"## 本周 Skills 精选 TOP 8（{rank.get('updated_at', '')} 更新）")
        for i, it in enumerate(board, 1):
            desc = (it.get("description") or "").replace("\n", " ")[:60]
            L.append(f"{i}. [{it.get('name')}]({it.get('url')}) · {it.get('source_label') or it.get('source')} · {desc}")
        L.append("")
    except Exception as e:
        print("[ops-weekly] ranking read failed:", repr(e)[:100])
    # stats
    try:
        s_total = con.execute("SELECT COUNT(*) c FROM signers").fetchone()["c"]
        s_active = con.execute("SELECT COUNT(*) c FROM signers WHERE status='active'").fetchone()["c"]
        L.append("## 本周数据")
        L.append(f"- 签署者总数 **{s_total}**（active **{s_active}**）；PCP 仅为参与/声誉记录分，不是货币，不可交易。")
        L.append("- 新判例：暂无新裁决（见 https://aicovenant.top/cases.html）")
        L.append("")
    except Exception:
        pass
    L.append("> 声明：本栏只整理公开可查信息与公约视角观点，不构成对任何厂商或模型的鉴定/指控。")
    body = "\n".join(L)
    out = ai_law.weekly_add(con, issue_no, today,
                            f"本周 AI 观察（{today}）：（待编辑标题）",
                            "草稿：热点自动采集 + 投票结果 + 社群联署 + Skills 精选（发布前请审核改写）",
                            body, status="draft")
    return {"skipped": False, "draft": out}


def main():
    ai_law.init_db()
    con = ai_law.connect()
    polls_res = rotate_polls(con)
    draft_res = build_draft(con)
    con.commit()
    con.close()
    print(json.dumps({"ok": True, "when": datetime.now().isoformat(timespec="seconds"),
                      "polls": polls_res, "draft": draft_res}, ensure_ascii=False))


if __name__ == "__main__":
    main()
