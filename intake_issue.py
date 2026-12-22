# -*- coding: utf-8 -*-
"""AI 约法 · GitHub Issue 零服务器受理（Issue Forms → 校验 → 打标 + 回复指引）

- 设计：GitHub Actions 在 issues(opened/edited/reopened) 时运行本脚本；
  脚本解析 Issue Form 正文（### 字段 / 值），按标题前缀或 label 识别类型，
  校验必填字段，写入标签（status:triaged / status:needs-info）并发表/更新一条带隐藏标记的评论。
- 不存储任何秘密；不在 Actions 中修改登记处数据库（登记处仍由维护者本地处理）。
- 本地测试：python -X utf8 intake_issue.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

MARKER = "<!-- ai-covenant-intake:v1 -->"
PREFIX_TYPES = [
    ("[举报]", "report"),
    ("[签署]", "sign"),
    ("[提案]", "proposal"),
    ("[申诉]", "appeal"),
]
TYPE_LABEL = {"report": "intake:report", "sign": "intake:sign", "proposal": "intake:proposal", "appeal": "intake:appeal"}
TYPE_CN = {"report": "违规举报", "sign": "签署申请", "proposal": "提案", "appeal": "申诉"}
LABEL_COLORS = {"intake:report": "d93f0b", "intake:sign": "0e8a16", "intake:proposal": "1d76db",
                "intake:appeal": "fbca04", "status:triaged": "0e8a16", "status:needs-info": "d4c5f9"}


def parse_sections(body: str) -> dict:
    """解析 GitHub Issue Form 正文：### 字段名 后跟内容（直到下一个 ###）。"""
    sections, cur, buf = {}, None, []
    for line in (body or "").splitlines():
        m = re.match(r"^\s*###\s+(.+?)\s*$", line)
        if m:
            if cur is not None:
                sections[cur] = "\n".join(buf).strip()
            cur = m.group(1).strip()
            buf = []
        else:
            if cur is not None:
                buf.append(line)
    if cur is not None:
        sections[cur] = "\n".join(buf).strip()
    out = {}
    for k, v in sections.items():
        v = re.sub(r"<!--.*?-->", "", v, flags=re.S).strip()
        if v in ("_No response_", "_No response_ ", "No response"):
            v = ""
        out[k] = v
    return out


def pick(sections: dict, *names: str) -> str:
    for n in names:
        if n in sections:
            return sections[n]
    low = {k.lower(): v for k, v in sections.items()}
    for n in names:
        for k, v in low.items():
            if n.lower() in k:
                return v
    return ""


def detect_type(title: str, labels=None) -> str | None:
    t = (title or "").strip()
    for pre, typ in PREFIX_TYPES:
        if t.startswith(pre):
            return typ
    for lb in (labels or []):
        name = lb.get("name") if isinstance(lb, dict) else str(lb)
        for typ, lab in TYPE_LABEL.items():
            if name == lab:
                return typ
    return None


def validate(typ: str, sections: dict) -> tuple[bool, list[str], dict]:
    errs: list[str] = []
    data: dict = {}
    if typ == "report":
        data = {
            "product": pick(sections, "被举报产品/运营方", "被举报产品", "运营方", "产品"),
            "rule": pick(sections, "涉及规则", "规则"),
            "description": pick(sections, "事实描述", "事实"),
            "evidence": pick(sections, "证据链接/说明", "证据"),
            "reporter": pick(sections, "举报人"),
            "confirm": pick(sections, "声明", "确认"),
        }
        if not data["product"]:
            errs.append("缺少「被举报产品/运营方」")
        if not data["rule"]:
            errs.append("缺少「涉及规则」")
        if len(data["description"]) < 8:
            errs.append("「事实描述」至少 8 个字")
        if "我确认" not in data["confirm"] and "确认" not in data["confirm"]:
            errs.append("未勾选声明（确认内容真实可核验）")
    elif typ == "sign":
        data = {
            "display_name": pick(sections, "显示名", "昵称"),
            "handle": pick(sections, "唯一标识", "标识"),
            "agree": pick(sections, "同意", "承诺", "声明"),
            "note": pick(sections, "备注"),
        }
        if not data["display_name"]:
            errs.append("缺少「显示名」")
        if not data["handle"]:
            errs.append("缺少「唯一标识」")
        if "同意" not in data["agree"] and "同意" not in str(data.get("agree", "")):
            errs.append("未勾选同意《AI 约法》原则")
        if re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", data["handle"] + " " + data["note"]):
            errs.append("请勿在公开 Issue 里填写邮箱/手机号（隐私提醒）")
    elif typ == "proposal":
        data = {
            "title": pick(sections, "提案标题", "标题"),
            "tier": pick(sections, "类型", "层级"),
            "text": pick(sections, "提案正文", "正文"),
            "proposer": pick(sections, "提案人"),
            "reason": pick(sections, "理由/说明", "理由"),
        }
        if not data["title"]:
            errs.append("缺少「提案标题」")
        if not data["tier"]:
            errs.append("缺少「类型」")
        elif not any(k in data["tier"].lower() for k in ("core", "ordinary", "technical", "核心", "普通", "技术")):
            errs.append("类型需为 core / ordinary / technical（核心/普通/技术附录）")
        if len(data["text"]) < 8:
            errs.append("「提案正文」至少 8 个字")
        if not data["proposer"]:
            errs.append("缺少「提案人」")
    elif typ == "appeal":
        data = {
            "case_id": pick(sections, "案件编号", "案件"),
            "appellant": pick(sections, "申诉人"),
            "reason": pick(sections, "申诉理由/新证据", "申诉理由", "理由"),
        }
        if not str(data["case_id"]).strip().isdigit():
            errs.append("「案件编号」需为数字（如 1）")
        if not data["appellant"]:
            errs.append("缺少「申诉人」")
        if len(data["reason"]) < 8:
            errs.append("「申诉理由/新证据」至少 8 个字")
    else:
        errs.append("无法识别 Issue 类型（标题前缀需为 [举报]/[签署]/[提案]/[申诉]）")
    return (len(errs) == 0), errs, data


def suggested_commands(typ: str, data: dict) -> list[str]:
    if typ == "report":
        return [
            f'python -X utf8 ai_law.py report-template --product "{data.get("product","")}" --summary "{work_safe(data.get("description",""))}"',
            f'python -X utf8 ai_law.py case-open --title "<标题>" --respondent "{data.get("product","")}" --rule "{data.get("rule","")}" --description "<事实>" --evidence "{data.get("evidence","")[:60]}" --reporter "{data.get("reporter","") or "issue"}"',
        ]
    if typ == "sign":
        return [f'python -X utf8 ai_law.py signer-add --display-name "{data.get("display_name","")}" --real-id "seed:{data.get("handle","")}"']
    if typ == "proposal":
        return [f'python -X utf8 ai_law.py proposal-create --title "{data.get("title","")}" --tier {lower_tier(data.get("tier",""))} --text "<正文>" --proposer "{data.get("proposer","")}"']
    if typ == "appeal":
        return [f'python -X utf8 ai_law.py case-appeal --case-id {data.get("case_id","1")} --appellant "{data.get("appellant","")}" --reason "<理由>"']
    return []


def work_safe(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()[:80].replace('"', "'")


def lower_tier(s: str) -> str:
    s = (s or "").lower()
    if "core" in s or "核心" in s:
        return "core"
    if "technical" in s or "技术" in s:
        return "technical"
    return "ordinary"


def build_comment(typ: str, ok: bool, errs: list[str], data: dict, issue_number: int | None = None) -> str:
    lines = [MARKER, "## 自动受理结果（AI 约法登记处）", ""]
    if ok:
        lines.append(f"- 类型：**{TYPE_CN[typ]}**")
        lines.append("- 自动校验：**通过**（只表示格式/必填项通过，不代表最终受理）")
        if typ == "report":
            lines.append(f"- 被举报方：{data.get('product','')}")
            lines.append(f"- 涉及规则：{data.get('rule','')}")
            lines.append("- 下一步：维护者会人工复核证据，并在本 Issue 回复是否立案与案件编号；请勿重复提交。")
        elif typ == "sign":
            lines.append(f"- 显示名：{data.get('display_name','')}")
            lines.append("- 下一步：维护者会核对唯一性（一人一号）并登记，随后回复你的 `signer_id`；登记前切勿用他人身份代签。")
        elif typ == "proposal":
            lines.append(f"- 提案标题：{data.get('title','')}（{lower_tier(data.get('tier',''))}）")
            lines.append("- 下一步：维护者在登记处创建提案并回复提案编号；投票需在登记处完成。")
        elif typ == "appeal":
            lines.append(f"- 案件编号：#{data.get('case_id','')}")
            lines.append("- 下一步：维护者会核对申诉资格并记录；复审结果会在本 Issue 与服刑名单页更新。")
        lines.append("")
        lines.append("维护者本地处理参考：")
        for c in suggested_commands(typ, data):
            lines.append(f"```powershell\n{c}\n```")
    else:
        lines.append(f"- 类型：{TYPE_CN.get(typ, typ or '未知')}")
        lines.append("- 自动校验：**需要补充信息**")
        for e in errs:
            lines.append(f"  - {e}")
        lines.append("")
        lines.append("请直接编辑本 Issue 正文补全后保存；保存后会自动重新校验。若 2 个工作日内无人回复，可 @ 维护者。")
    lines.append("")
    lines.append("规则与登记处：https://github.com/skyhorse6688-alt/AI-covenant · https://skyhorse6688-alt.github.io/AI-covenant/")
    lines.append("> 提醒：Issue 是公开的，请勿填写邮箱、手机号、证件号等隐私信息；`real_id` 等由维护者本地加盐处理。")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- GitHub API
def _req(method: str, url: str, token: str, body=None, ctype="application/json"):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    h = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
         "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "ai-covenant-intake"}
    if data is not None:
        h["Content-Type"] = ctype
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            t = resp.read().decode("utf-8", "ignore")
            return resp.status, (json.loads(t) if t else {})
    except urllib.error.HTTPError as e:
        t = e.read().decode("utf-8", "ignore")
        try:
            return e.code, json.loads(t)
        except Exception:
            return e.code, t[:300]


def ensure_labels(api: str, repo: str, token: str, issue_number: int, labels: list[str]) -> None:
    for lb in labels:
        st, _ = _req("POST", f"{api}/repos/{repo}/issues/{issue_number}/labels", token, {"labels": [lb]})
        if st >= 400:
            # 标签不存在则先创建再添加
            _req("POST", f"{api}/repos/{repo}/labels", token, {"name": lb, "color": LABEL_COLORS.get(lb, "ededed")})
            _req("POST", f"{api}/repos/{repo}/issues/{issue_number}/labels", token, {"labels": [lb]})


def upsert_comment(api: str, repo: str, token: str, issue_number: int, body: str) -> None:
    st, comments = _req("GET", f"{api}/repos/{repo}/issues/{issue_number}/comments?per_page=100", token)
    existing = None
    if st == 200 and isinstance(comments, list):
        for c in comments:
            if MARKER in (c.get("body") or ""):
                existing = c
                break
    if existing:
        _req("PATCH", f"{api}/repos/{repo}/issues/comments/{existing['id']}", token, {"body": body})
    else:
        _req("POST", f"{api}/repos/{repo}/issues/{issue_number}/comments", token, {"body": body})


def process_issue(issue: dict, repo: str, token: str, api: str = "https://api.github.com", dry_run: bool = False) -> dict:
    title = issue.get("title") or ""
    labels = issue.get("labels") or []
    typ = detect_type(title, labels)
    if not typ:
        return {"skipped": True, "reason": "no matching title prefix/label"}
    sections = parse_sections(issue.get("body") or "")
    ok, errs, data = validate(typ, sections)
    body = build_comment(typ, ok, errs, data)
    result = {"type": typ, "ok": ok, "errors": errs, "data": data, "labels": [TYPE_LABEL[typ], "status:triaged" if ok else "status:needs-info"]}
    if dry_run:
        result["comment"] = body
        return result
    number = issue.get("number")
    if number is None:
        return {**result, "skipped": True, "reason": "no issue number"}
    ensure_labels(api, repo, token, number, result["labels"])
    upsert_comment(api, repo, token, number, body)
    return result


def self_test() -> None:
    # report valid
    b = "### 被举报产品/运营方\nDemoChat\n### 涉及规则\n§3.7 后台差别降智\n### 事实描述\n同账号对比出现明显差别。\n### 证据链接/说明\nhttps://example.com/e\n### 举报人\n匿名\n### 声明\n- [X] 我确认以上内容为真实可核验事实，愿意配合审查。"
    ok, errs, data = validate("report", parse_sections(b))
    assert ok and data["product"] == "DemoChat", (ok, errs)
    # report missing
    ok, errs, _ = validate("report", parse_sections("### 被举报产品/运营方\nX"))
    assert not ok and len(errs) >= 3, errs
    # sign valid + privacy
    b2 = "### 显示名\nAlice\n### 唯一标识\n@alice\n### 同意\n- [X] 我同意《AI 约法》原则\n### 备注\n"
    ok, errs, _ = validate("sign", parse_sections(b2))
    assert ok, errs
    ok, errs, _ = validate("sign", parse_sections("### 显示名\nA\n### 唯一标识\na@b.com\n### 同意\n- [X] 我同意"))
    assert not ok and any("邮箱" in e for e in errs), errs
    # proposal
    b3 = "### 提案标题\nT\n### 类型\ntechnical\n### 提案正文\n增设技术附录示例内容。\n### 提案人\nAlice"
    ok, errs, _ = validate("proposal", parse_sections(b3))
    assert ok, errs
    # appeal
    b4 = "### 案件编号\n1\n### 申诉人\nDemoAI\n### 申诉理由/新证据\n有新证据表明系误操作导致。"
    ok, errs, _ = validate("appeal", parse_sections(b4))
    assert ok, errs
    ok, errs, _ = validate("appeal", parse_sections("### 案件编号\nabc\n### 申诉人\nx\n### 申诉理由/新证据\n短"))
    assert not ok, errs
    # type detection
    assert detect_type("[举报] Demo") == "report"
    assert detect_type("hi", [{"name": "intake:proposal"}]) == "proposal"
    assert detect_type("hi", []) is None
    # commands contain expected
    cmds = suggested_commands("report", {"product": "X", "description": "y", "rule": "§3.7", "evidence": "", "reporter": ""})
    assert any("case-open" in c for c in cmds)
    print("self-test OK (report/sign/proposal/appeal + privacy + detection)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--title", default="")
    ap.add_argument("--body-file", default="")
    ap.add_argument("--event-file", default="")
    args = ap.parse_args()
    if args.self_test:
        self_test(); return
    if args.body_file:
        body = open(args.body_file, encoding="utf-8").read()
        issue = {"title": args.title, "body": body, "labels": [], "number": None}
        print(json.dumps(process_issue(issue, "", "", dry_run=True), ensure_ascii=False, indent=1))
        return
    event_path = args.event_file or os.environ.get("GITHUB_EVENT_PATH", "")
    token = os.environ.get("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not event_path or not os.path.exists(event_path):
        print("no event file; run with --self-test or --body-file"); return
    ev = json.loads(open(event_path, encoding="utf-8").read())
    issue = ev.get("issue") or {}
    if not issue:
        print("event has no issue; skip"); return
    res = process_issue(issue, repo, token, dry_run=args.dry_run)
    print(json.dumps(res, ensure_ascii=False, indent=1)[:2000])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
