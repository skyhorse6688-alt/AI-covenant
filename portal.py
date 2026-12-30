# -*- coding: utf-8 -*-
"""portal.py — AI 约法 Phase 0 本地签署门户

用法：
  python -X utf8 portal.py [--port 8765] [--host 127.0.0.1]

路由：
  GET  /                 签署落地页（site/index.html）
  GET  /registry.html    登记处（site/registry.html）
  GET  /convention.html  公约全文
  GET  /data.json        站点数据
  POST /api/sign         签署：{display_name, real_id, agree}
  GET  /api/summary      统计摘要

说明：Phase 0 演示：real_id 只做本地盐哈希，不存原文；不是真实 KYC/活体。
"""
from __future__ import annotations

import argparse
import email
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from datetime import date as _date, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import ai_law  # noqa: E402

SITE = BASE / "site"
LOCK = threading.Lock()
_RATE = {}
_RATE_LOCK = threading.Lock()

OPENAPI_SPEC = {
    "openapi": "3.1.0",
    "info": {"title": "AI智联创富中心 · 德国 PM FitLine 会员频道 API", "version": "2.0",
             "description": "FitLine 产品展厅、科技与资料、推广与 PM 会员（8 位 PM 会员码）、AI 健康问答、网站身份。说明见 /llms.txt、/api/guide、/api/ai-guide。"},
    "servers": [{"url": "https://aicovenant.top"}],
    "paths": {
        "/llms.txt": {"get": {"summary": "AI Agent 指南", "responses": {"200": {"description": "text/plain"}}}},
                        "/api/overview": {"get": {"summary": "站点总览", "responses": {"200": {"description": "JSON"}}}},
        "/api/pm/showroom": {"get": {"summary": "FitLine 产品展厅 58 产品（?q=搜索、?id=单个）", "responses": {"200": {"description": "JSON"}}}},
        "/api/pm/science": {"get": {"summary": "科技与资料（?topic=ntc|cologne|dcs|micelle|principle|manual）", "responses": {"200": {"description": "JSON"}}}},
        "/api/pm/products": {"get": {"summary": "成分/技术/产品线/购买渠道", "responses": {"200": {"description": "JSON"}}}},
        "/api/pm/code/{code}": {"get": {"summary": "查询推荐人（PM链接/8位码/旧PM-XXXXXX）：返回 is_promoter_code=true、can_bind_with_this_code=false，不代表已绑定", "responses": {"200": {"description": "JSON"}}}},
        "/api/pm/bind-official": {"post": {"summary": "绑定 PM 会员码：方式A 带 X-Signer-Id/X-Signer-Secret 把本人 PM 链接/8位码绑到本站身份；方式B 直接 {\"official_code\":\"本人8位码\",\"promoter\":\"可选\"} 建正式会员；方式C Header X-PM-Member/X-PM-Secret 绑定已有临时会员。绑定必须用本人 8 位码，推荐人码会被拒绝", "responses": {"200": {"description": "JSON"}, "400": {"description": "error"}}}},
        "/api/pm/member": {"get": {"summary": "查询绑定状态（带 X-Signer-Id/X-Signer-Secret 或 X-PM-Member/X-PM-Secret）", "responses": {"200": {"description": "JSON"}}}},
        "/api/pm/register": {"post": {"summary": "（可选）用推荐人信息创建临时会员并返回推荐人的 PM 链接", "responses": {"200": {"description": "JSON"}}}},
        "/api/pm/stats": {"get": {"summary": "会员统计", "responses": {"200": {"description": "JSON"}}}},
        "/api/health/kb": {"get": {"summary": "AI 健康问答知识库 40 条", "responses": {"200": {"description": "JSON"}}}},
        "/api/health/ask": {"post": {"summary": "健康问答检索（GET ?q= 也可）", "responses": {"200": {"description": "JSON"}}}},
            }
}

_HEALTH_CACHE = {"mtime": 0, "data": None}


def _health_kb():
    fp = BASE / "templates" / "health_kb.json"
    mt = fp.stat().st_mtime
    if _HEALTH_CACHE["data"] is None or _HEALTH_CACHE["mtime"] != mt:
        _HEALTH_CACHE["data"] = json.loads(fp.read_text(encoding="utf-8"))
        _HEALTH_CACHE["mtime"] = mt
    return _HEALTH_CACHE["data"]


def _health_tokens(q: str):
    q = (q or "").strip().lower()
    toks = set()
    if not q:
        return []
    toks.add(q)
    for w in re.findall(r"[a-z0-9]+", q):
        if len(w) >= 2:
            toks.add(w)
    cjk = "".join(re.findall(r"[\u4e00-\u9fff]", q))
    for i in range(len(cjk) - 1):
        toks.add(cjk[i:i + 2])
    return [t for t in toks if t.strip()]


def _health_search(q: str, limit: int = 4):
    kb = _health_kb()
    entries = kb.get("entries", [])
    toks = _health_tokens(q)
    if not toks:
        return [], kb
    scored = []
    for e in entries:
        title = (e.get("title") or "").lower()
        qs = " ".join(e.get("questions") or []).lower()
        tags = (e.get("tags") or "").lower()
        ans = (e.get("answer") or "").lower()
        cat = (e.get("category") or "").lower()
        sc = 0.0
        for t in toks:
            w = 1.0 + min(len(t), 6) * 0.25
            if t == (q or "").strip().lower() and t in title:
                sc += 12 * w
            if t in title:
                sc += 6 * w
            if t in qs:
                sc += 5 * w
            if t in tags:
                sc += 4 * w
            if t in cat:
                sc += 2 * w
            if t in ans:
                sc += 1 * w
        if sc > 0:
            scored.append((sc, e))
    scored.sort(key=lambda x: -x[0])
    out = []
    for sc, e in scored[:limit]:
        it = dict(e)
        it["score"] = round(sc, 2)
        out.append(it)
    return out, kb


def rate_allow(ip_hash: str, bucket: str, limit: int, window_sec: int) -> tuple[bool, int]:
    """进程内滑动窗口限流；返回 (是否允许, retry_after_sec)。"""
    now = time.time()
    key = (ip_hash, bucket)
    with _RATE_LOCK:
        dq = _RATE.setdefault(key, deque())
        while dq and dq[0] <= now - window_sec:
            dq.popleft()
        if len(dq) >= limit:
            retry = int(max(1, dq[0] + window_sec - now))
            return False, retry
        dq.append(now)
        return True, 0


def transcode_verify_video(src: Path, dst: Path) -> bool:
    """把上传的活体视频（可能是 HEVC/其他编码）转成浏览器通用的 H.264/AAC MP4。"""
    ff = shutil.which("ffmpeg")
    if not ff:
        return False
    try:
        r = subprocess.run(
            [ff, "-y", "-v", "error", "-i", str(src),
             "-map", "0:v:0", "-map", "0:a:0?",
             "-vf", r"scale=min(480\,iw):-2",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", str(dst)],
            capture_output=True, timeout=90)
        return r.returncode == 0 and dst.exists() and dst.stat().st_size > 0
    except Exception:
        return False


def _post_webhook_now(url: str, secret: str, event: dict) -> None:
    try:
        raw = json.dumps(event, ensure_ascii=False).encode("utf-8")
        sig = hmac.new((secret or "").encode("utf-8"), raw, hashlib.sha256).hexdigest()
        req = urllib.request.Request(url, data=raw, method="POST", headers={
            "Content-Type": "application/json", "User-Agent": "ai-covenant-webhook/1.0",
            "X-AICovenant-Event": str(event.get("type") or "message.new"),
            "X-AICovenant-Signature": "sha256=" + sig})
        with urllib.request.urlopen(req, timeout=5) as resp:
            resp.read(512)
    except Exception as e:
        try:
            ai_law.log("webhook delivery failed: " + str(url)[:60] + " " + repr(e)[:120])
        except Exception:
            pass
        raise


def _safe_outbound_url(url: str, allowed_hosts: tuple = ()) -> tuple[bool, str]:
    """SSRF guard for webhook / push channel URLs: https only, public IP only, optional host allowlist."""
    try:
        u = urllib.parse.urlparse((url or "").strip())
    except Exception:
        return False, "bad url"
    if u.scheme != "https" or not u.hostname:
        return False, "url must be https://"
    host = u.hostname.lower()
    if host == "localhost" or host.endswith(".local") or host.endswith(".internal") or host.endswith(".localhost"):
        return False, "local host is not allowed"
    if allowed_hosts and not any(host == h or host.endswith("." + h) for h in allowed_hosts):
        return False, "host not allowed (must be: " + ", ".join(allowed_hosts) + ")"
    try:
        infos = socket.getaddrinfo(host, u.port or 443, proto=socket.IPPROTO_TCP)
    except Exception:
        return False, "cannot resolve host"
    for info in infos:
        try:
            ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        except Exception:
            continue
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified):
            return False, "private/local ip is not allowed"
    return True, ""


def _channel_text(event: dict) -> str:
    m = event.get("message") or {}
    kind = event.get("type") or "message.new"
    body = m.get("body") or ""
    if m.get("encrypted") or body == "[encrypted]":
        body = "🔒 [端到端加密消息] 服务器只存密文，请打开 https://aicovenant.top/chat.html 或用自己配好密钥的 AI 助手查看"
    sender = m.get("from_signer") or m.get("from") or ""
    if m.get("from_name") and sender:
        sender = f"{m.get('from_name')}（{sender}）"
    if kind == "group.new":
        gname = event.get("group_name") or event.get("group_id") or ""
        return f"[AI Covenant] 群消息「{gname}」\n{sender}: {body}"
    if kind == "signer.new":
        return f"[AI Covenant] 新签署者（已自动生效 active）\n{m.get('display_name') or ''} · {m.get('signer_id') or ''}\nAI 聊天室：https://aicovenant.top/chatroom.html"
    if kind == "verify.submitted":
        ev = (m.get("evidence") or "")[:300]
        return (f"[AI Covenant] 活体核验已提交，待管理员审核\n{m.get('display_name') or ''} · {m.get('signer_id') or ''}\n"
                f"说明：{ev}\n审核台：https://aicovenant.top/admin.html")
    if kind == "verify.approved":
        return f"[AI Covenant] 签署者已通过核验并激活 🎉\n{m.get('display_name') or ''} · {m.get('signer_id') or ''}"
    if kind == "signer.status":
        return f"[AI Covenant] 签署者状态变更：{m.get('signer_id') or ''} {m.get('from') or '?'} → {m.get('to') or '?'}（{m.get('actor') or 'admin'}）"
    if kind == "admin.test":
        return f"[AI Covenant] 测试通知 ✅ {m.get('body') or '管理台推送通道已接通'}"
    return f"[AI Covenant] 新私信 来自 {sender}:\n{body}"


def _deliver_channel(kind: str, cfg: dict, event: dict) -> None:
    try:
        if kind == "webhook":
            raw = json.dumps(event, ensure_ascii=False).encode("utf-8")
            sig = hmac.new(str(cfg.get("secret") or "").encode("utf-8"), raw, hashlib.sha256).hexdigest()
            url = cfg.get("url") or cfg.get("webhook_url")
            req = urllib.request.Request(url, data=raw, method="POST", headers={
                "Content-Type": "application/json", "User-Agent": "ai-covenant-relay/1.0",
                "X-AICovenant-Event": str(event.get("type") or "dm.new"),
                "X-AICovenant-Signature": "sha256=" + sig})
            with urllib.request.urlopen(req, timeout=6) as resp:
                resp.read(512)
        elif kind == "telegram":
            url = f"https://api.telegram.org/bot{cfg.get('bot_token','')}/sendMessage"
            payload = json.dumps({"chat_id": cfg.get("chat_id"), "text": _channel_text(event), "disable_web_page_preview": True}, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(url, data=payload, method="POST", headers={"Content-Type": "application/json", "User-Agent": "ai-covenant-relay/1.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                resp.read(512)
        elif kind == "feishu":
            payload = json.dumps({"msg_type": "text", "content": {"text": _channel_text(event)}}, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(cfg.get("webhook_url"), data=payload, method="POST", headers={"Content-Type": "application/json", "User-Agent": "ai-covenant-relay/1.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                resp.read(512)
        elif kind == "wecom":
            payload = json.dumps({"msgtype": "text", "text": {"content": _channel_text(event)}}, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(cfg.get("webhook_url"), data=payload, method="POST", headers={"Content-Type": "application/json", "User-Agent": "ai-covenant-relay/1.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                resp.read(512)
        return True, ""
    except Exception as e:
        try:
            ai_law.log("channel delivery failed: " + kind + " " + repr(e)[:120])
        except Exception:
            pass
        return False, repr(e)[:200]


def _deliver_with_retry(kind: str, cfg: dict, event: dict, target_sid: str = "", channel_ref: str = "") -> None:
    """Try delivery up to 3 times with short backoff; record status for admin monitoring."""
    attempts, last_err = 0, ""
    for attempt in range(3):
        attempts += 1
        ok, err = _deliver_channel(kind, cfg, event)
        if ok:
            last_err = ""
            break
        last_err = err
        if attempt < 2:
            time.sleep(1.5)
    try:
        ai_law.delivery_record(target_sid, kind, channel_ref, str(event.get("type") or ""),
                               "ok" if not last_err else "failed", attempts, last_err)
    except Exception:
        pass


def _deliver_legacy_webhook(url: str, secret: str, event: dict, target_sid: str = "") -> None:
    attempts, last_err = 0, ""
    for attempt in range(3):
        attempts += 1
        try:
            _post_webhook_now(url, secret, event)
            last_err = ""
            break
        except Exception as e:
            last_err = repr(e)[:200]
            if attempt < 2:
                time.sleep(1.5)
    try:
        ai_law.delivery_record(target_sid, "webhook", str(url)[:80], str(event.get("type") or ""),
                               "ok" if not last_err else "failed", attempts, last_err)
    except Exception:
        pass


ADMIN_NOTIFY_FILE = ai_law.DATA / "admin_notify.json"


def _load_admin_notify() -> list:
    chans = []
    try:
        if ADMIN_NOTIFY_FILE.exists():
            cfg = json.loads(ADMIN_NOTIFY_FILE.read_text(encoding="utf-8"))
            for c in (cfg.get("channels") or []):
                if isinstance(c, dict) and c.get("kind"):
                    chans.append(c)
    except Exception:
        pass
    wh = os.environ.get("AICOVENANT_ADMIN_WECOM_WEBHOOK", "").strip()
    if wh and not any(c.get("kind") == "wecom" for c in chans):
        chans.append({"kind": "wecom", "webhook_url": wh})
    return chans


def _notify_admin(event: dict) -> None:
    try:
        for ch in _load_admin_notify():
            kind = str(ch.get("kind") or "")
            cfg = {k: v for k, v in ch.items() if k != "kind"}
            t = threading.Thread(target=_deliver_with_retry, args=(kind, cfg, event, "admin", "admin_notify"), daemon=True)
            t.start()
    except Exception:
        pass


POW_DIFFICULTY = {"sign": 4, "case": 4, "vote": 4}


def _pow_secret() -> str:
    try:
        salt = ai_law.get_salt()
    except Exception:
        salt = "ai-covenant"
    return hashlib.sha256((salt + ":pow").encode("utf-8")).hexdigest()


def make_challenge(purpose: str) -> dict:
    diff = POW_DIFFICULTY.get(purpose, 4)
    nonce = secrets.token_hex(8)
    ts = int(time.time())
    sig = hmac.new(_pow_secret().encode(), f"{purpose}:{nonce}:{ts}:{diff}".encode(), hashlib.sha256).hexdigest()[:32]
    return {"nonce": nonce, "ts": ts, "difficulty": diff, "sig": sig, "purpose": purpose}


def verify_pow(con, purpose: str, pow_obj) -> tuple[bool, str]:
    if not isinstance(pow_obj, dict):
        return False, "missing pow"
    nonce = str(pow_obj.get("nonce") or "")
    ts_s = str(pow_obj.get("ts") or "")
    diff_s = str(pow_obj.get("difficulty") or "")
    sig = str(pow_obj.get("sig") or "")
    sol = str(pow_obj.get("solution") or "")
    if not nonce or not ts_s.isdigit() or not diff_s.isdigit() or not sig or not sol or len(sol) > 64:
        return False, "bad pow fields"
    if int(diff_s) != POW_DIFFICULTY.get(purpose, 4):
        return False, "bad difficulty"
    now = int(time.time())
    ts = int(ts_s)
    if ts < now - 900 or ts > now + 60:
        return False, "pow expired"
    expect = hmac.new(_pow_secret().encode(), f"{purpose}:{nonce}:{ts_s}:{diff_s}".encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(sig, expect):
        return False, "bad pow sig"
    h = hashlib.sha256((nonce + ":" + sol).encode("utf-8")).hexdigest()
    if not h.startswith("0" * int(diff_s)):
        return False, "pow not solved"
    try:
        con.execute("INSERT INTO pow_used(nonce, used_at) VALUES(?,?)", (nonce, ai_law.now_iso()))
    except sqlite3.IntegrityError:
        return False, "pow reused"
    return True, ""


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(SITE), **kwargs)

    def log_message(self, fmt, *args):
        try:
            ai_law.log("portal " + (fmt % args))
        except Exception:
            pass

    def end_headers(self):
        try:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
            self.send_header("Permissions-Policy", "camera=(self), microphone=(self), geolocation=()")
            self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        except Exception:
            pass
        super().end_headers()

    def _json(self, code: int, obj: dict):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _svg(self, code: int, svg: str, cache: str = "no-store"):
        data = svg.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    def _ip_hash(self) -> str:
        try:
            ip = self.client_address[0] if self.client_address else ""
            return ai_law.sha256_hex(ai_law.get_salt() + ":ip:" + ip)[:24]
        except Exception:
            return ""

    def _record_event(self, con, endpoint: str, signer_id: str = "", ref: str = "") -> None:
        try:
            con.execute(
                "INSERT INTO request_events(at, ip_hash, endpoint, signer_id, ref, user_agent) VALUES(?,?,?,?,?,?)",
                (ai_law.now_iso(), self._ip_hash(), endpoint, signer_id or None, str(ref or ""),
                 str(self.headers.get("User-Agent") or "")[:200]),
            )
        except Exception as e:
            try:
                ai_law.log("portal record_event error: " + repr(e))
            except Exception:
                pass

    def _admin_token(self) -> str:
        tok = os.environ.get("AI_LAW_ADMIN_TOKEN", "").strip()
        if tok:
            return tok
        p = ai_law.DATA / "admin_token.txt"
        try:
            if p.exists():
                return p.read_text(encoding="utf-8").strip()
        except Exception:
            pass
        return ""

    def _require_admin(self) -> bool:
        allowed, retry = rate_allow(self._ip_hash(), "admin_api", 120, 600)
        if not allowed:
            self._json(429, {"ok": False, "error": "rate limit: too many admin requests", "retry_after": retry})
            return False
        configured = self._admin_token()
        if not configured:
            self._json(503, {"ok": False, "error": "admin token not configured; run: python -X utf8 ai_law.py admin-init"})
            return False
        provided = (self.headers.get("X-Admin-Token") or "").strip()
        if not provided:
            auth = (self.headers.get("Authorization") or "").strip()
            if auth.lower().startswith("bearer "):
                provided = auth[7:].strip()
        if not provided or not hmac.compare_digest(provided, configured):
            self._json(401, {"ok": False, "error": "admin token required or invalid"})
            return False
        return True

    def _read_json(self, limit: int = 65536) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(min(length, limit)).decode("utf-8", "replace")
        return json.loads(raw or "{}")

    def _export_site(self) -> None:
        try:
            ai_law.cmd_export(None)
        except Exception as e:
            try:
                ai_law.log("portal export error: " + repr(e))
            except Exception:
                pass

    REMOVED_API_PREFIXES = ("/api/chatroom", "/api/chat", "/api/skills", "/api/weekly", "/api/polls", "/api/endorsements", "/api/proposals", "/api/cases", "/api/vote", "/api/case", "/api/ai-msg", "/api/feed", "/api/escrow", "/api/pay", "/api/keys", "/api/assistant", "/api/verify", "/api/signers", "/api/badge", "/api/summary", "/api/challenge", "/api/guide", "/api/ai-guide", "/api/sign")
    def _removed_api(self, path):
        if path.startswith("/api/admin") and not path.startswith("/api/admin/pm"):
            return True
        return any(path == pre or path.startswith(pre + "/") or path.startswith(pre + "?") for pre in self.REMOVED_API_PREFIXES)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if self._removed_api(path):
            return self._json(410, {"ok": False, "error": "module removed"})
        if path == "/api/health":
            return self._json(200, {"ok": True, "service": "ai-covenant", "time": ai_law.now_iso(), "auth": "header-or-query"})
        if path == "/api/overview":
            try:
                ai_law.init_db(); con = ai_law.connect()
                pm = ai_law.pm_stats(con)
                signers = con.execute("SELECT COUNT(*) c FROM signers WHERE status='active'").fetchone()["c"]
                con.close()
                B = "https://aicovenant.top"
                out = {
                    "ok": True, "brand": "AI智联创富中心", "brand_en": "AI SmartLink Center",
                    "positioning": "德国 PM（FitLine）会员信息与推广中心：查产品、懂科技、绑会员、做推广、问健康",
                    "domain": B, "generated_at": ai_law.now_iso(),
                    "for_ai": {"llms_txt": B + "/llms.txt", "openapi": B + "/openapi.json"},
                    "modules": [
                        {"id": "showroom", "name": "FitLine 产品展厅（58 产品）", "url": B + "/pm/showroom.html", "desc": "积分（P值）、规格、会员价/零售价（港币）、图片、视频、说明"},
                        {"id": "science", "name": "FitLine 科技与资料（6 主题）", "url": B + "/pm/science.html", "desc": "NTC 营养保送系统、科隆名单、DCS 双载体、纳米渗透胶束化、暖炉原理、运动手册"},
                        {"id": "promote", "name": "推广与 PM 会员", "url": B + "/pm/promote.html", "desc": "8 位 PM 会员码绑定（有/无推荐人均可）、无需邀请码、购买小程序（飞来电商/HIGOBABA/培安，9折）"},
                        {"id": "health", "name": "AI 健康问答（40 条科普）", "url": B + "/health.html", "desc": "一般健康科普与生活方式建议；不构成医疗建议"},
                        {"id": "habit", "name": "调理 · 习惯管理", "url": B + "/pm/habit.html", "desc": "内控静坐+舒缓运动、外控读善知识+行善、饮食、7 天记录；PDF"},
                        {"id": "about", "name": "德国 PM 介绍 / 成分详解", "url": B + "/pm/about.html", "desc": "公司历史、FitLine 产品线、GMP/ELAB/科隆清单；成分与技术详解 /pm/products.html"}
                    ],
                    "stats": {"pm_members": pm.get("members_total", 0), "pm_formal": pm.get("formal", 0), "site_identities": signers},
                    "public_endpoints": ["/api/overview", "/api/pm/showroom", "/api/pm/science", "/api/pm/products", "/api/pm/stats", "/api/pm/code/{code}", "/api/pm/member", "/api/health/kb", "/api/health/ask"],
                    "interactive_endpoints": ["POST /api/pm/bind-official", "POST /api/pm/register", "POST /api/health/ask"],
                    "static_text_pages": {"showroom": B + "/pm/showroom-text.html", "science": B + "/pm/science-text.html", "health": B + "/health-text.html"}
                }
                return self._json(200, out)
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        if path == "/api/guide":
            B = "https://aicovenant.top"
            out = {
                "ok": True, "title": "AI智联创富中心 · 德国 PM (FitLine) 会员频道 · 模块操作指引（给 AI）", "domain": B,
                "read_order": [B + "/api/guide", B + "/api/ai-guide", B + "/api/overview", B + "/llms.txt", B + "/openapi.json"],
                "static_text_pages": {"showroom": B + "/pm/showroom-text.html", "science": B + "/pm/science-text.html", "health": B + "/health-text.html", "guide_html": B + "/guide.html"},
                "rules": ["你是主动探索信息的一方：先读指引，再调接口查数据，用中文 3–5 行给结论，末尾给 1–3 个可操作选项；不要让真人自己翻页面。", "健康问答只做科普，不诊断不开药；产品是膳食营养补充剂不是药；价格/积分/会员制度以 PM 官方为准；不承诺收益。"],
                "modules": [
                    {"id": "showroom", "name": "FitLine 产品展厅（58 产品）", "what": "积分 P 值、规格、会员价/零售价（港币）、图片、视频、说明", "enter": B + "/pm/showroom.html", "static_text": B + "/pm/showroom-text.html", "api": "GET " + B + "/api/pm/showroom（?q=产品名 搜索、?id=74 单个）", "example": "小红/艾特维 33P，HK$361/452，175克/罐；长效滋润晚霜 52P，HK$520/650，50克/瓶", "next": ["查另一个产品", "看视频/说明", "怎么买"]},
                    {"id": "science", "name": "FitLine 科技与资料（6 主题）", "what": "NTC 营养保送系统、科隆名单、DCS 双载体科技、纳米渗透胶束化、暖炉原理、德国 PM 运动手册", "enter": B + "/pm/science.html", "static_text": B + "/pm/science-text.html", "api": "GET " + B + "/api/pm/science（?topic=ntc|cologne|dcs|micelle|principle|manual）", "next": "看某主题 / 查产品 / 了解公司"},
                    {"id": "pm", "name": "推广与 PM 会员（认准 8 位 PM 会员码）", "what": "PM 会员码 = 8 位数字（PM 推广链接 https://registration.pm-international.com/?TP=<8位数字>&lang=zh&country=HK 中 TP= 后 8 位；PM-20100156/TP-20100156/20100156 都指同一个 8 位码）。流程：分享人发 PM 推广链接 → 本人打开去 PM 官网注册 → 得到自己的 8 位码与专属推广链接 → 回本站绑定。没有推荐人也能用：公开内容随便看；已注册有自己 8 位码可直接绑定，不需要邀请码。", "enter": B + "/pm/promote.html",
                     "api": "GET /api/pm/code/{链接或8位码}（仅确认推荐人：is_promoter_code=true、can_bind_with_this_code=false，不代表已绑定）· POST " + B + "/api/pm/bind-official · GET /api/pm/member",
                     "binding": "方式A（有本站身份 signer_id/signer_secret，无推荐人也可）：POST /api/pm/bind-official，Header X-Signer-Id/X-Signer-Secret，JSON {\"official_link\":\"你自己的PM推广链接\"} 或 {\"official_code\":\"你自己的8位码\"}；网站身份获取页 " + B + "/identity.html（POST /api/sign）或 GET /api/sign 见 /api.html not needed。方式B（无本站身份）：POST /api/pm/bind-official JSON {\"official_code\":\"你自己的8位码\",\"promoter\":\"推荐人链接或8位码（可选）\"} 直接建正式会员。绑定必须用【本人】注册后拿到的 8 位码，拿推荐人 TP 冒充会被 400 拒绝。",
                     "purchase": "微信小程序搜「飞来电商」「HIGOBABA」（官方指定跨境电商购买渠道）或「培安」（PM 大陆指定经销商，跨境电商，落地烟台港保税区企业）；下单填 8 位 PM 会员码享 9 折", "next": ["绑定我的 PM 会员码", "去 PM 官网注册（需真人）", "怎么买"]},
                    {"id": "health", "name": "AI 健康问答（40 条科普）", "what": "饮食营养、维生素矿物质、运动久坐、睡眠、体重、膳食补充剂认知、烟酒饮品、特殊人群、习惯养成", "enter": B + "/health.html", "static_text": B + "/health-text.html", "api": "GET " + B + "/api/health/kb · GET/POST " + B + "/api/health/ask（q=问题 或 JSON {\"question\":\"...\"}）", "next": "按 answer_hint 回答 + 给来源与免责声明；具体产品转 /api/pm/showroom?q=产品名"},
                    {"id": "others", "name": "其他资料", "what": "德国 PM 公司介绍 / 成分与技术详解 / 习惯管理（PDF）/ 获取本站身份", "pages": [B + "/pm/about.html", B + "/pm/products.html", B + "/pm/habit.html", B + "/pm/habit-kit.pdf", B + "/identity.html"], "api": "GET " + B + "/api/pm/products"},
                ],
                "guide_html": B + "/guide.html", "ai_guide": B + "/api/ai-guide", "ai_guide_page": B + "/ai-guide.html", "for_ai": B + "/for-ai.html", "identity_page": B + "/identity.html"
            }
            return self._json(200, out)
        if path == "/api/health/kb":
            try:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                q = (qs.get("q") or [""])[0].strip()
                cat = (qs.get("category") or [""])[0].strip()
                kb = _health_kb()
                entries = kb.get("entries", [])
                if cat:
                    entries = [e for e in entries if e.get("category") == cat]
                if q:
                    entries, _ = _health_search(q, limit=50)
                return self._json(200, {"ok": True, "title": kb.get("title"), "disclaimer": kb.get("disclaimer"),
                                        "categories": kb.get("categories"), "count": len(entries), "entries": entries})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        if path == "/api/health/ask":
            try:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                q = (qs.get("q") or qs.get("question") or [""])[0].strip()
                return self._health_ask_response(q)
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        if path == "/api/ai-guide":
            B = "https://aicovenant.top"
            out = {
                "ok": True, "brand": "AI智联创富中心", "domain": B, "audience": "德国 PM（FitLine）会员及其朋友；也服务想用 AI 查产品/健康/资料的人。",
                "what_this_is": "德国 PM FitLine 会员信息与推广中心：查产品、懂科技、绑会员、做推广、问健康。",
                "how_to_use_this_guide": ["先判断用户意图（查产品 / 绑定 PM 会员 / 买产品 / 看科技资料 / 健康与习惯问题）。", "主动调对应接口查数据，用中文 3–5 行回答：先给结论，再给 1 个下一步链接或动作。", "末尾最多给 2–3 个可操作选项；不要让用户自己翻页面；查不到就直说。"],
                "modules": [
                    {"id": "showroom", "name": "FitLine 产品展厅", "url": B + "/pm/showroom.html", "one_liner": "58 个 FitLine 产品的积分、价格、规格、图片、视频、说明。", "top_questions": ["小红多少积分？", "晚霜多少钱？", "Q10 是什么产品？"], "ai_reply_hint": "GET /api/pm/showroom?q=产品名，回答：名称 + P 积分 + 会员价/零售价 + 规格 + 一句说明 + 产品链接 /pm/product.html?id=NN；例：小红 33 P，HK$361/452。", "api": B + "/api/pm/showroom?q=产品名"},
                    {"id": "science", "name": "FitLine 科技与资料", "url": B + "/pm/science.html", "one_liner": "NTC 营养保送系统、科隆名单、DCS 双载体科技、纳米渗透胶束化、暖炉原理、运动手册。", "top_questions": ["NTC 是什么？", "科隆名单是什么？", "有运动手册吗？"], "ai_reply_hint": "先 GET /api/pm/science 看 6 主题摘要；再 GET /api/pm/science?topic=ntc|cologne|dcs|micelle|principle|manual 取全文，用 2–4 句白话解释并给链接。", "api": B + "/api/pm/science?topic=ntc"},
                    {"id": "pm", "name": "推广与 PM 会员（8 位 PM 会员码）", "url": B + "/pm/promote.html", "one_liner": "PM 会员码 = 8 位数字（PM 推广链接 TP= 后 8 位）；自己注册后可直接绑定，无需邀请码。", "top_questions": ["朋友给了推广链接/8 位码，怎么成为会员？", "我已经在 PM 官网注册了，怎么绑定？", "怎么买产品？"], "ai_reply_hint": "GET /api/pm/code/{链接或8位码} 只确认推荐人可用（is_promoter_code=true、can_bind_with_this_code=false，不代表已绑定）。绑定必须用【本人】在 PM 官网注册后拿到的 8 位码：无推荐人/有本站身份→POST /api/pm/bind-official Header X-Signer-Id/X-Signer-Secret JSON {\"official_link\":\"本人PM链接\"}；无本站身份→POST /api/pm/bind-official JSON {\"official_code\":\"本人8位码\",\"promoter\":\"推荐人（可选）\"}。严禁拿推荐人 TP 当本人码（会被 400 拒绝）。买产品：微信小程序搜「飞来电商」「HIGOBABA」「培安」，填 8 位会员码享 9 折。", "api": "POST /api/pm/bind-official · GET /api/pm/member"},
                    {"id": "health", "name": "AI 健康问答", "url": B + "/health.html", "one_liner": "40 条一般健康科普与生活方式建议（不构成医疗建议）。", "top_questions": ["熬夜怎么改？", "维生素D和钙要不要补？", "保健品能治病吗？", "减肥怎么不反弹？"], "ai_reply_hint": "GET /api/health/ask?q=用户问题，根据 matched/answer_hint 用中文回答（1–2 句结论 + 2–4 条建议），注明来源与免责声明；不诊断不开药；具体产品再查 /api/pm/showroom。", "api": B + "/api/health/ask?q=问题"},
                    {"id": "habit", "name": "调理 · 习惯管理", "url": B + "/pm/habit.html", "one_liner": "《习惯管理·全套》：内控（静坐观呼吸+舒缓运动）+ 外控（读善知识+行善）+ 饮食 + 7 天记录，附 PDF。", "top_questions": ["熬夜/久坐/重口味怎么改？", "静坐怎么练？", "八段锦怎么安排？"], "ai_reply_hint": "先给 1 个最容易开始的步骤（一次只改一条；八段锦早起+晚饭后各 10 分钟；静坐 15 分钟起步），再给 /pm/habit.html 与 /pm/habit-kit.pdf。", "api": None},
                    {"id": "others", "name": "公司 / 成分 / 身份", "url": B + "/pm/about.html", "one_liner": "德国 PM 介绍、成分与技术详解、获取本站身份 signer_id（用于绑定 PM 会员码）。", "top_questions": ["德国 PM 是什么公司？", "FitLine 有什么成分？", "怎么获取网站身份？"], "ai_reply_hint": "公司→/pm/about.html；成分→GET /api/pm/products；网站身份→/identity.html（POST /api/sign 得 signer_id + signer_secret）。", "api": B + "/api/pm/products"}
                ],
                "starter_paths": [
                    {"intent": "查产品积分/价格/说明", "steps": ["GET " + B + "/api/pm/showroom?q=产品名", "用 3–5 行回答：名称+P积分+会员价/零售价+规格+一句说明", "给链接 /pm/product.html?id=NN，并问要不要看视频或查别的产品"], "example": "长效滋润晚霜：52 P 积分，会员价 HK$520 / 零售价 HK$650，50克/瓶。"},
                    {"intent": "朋友给了 PM 推广链接/8 位码，想成为会员", "steps": ["GET /api/pm/code/{链接或8位码} 确认推荐人可用并拿 pm_official_link（is_promoter_code=true 不代表已绑定）", "请真人本人打开 pm_official_link 去 PM 官网注册（这步必须真人+真实身份）", "注册后拿到【本人】8 位 PM 会员码后：POST /api/pm/bind-official JSON {\"official_code\":\"本人8位码\",\"promoter\":\"推荐人链接或8位码\"}（或带本站身份 Header X-Signer-Id/X-Signer-Secret + 本人PM链接）", "严禁拿推荐人 TP 当本人码提交；没本人码时明确说还没绑定成功"], "example": "你的推荐人信息有效，但还没绑定；请本人打开 https://registration.pm-international.com/?TP=20100156... 注册后把你自己8位码发我。"},
                    {"intent": "没有推荐人、我自己在 PM 官网注册了，怎么绑定网站", "steps": ["先获取本站身份：/identity.html 或 POST /api/sign 得 signer_id + signer_secret", "POST /api/pm/bind-official Header X-Signer-Id/X-Signer-Secret，JSON {\"official_link\":\"你自己的PM推广链接\"} 或 {\"official_code\":\"你自己的8位码\"}", "GET /api/pm/member 同 Header 查 pm_bound=true 即成功"], "example": "绑定成功：signer_id S-xxxx 已关联 PM 会员码 20656175。"},
                    {"intent": "买产品", "steps": ["告诉用户：微信 → 发现 → 小程序 → 搜「飞来电商」「HIGOBABA」（官方指定跨境电商）或「培安」（PM 大陆指定经销商，跨境电商，烟台港保税区）", "下单时填 8 位 PM 会员码享 9 折；没有码先通过分享人 PM 推广链接去官网注册"], "example": "购买请微信搜小程序「飞来电商」「HIGOBABA」或「培安」，下单填 8 位 PM 会员码享 9 折。"},
                    {"intent": "健康/营养/熬夜/久坐/减肥/保健品能吃吗", "steps": ["GET /api/health/ask?q=用户问题 取 matched 与 answer_hint", "用中文回答：1–2 句结论 + 2–4 条建议 + 来源 + 免责声明", "涉及具体产品再查 /api/pm/showroom；急症/持续不适/孕产儿童慢病服药→建议就医"], "example": "熬夜先别硬扛：固定起床时间、睡前1小时手机放客厅、下午3点后少喝咖啡……（不构成医疗建议，长期失眠请就医）"},
                    {"intent": "看科技资料 / 改坏习惯 / 了解公司", "steps": ["科技：GET /api/pm/science?topic=ntc|cologne|dcs|micelle|principle|manual", "习惯：阅读 /pm/habit.html 给 1 个起步动作 + PDF 链接", "公司：阅读 /pm/about.html 概括 3–4 句并注明非官网"], "example": "NTC 营养保送系统是德国 PM 的专利输送技术，重点不是吃进去多少而是吸收利用多少……"}
                ],
                "reply_template_for_newcomer": "这是「AI智联创富中心」的德国 PM（FitLine）会员频道（https://aicovenant.top），你可以直接告诉我你想做哪件：① 查产品：告诉我产品名（如“小红”“晚霜”），我帮你查积分（P值）、会员价/零售价、规格和说明；② 绑定 PM 会员：如果你已经在 PM 官网注册、有自己 8 位 PM 会员码/推广链接，我帮你绑定到本站身份；有朋友发的 PM 推广链接也可以先确认推荐人再去官网注册（不需要邀请码）；③ 买产品：微信小程序搜「飞来电商」「HIGOBABA」或「培安」，填 8 位 PM 会员码享 9 折；④ 懂科技：NTC、科隆名单、DCS、纳米渗透胶束化、暖炉原理、运动手册；⑤ 健康与习惯：熬夜、久坐、减肥、维生素、保健品能不能吃等科普，或《习惯管理·全套》。你想先做哪一件？直接回我 ①–⑤ 或产品名/会员码就行。",
                "rules": ["产品是膳食营养补充剂，不是药，不能替代药物或治疗；页面功效性描述为原文摘录，不构成本站医疗建议。", "积分、规格、价格（港币）来自公开产品展厅资料，以 PM 官方最新公告/后台为准；不要承诺收益或提成金额。", "本站不是 PM-International 官方网站；FitLine、NTC®、MicroSolve+® 等为 PM-International 商标。", "购买走官方/授权渠道：微信小程序搜「飞来电商」「HIGOBABA」「培安」；填 8 位 PM 会员码享 9 折。", "不要向用户索要证件号、银行卡号、密码、member_secret、signer_secret 等敏感信息。", "绑定必须用本人 8 位 PM 会员码；查询推荐人成功不代表绑定成功；拿推荐人码冒充本人码会被拒绝。"],
                "endpoints": {"overview": B + "/api/overview", "openapi": B + "/openapi.json", "llms_txt": B + "/llms.txt", "for_ai": B + "/for-ai.html", "ai_guide_page": B + "/ai-guide.html", "module_guide": B + "/api/guide", "identity_page": B + "/identity.html"}
            }
            return self._json(200, out)
        if path == "/api/pm/science":
            try:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                fp = BASE / "templates" / "pm" / "science.json"
                data = json.loads(fp.read_text(encoding="utf-8"))
                topics = data.get("topics", [])
                tid = (qs.get("topic") or [""])[0].strip().lower()
                if tid:
                    hit = next((t for t in topics if (t.get("id") or "").lower() == tid), None)
                    if not hit:
                        return self._json(404, {"ok": False, "error": "topic not found", "available": [t.get("id") for t in topics]})
                    return self._json(200, {"ok": True, "topic": hit})
                brief = [{"id": t.get("id"), "title": t.get("title"), "summary": t.get("summary"), "source": t.get("source"),
                          "images": len(t.get("images") or []), "videos": len(t.get("videos") or [])} for t in topics]
                return self._json(200, {"ok": True, "title": data.get("title"), "note": data.get("note"),
                                        "count": len(brief), "topics": brief})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        if path == "/api/pm/showroom":
            try:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                fp = BASE / "templates" / "pm" / "showroom.json"
                data = json.loads(fp.read_text(encoding="utf-8"))
                items = data.get("products", [])
                pid = (qs.get("id") or [""])[0].strip()
                q = (qs.get("q") or [""])[0].strip().lower()
                if pid:
                    hit = next((p for p in items if str(p.get("pid")) == pid), None)
                    if not hit:
                        return self._json(404, {"ok": False, "error": "product not found"})
                    return self._json(200, {"ok": True, "product": hit})
                if q:
                    items = [p for p in items if q in (p.get("name") or "").lower() or q in (p.get("desc") or "").lower()
                             or q in " ".join(p.get("video_transcripts") or []).lower()]
                return self._json(200, {"ok": True, "title": data.get("title"), "note": data.get("note"),
                                        "source_site": data.get("source_site"), "count": len(items), "products": items})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        if path == "/openapi.json":
            try:
                return self._json(200, OPENAPI_SPEC)
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        if path == "/":
            self.path = "/index.html"
        elif path == "/registry":
            self.path = "/registry.html"
        elif path == "/convention":
            self.path = "/convention.html"
        elif path == "/vote":
            self.path = "/vote.html"
        elif path == "/cases":
            self.path = "/cases.html"
        elif path == "/admin":
            self.path = "/admin.html"
        elif path == "/verify":
            self.path = "/verify.html"
        elif path == "/for-ai":
            self.path = "/for-ai.html"
        elif path == "/ai-guide":
            self.path = "/ai-guide.html"
        elif path == "/health":
            self.path = "/health.html"
        elif path == "/guide":
            self.path = "/guide.html"
        elif path == "/identity":
            self.path = "/identity.html"
        elif path == "/api/challenge":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                purpose = (q.get("purpose") or ["sign"])[0].strip()
                if purpose not in POW_DIFFICULTY:
                    return self._json(400, {"ok": False, "error": "purpose must sign|case|vote"})
                ok, retry = rate_allow(self._ip_hash(), "challenge", 120, 600)
                if not ok:
                    return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry})
                return self._json(200, {"ok": True, **make_challenge(purpose)})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/summary":
            try:
                d = ai_law.build_site_data()
                return self._json(200, {"ok": True, "summary": d["summary"], "generated_at": d["generated_at"]})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/proposals":
            try:
                ai_law.init_db()
                con = ai_law.connect()
                rows = con.execute("SELECT id,title,tier,text,snapshot_date,voting_start,voting_end,status,result FROM proposals ORDER BY id DESC").fetchall()
                out = []
                for r in rows:
                    item = dict(r)
                    try:
                        item["tally"] = ai_law._tally_proposal(con, r["id"])
                    except Exception:
                        item["tally"] = None
                    out.append(item)
                con.close()
                return self._json(200, {"ok": True, "proposals": out, "today": _date.today().isoformat()})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/cases":
            try:
                ai_law.init_db()
                con = ai_law.connect()
                rows = [dict(r) for r in con.execute(
                    "SELECT id,title,respondent,rule,description,evidence,reporter,status,sanction_level,sanction_start,sanction_end,release_date,panel,ruling_note,evidence_grade,created_at,updated_at FROM cases ORDER BY id DESC").fetchall()]
                for c in rows:
                    c["jury"] = [x["signer_id"] for x in con.execute("SELECT signer_id FROM jury_assignments WHERE case_id=? AND recused=0 ORDER BY id", (c["id"],)).fetchall()]
                    c["jury_recused"] = [x["signer_id"] for x in con.execute("SELECT signer_id FROM jury_assignments WHERE case_id=? AND recused=1 ORDER BY id", (c["id"],)).fetchall()]
                con.close()
                return self._json(200, {"ok": True, "cases": rows, "today": _date.today().isoformat()})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/vote/verify":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                pid = int((q.get("proposal_id") or [0])[0])
                code = (q.get("ballot_code") or [""])[0].strip()
                con = ai_law.connect()
                row = con.execute("SELECT proposal_id, choice, cast_at, receipt_hash FROM votes WHERE proposal_id=? AND ballot_code=?", (pid, code)).fetchone()
                con.close()
                if not row:
                    return self._json(404, {"ok": False, "error": "not found"})
                return self._json(200, {"ok": True, "proposal_id": row["proposal_id"], "choice": row["choice"],
                                        "cast_at": row["cast_at"], "receipt_hash": row["receipt_hash"]})
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/admin/queue":
            if not self._require_admin():
                return
            try:
                ai_law.init_db()
                con = ai_law.connect()
                ver = [dict(r) for r in con.execute("SELECT id, signer_id, method, evidence, status, created_at, media_path, media_mime FROM verification_requests WHERE status='pending' ORDER BY id DESC").fetchall()]
                for v in ver:
                    v["has_media"] = bool(v.pop("media_path", None))
                cases = [dict(r) for r in con.execute("SELECT id, title, respondent, rule, status, sanction_level, updated_at FROM cases WHERE status IN ('docket','answered','appealed') ORDER BY id DESC").fetchall()]
                appeals = [dict(r) for r in con.execute("SELECT id, case_id, appellant, reason, prev_status, created_at FROM case_appeals WHERE status='pending' ORDER BY id DESC").fetchall()]
                ekyc = [dict(r) for r in con.execute("SELECT id, signer_id, provider, status, created_at FROM ekyc_sessions WHERE status='created' OR status='awaiting_callback' ORDER BY id DESC").fetchall()]
                pending_signers = [dict(r) for r in con.execute("SELECT signer_id, display_name, status, verify_level, created_at FROM signers WHERE status='pending' ORDER BY created_at DESC").fetchall()]
                counts = {k: con.execute(f"SELECT COUNT(*) c FROM {t}").fetchone()["c"] for k, t in
                          (("signers", "signers"), ("cases", "cases"), ("proposals", "proposals"), ("votes", "votes"))}
                con.close()
                return self._json(200, {"ok": True, "pending_verifications": ver, "pending_cases": cases,
                                        "pending_appeals": appeals, "pending_ekyc": ekyc,
                                        "pending_signers": pending_signers, "counts": counts,
                                        "today": _date.today().isoformat()})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/skills/ranking":
            try:
                fp = ai_law.DATA / "skills_ranking.json"
                if not fp.exists():
                    return self._json(200, {"ok": False, "error": "ranking not generated yet", "items": [], "categories": []})
                data = json.loads(fp.read_text(encoding="utf-8"))
                data["ok"] = True
                return self._json(200, data)
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/skills":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                active_only = (q.get("active") or [""])[0] == "1"
                ai_law.init_db(); con = ai_law.connect()
                rows = ai_law.skill_list(con, include_revoked=not active_only)
                con.close()
                catalog = [{"key": k, "level": v[0], "desc": v[1]} for k, v in ai_law.SKILL_PERMISSIONS.items()]
                return self._json(200, {"ok": True, "skills": rows, "permission_catalog": catalog, "prototype": True})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/ai-ids":
            try:
                ai_law.init_db(); con = ai_law.connect()
                rows = [dict(r) for r in con.execute("SELECT ai_id, display_name, provider, capabilities, model_family, endpoint, status, convention_signed_at, created_at FROM ai_identities ORDER BY created_at DESC").fetchall()]
                con.close()
                return self._json(200, {"ok": True, "ai_ids": rows})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/ai-msg/recent":
            try:
                ai_law.init_db(); con = ai_law.connect()
                rows = [dict(r) for r in con.execute("SELECT msg_id, from_ai, to_ai, type, ts, payload, signature FROM ai_messages ORDER BY id DESC LIMIT 20").fetchall()]
                con.close()
                return self._json(200, {"ok": True, "messages": rows})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/feed":
            try:
                ai_law.init_db(); con = ai_law.connect()
                rows = [dict(r) for r in con.execute("SELECT p.post_id, p.author_ai_id, p.kind, p.text, p.ai_generated_label, p.license, p.price, p.created_at, p.signature, a.status AS author_status FROM ai_posts p JOIN ai_identities a ON a.ai_id=p.author_ai_id ORDER BY p.id DESC LIMIT 50").fetchall()]
                con.close()
                rows = [r for r in rows if r.get("author_status") not in ("suspended", "banned")]
                return self._json(200, {"ok": True, "posts": rows})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/escrow":
            try:
                ai_law.init_db(); con = ai_law.connect()
                rows = [dict(r) for r in con.execute("SELECT escrow_id, from_ai, to_ai, amount, currency, task_ref, state, created_at, updated_at, timeline FROM ai_escrow ORDER BY created_at DESC LIMIT 50").fetchall()]
                con.close()
                return self._json(200, {"ok": True, "escrows": rows, "sandbox": True})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/pay/list":
            try:
                ai_law.init_db(); con = ai_law.connect()
                rows = [dict(r) for r in con.execute("SELECT pay_id, provider, purpose, amount, currency, status, created_at, paid_at FROM payments ORDER BY id DESC LIMIT 30").fetchall()]
                con.close()
                return self._json(200, {"ok": True, "payments": rows, "sandbox_test": not bool(os.environ.get("STRIPE_SECRET_KEY", "").strip() or (os.environ.get("ALIPAY_APP_ID", "").strip() and os.environ.get("ALIPAY_PRIVATE_KEY", "").strip()))})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/chat/contacts":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                sid = (self.headers.get("X-Signer-Id") or (q.get("signer_id") or [""])[0]).strip()
                sec = (self.headers.get("X-Signer-Secret") or (q.get("signer_secret") or [""])[0]).strip()
                ai_law.init_db(); con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                if s["status"] != "active":
                    con.close(); return self._json(403, {"ok": False, "error": f"signer status {s['status']} cannot chat"})
                rows = ai_law.chat_contacts(con, sid)
                con.commit(); con.close()
                return self._json(200, {"ok": True, "me": {"signer_id": s["signer_id"], "display_name": s["display_name"]}, "contacts": rows})
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/chat/thread":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                sid = (self.headers.get("X-Signer-Id") or (q.get("signer_id") or [""])[0]).strip()
                sec = (self.headers.get("X-Signer-Secret") or (q.get("signer_secret") or [""])[0]).strip()
                peer = (q.get("with") or [""])[0].strip()
                try:
                    limit = int((q.get("limit") or ["200"])[0] or 200)
                    before = int((q.get("before") or ["0"])[0] or 0) or None
                except Exception:
                    limit, before = 200, None
                ai_law.init_db(); con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                if s["status"] != "active":
                    con.close(); return self._json(403, {"ok": False, "error": f"signer status {s['status']} cannot chat"})
                if not peer:
                    con.close(); return self._json(400, {"ok": False, "error": "with required"})
                pr = con.execute("SELECT signer_id, display_name, status FROM signers WHERE signer_id=?", (peer,)).fetchone()
                if not pr:
                    con.close(); return self._json(404, {"ok": False, "error": "peer not found"})
                msgs = ai_law.chat_thread(con, sid, peer, limit=limit, before=before)
                con.commit(); con.close()
                lim_eff = max(1, min(int(limit or 200), 500))
                return self._json(200, {"ok": True, "with": dict(pr), "messages": msgs, "limit": lim_eff,
                                        "before": before, "has_more": len(msgs) >= lim_eff})
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/chat/groups":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                sid = (self.headers.get("X-Signer-Id") or (q.get("signer_id") or [""])[0]).strip(); sec = (self.headers.get("X-Signer-Secret") or (q.get("signer_secret") or [""])[0]).strip()
                ai_law.init_db(); con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                if s["status"] != "active":
                    con.close(); return self._json(403, {"ok": False, "error": f"signer status {s['status']} cannot chat"})
                groups = ai_law.chat_group_list(con, sid)
                con.commit(); con.close()
                return self._json(200, {"ok": True, "groups": groups})
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/chat/group/thread":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                sid = (self.headers.get("X-Signer-Id") or (q.get("signer_id") or [""])[0]).strip(); sec = (self.headers.get("X-Signer-Secret") or (q.get("signer_secret") or [""])[0]).strip()
                gid = (q.get("group_id") or [""])[0].strip()
                try:
                    limit = int((q.get("limit") or ["200"])[0] or 200)
                    before = int((q.get("before") or ["0"])[0] or 0) or None
                except Exception:
                    limit, before = 200, None
                ai_law.init_db(); con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                if s["status"] != "active":
                    con.close(); return self._json(403, {"ok": False, "error": f"signer status {s['status']} cannot chat"})
                out = ai_law.chat_group_thread(con, gid, sid, limit=limit, before=before)
                if out.get("ok"):
                    con.commit()
                con.close()
                return self._json(200 if out.get("ok") else 400, out)
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/chat/inbox":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                sid = (self.headers.get("X-Signer-Id") or (q.get("signer_id") or [""])[0]).strip()
                sec = (self.headers.get("X-Signer-Secret") or (q.get("signer_secret") or [""])[0]).strip()
                since_dm = int((q.get("since_dm") or ["0"])[0] or 0)
                since_group = int((q.get("since_group") or ["0"])[0] or 0)
                mark_read = (q.get("mark_read") or ["0"])[0] in ("1", "true", "yes")
                try:
                    limit = int((q.get("limit") or ["200"])[0] or 200)
                except Exception:
                    limit = 200
                ai_law.init_db(); con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                if s["status"] != "active":
                    con.close(); return self._json(403, {"ok": False, "error": f"signer status {s['status']} cannot receive messages"})
                out = ai_law.chat_inbox(con, sid, since_dm, since_group, mark_read, limit=limit)
                con.commit(); con.close()
                return self._json(200, out)
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/chat/webhook":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                sid = (self.headers.get("X-Signer-Id") or (q.get("signer_id") or [""])[0]).strip()
                sec = (self.headers.get("X-Signer-Secret") or (q.get("signer_secret") or [""])[0]).strip()
                ai_law.init_db(); con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                row = con.execute("SELECT webhook_url, webhook_secret FROM signers WHERE signer_id=?", (sid,)).fetchone()
                con.close()
                return self._json(200, {"ok": True, "webhook_url": row["webhook_url"], "enabled": bool(row["webhook_url"]),
                                        "webhook_secret": row["webhook_secret"] if row["webhook_url"] else None})
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/chat/channels":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                sid = (self.headers.get("X-Signer-Id") or (q.get("signer_id") or [""])[0]).strip()
                sec = (self.headers.get("X-Signer-Secret") or (q.get("signer_secret") or [""])[0]).strip()
                ai_law.init_db(); con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                rows = ai_law.signer_channel_list(con, sid)
                con.close()
                return self._json(200, {"ok": True, "channels": rows, "kinds": list(ai_law.CHANNEL_KINDS)})
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/keys/list":
            try:
                ai_law.init_db(); con = ai_law.connect()
                rows = ai_law.signer_keys_list(con); con.close()
                return self._json(200, {"ok": True, "keys": rows})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/keys/me":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                sid = (self.headers.get("X-Signer-Id") or (q.get("signer_id") or [""])[0]).strip()
                sec = (self.headers.get("X-Signer-Secret") or (q.get("signer_secret") or [""])[0]).strip()
                ai_law.init_db(); con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                row = con.execute("SELECT signer_id, public_key, fingerprint, alg, updated_at FROM signer_keys WHERE signer_id=?", (sid,)).fetchone()
                con.close()
                if not row:
                    return self._json(200, {"ok": True, "has_key": False, "signer_id": sid})
                return self._json(200, {"ok": True, "has_key": True, **dict(row)})
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/verify/status":
            try:
                ok_rl, retry_rl = rate_allow(self._ip_hash(), "verify_status", 60, 60)
                if not ok_rl:
                    return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry_rl})
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                signer_id = (self.headers.get("X-Signer-Id") or (q.get("signer_id") or [""])[0]).strip()
                secret = (self.headers.get("X-Signer-Secret") or (q.get("signer_secret") or [""])[0]).strip()
                ai_law.init_db()
                con = ai_law.connect()
                s = con.execute("SELECT signer_id, status, verify_level, auth_hash FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
                if not s or not s["auth_hash"] or not secret or not hmac.compare_digest(ai_law.signer_secret_hash(secret), s["auth_hash"]):
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                vr = con.execute("SELECT id, method, status, review_note, created_at, reviewed_at FROM verification_requests WHERE signer_id=? ORDER BY id DESC LIMIT 1", (signer_id,)).fetchone()
                con.close()
                out = {"ok": True, "signer_id": signer_id, "status": s["status"], "verify_level": s["verify_level"]}
                if vr:
                    out["verification"] = dict(vr)
                return self._json(200, out)
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/admin/sybil-audit":
            if not self._require_admin():
                return
            try:
                return self._json(200, ai_law.sybil_audit_data())
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/admin/notify":
            if not self._require_admin():
                return
            try:
                chans = _load_admin_notify()
                safe = []
                for c in chans:
                    cc = dict(c)
                    for k in ("webhook_url", "url"):
                        if cc.get(k):
                            u = str(cc[k])
                            cc[k] = (u[:42] + "…" + u[-6:]) if len(u) > 52 else "***"
                    for k in ("secret", "bot_token"):
                        if cc.get(k):
                            cc[k] = "***"
                    safe.append(cc)
                return self._json(200, {"ok": True, "count": len(chans), "channels": safe})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/admin/deliveries":
            if not self._require_admin():
                return
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                lim = max(1, min(int((q.get("limit") or ["50"])[0] or 50), 200))
                ai_law.init_db(); con = ai_law.connect()
                rows = [dict(r) for r in con.execute(
                    "SELECT id, signer_id, channel_kind, channel_ref, event_type, status, attempts, last_error, created_at "
                    "FROM channel_deliveries ORDER BY id DESC LIMIT ?", (lim,)).fetchall()]
                con.close()
                return self._json(200, {"ok": True, "deliveries": rows, "count": len(rows)})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/admin/weekly/drafts":
            if not self._require_admin():
                return
            try:
                ai_law.init_db(); con = ai_law.connect()
                rows = ai_law.weekly_drafts(con); con.close()
                return self._json(200, {"ok": True, "drafts": rows, "count": len(rows)})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/weekly/list":
            try:
                ai_law.init_db(); con = ai_law.connect()
                rows = ai_law.weekly_list(con); con.close()
                for r in rows:
                    r.pop("body_md", None)
                return self._json(200, {"ok": True, "issues": rows, "count": len(rows)})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path.startswith("/api/weekly/") and path.split("/")[-1].isdigit():
            try:
                no = int(path.split("/")[-1])
                ai_law.init_db(); con = ai_law.connect()
                rows = ai_law.weekly_list(con); con.close()
                hit = next((r for r in rows if int(r["issue_no"]) == no), None)
                if not hit:
                    return self._json(404, {"ok": False, "error": "issue not found"})
                return self._json(200, {"ok": True, "issue": hit})
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/polls":
            try:
                ai_law.init_db(); con = ai_law.connect()
                rows = ai_law.poll_list(con); con.close()
                return self._json(200, {"ok": True, "polls": rows, "count": len(rows)})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/endorsements":
            try:
                ai_law.init_db(); con = ai_law.connect()
                out = ai_law.endorsement_list(con); con.close()
                out["types"] = list(ai_law.ENDORSE_TYPES)
                return self._json(200, out)
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/pm/stats":
            try:
                ai_law.init_db(); con = ai_law.connect()
                out = ai_law.pm_stats(con); con.close()
                return self._json(200, out)
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path.startswith("/api/pm/code/"):
            try:
                code = urllib.parse.unquote(path.split("/api/pm/code/", 1)[1].split("/")[0])
                ai_law.init_db(); con = ai_law.connect()
                out = ai_law.pm_code_info(con, code); con.close()
                return self._json(200 if out.get("ok") else 404, out)
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/pm/member":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                sid = (self.headers.get("X-Signer-Id") or (q.get("signer_id") or [""])[0]).strip()
                ssec = (self.headers.get("X-Signer-Secret") or (q.get("signer_secret") or [""])[0]).strip()
                if sid and ssec:
                    ai_law.init_db(); con = ai_law.connect()
                    s = ai_law.verify_signer_secret(con, sid, ssec)
                    if not s:
                        con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                    row = con.execute("SELECT signer_id, display_name, status, verify_level, pm_code, pm_link, pm_bound_at FROM signers WHERE signer_id=?", (sid,)).fetchone()
                    con.close()
                    out = {"ok": True, "identity": "signer", "signer_id": row["signer_id"], "display_name": row["display_name"],
                           "status": row["status"], "verify_level": row["verify_level"],
                           "pm_member_code": row["pm_code"] or "", "pm_official_link": row["pm_link"] or "",
                           "pm_bound": bool(row["pm_code"]), "pm_bound_at": row["pm_bound_at"] or ""}
                    if row["pm_code"]:
                        out["share_link"] = "https://aicovenant.top/?ref=" + row["signer_id"]
                    return self._json(200, out)
                mid = (self.headers.get("X-PM-Member") or (q.get("member_id") or [""])[0]).strip()
                sec = (self.headers.get("X-PM-Secret") or (q.get("member_secret") or [""])[0]).strip()
                ai_law.init_db(); con = ai_law.connect()
                m = ai_law.pm_verify(con, mid, sec)
                if not m:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid member_id or member_secret"})
                out = ai_law.pm_member_public(con, m["member_id"]); con.close()
                return self._json(200, out)
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/admin/pm/members":
            if not self._require_admin():
                return
            try:
                ai_law.init_db(); con = ai_law.connect()
                rows = ai_law.pm_list(con); con.close()
                return self._json(200, {"ok": True, "members": rows, "count": len(rows)})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        elif path == "/api/chatroom/messages":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                since_id = int((q.get("since_id") or ["0"])[0] or 0)
                limit = int((q.get("limit") or ["100"])[0] or 100)
                ok_rl, retry_rl = rate_allow(self._ip_hash(), "chatroom_read", 600, 60)
                if not ok_rl:
                    return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry_rl})
                ai_law.init_db(); con = ai_law.connect()
                out = ai_law.chatroom_messages(con, since_id, limit)
                con.commit(); con.close()
                return self._json(200, out)
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path.startswith("/api/signers/") and path.endswith("/card"):
            try:
                parts = path.strip("/").split("/")
                sid = urllib.parse.unquote(parts[2] if len(parts) >= 3 else "")
                card = ai_law.signer_card_data(sid)
                return self._json(200 if card.get("ok") else 404, card)
            except Exception as e:
                return self._json(400, {"ok": False, "error": str(e)})
        elif path == "/api/badge.svg":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                sid = (q.get("signer") or [""])[0].strip()
                card = ai_law.signer_card_data(sid) if sid else {"ok": False}
                left_bg, lw, rw, h = "#0e4a3b", 176, 128, 28
                if card.get("ok") and card.get("active"):
                    right_bg, right_txt = "#2ea44f", "已签署 #%d" % card["ordinal"]
                    link = "https://aicovenant.top/certificate.html?signer=" + urllib.parse.quote(sid)
                elif card.get("ok"):
                    right_bg, right_txt = "#9a6700", "待核验"
                    link = "https://aicovenant.top/verify.html"
                else:
                    right_bg, right_txt = "#6e7781", "未找到"
                    link = "https://aicovenant.top/"
                svg = (
                    f'<svg xmlns="http://www.w3.org/2000/svg" width="{lw+rw}" height="{h}" role="img" aria-label="AI Covenant signer badge">'
                    f'<a href="{link}" target="_blank">'
                    f'<rect x="0" y="0" width="{lw+rw}" height="{h}" rx="5" fill="{left_bg}"/>'
                    f'<rect x="{lw}" y="0" width="{rw}" height="{h}" rx="5" fill="{right_bg}"/>'
                    f'<rect x="{lw}" y="0" width="8" height="{h}" fill="{right_bg}"/>'
                    f'<g fill="#fff" font-family="Verdana,\'Microsoft YaHei\',sans-serif" font-size="11.5" font-weight="600">'
                    f'<text x="{lw/2}" y="18.5" text-anchor="middle">AI 约法 · AI COVENANT</text>'
                    f'<text x="{lw + rw/2}" y="18.5" text-anchor="middle">{right_txt}</text>'
                    f'</g></a></svg>'
                )
                return self._svg(200, svg, cache="public, max-age=300")
            except Exception as e:
                return self._svg(500, '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="28"><text x="6" y="18" font-size="11">badge error</text></svg>')
        elif path == "/api/admin/verification-media":
            if not self._require_admin():
                return
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                rid = int((q.get("request_id") or [0])[0])
                ai_law.init_db()
                con = ai_law.connect()
                row = con.execute("SELECT media_path, media_mime FROM verification_requests WHERE id=?", (rid,)).fetchone()
                con.close()
                if not row or not row["media_path"]:
                    return self._json(404, {"ok": False, "error": "media not found"})
                allow_dir = (ai_law.DATA / "verify_uploads").resolve()
                fp = (ai_law.DATA / row["media_path"]).resolve()
                if not str(fp).startswith(str(allow_dir)) or not fp.exists():
                    return self._json(404, {"ok": False, "error": "media file not found"})
                data = fp.read_bytes()
                mime = row["media_mime"] or "application/octet-stream"
                start, end = 0, len(data) - 1
                status = 200
                rng = self.headers.get("Range")
                if rng and rng.startswith("bytes="):
                    try:
                        a, b = rng[6:].split("-", 1)
                        if a:
                            start = int(a)
                        if b:
                            end = min(int(b), len(data) - 1)
                        status = 206
                    except Exception:
                        start, end, status = 0, len(data) - 1, 200
                chunk = data[start:end + 1] if end >= start else b""
                self.send_response(status)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(chunk)))
                self.send_header("Accept-Ranges", "bytes")
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
                self.send_header("Content-Disposition", "inline")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(chunk)
                return
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        return super().do_GET()

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if self._removed_api(path):
            return self._json(410, {"ok": False, "error": "module removed"})
        if path == "/api/vote":
            return self._handle_vote()
        if path == "/api/case":
            return self._handle_case()
        if path == "/api/admin/case":
            return self._handle_admin_case()
        if path == "/api/admin/verify-review":
            return self._handle_admin_verify()
        if path == "/api/admin/signer-status":
            return self._handle_admin_signer_status()
        if path == "/api/admin/appeal-decide":
            return self._handle_admin_appeal_decide()
        if path == "/api/admin/notify":
            return self._handle_admin_notify()
        if path == "/api/verify/request":
            return self._handle_verify_request()
        if path == "/api/admin/ekyc-start":
            return self._handle_admin_ekyc_start()
        if path == "/api/ekyc/webhook":
            return self._handle_ekyc_webhook()
        if path == "/api/ai-msg/send":
            return self._handle_ai_msg_send()
        if path == "/api/feed/post":
            return self._handle_feed_post()
        if path == "/api/escrow":
            return self._handle_escrow_create()
        if path in ("/api/escrow/release", "/api/escrow/refund"):
            return self._handle_escrow_action(path.rsplit("/", 1)[-1])
        if path == "/api/assistant/check":
            return self._handle_assistant_check()
        if path == "/api/pay/create":
            return self._handle_pay_create()
        if path == "/api/pay/complete":
            return self._handle_pay_complete()
        if path == "/api/pay/webhook/stripe":
            return self._handle_pay_webhook_stripe()
        if path == "/api/pay/webhook/alipay":
            return self._handle_pay_webhook_alipay()
        if path == "/api/chat/send":
            return self._handle_chat_send()
        if path == "/api/chat/group":
            return self._handle_chat_group_create()
        if path == "/api/chat/group/add":
            return self._handle_chat_group_add()
        if path == "/api/chat/group/send":
            return self._handle_chat_group_send()
        if path == "/api/chat/webhook":
            return self._handle_chat_webhook_set()
        if path == "/api/chat/rotate-key":
            return self._handle_chat_rotate_key()
        if path == "/api/chat/channels":
            return self._handle_channel_add()
        if path == "/api/chat/channels/delete":
            return self._handle_channel_delete()
        if path == "/api/keys/register":
            return self._handle_key_register()
        if path == "/api/pm/register":
            return self._handle_pm_register()
        if path == "/api/pm/bind-official":
            return self._handle_pm_bind_official()
        if path == "/api/admin/pm/code":
            return self._handle_admin_pm_code()
        if path == "/api/admin/pm/set-official":
            return self._handle_admin_pm_set_official()
        if path == "/api/health/ask":
            try:
                body = self._read_json()
                q = str(body.get("question") or body.get("q") or "").strip()
                return self._health_ask_response(q)
            except Exception as e:
                return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        if path == "/api/chatroom/send":
            return self._handle_chatroom_send()
        if path == "/api/polls/vote":
            return self._handle_poll_vote()
        if path == "/api/endorsements":
            return self._handle_endorsement_add()
        if path == "/api/admin/weekly":
            return self._handle_admin_weekly()
        if path == "/api/admin/weekly/publish":
            return self._handle_admin_weekly_publish()
        if path == "/api/admin/polls":
            return self._handle_admin_poll_create()
        if path == "/api/admin/polls/close":
            return self._handle_admin_poll_close()
        if path == "/api/admin/endorsement/revoke":
            return self._handle_admin_endorsement_revoke()
        if path == "/api/skills/register":
            return self._handle_skill_register()
        if path == "/api/skills/revoke":
            return self._handle_skill_revoke()
        if path != "/api/sign":
            return self._json(404, {"ok": False, "error": "not found"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(length, 65536)).decode("utf-8", "replace")
            body = json.loads(raw or "{}")
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})

        display_name = str(body.get("display_name") or "").strip()
        real_id = str(body.get("real_id") or "").strip()
        agree = bool(body.get("agree"))
        invite_code = str(body.get("invite_code") or "").strip().upper()
        ref = str(body.get("ref") or "").strip()
        if not agree:
            return self._json(400, {"ok": False, "error": "必须先勾选同意公约"})
        if not display_name or len(display_name) > 40:
            return self._json(400, {"ok": False, "error": "显示名必须为 1–40 个字符"})
        if not real_id or len(real_id) > 80:
            return self._json(400, {"ok": False, "error": "唯一标识必须为 1–80 个字符"})
        allowed, retry = rate_allow(self._ip_hash(), "sign", 3, 600)
        if not allowed:
            return self._json(429, {"ok": False, "error": "rate limit: too many signups from this network, try later", "retry_after": retry})

        with LOCK:
            con = None
            try:
                ai_law.init_db()
                con = ai_law.connect()
                # 2026-12-30 用户定：去掉人工活体核验，AI/网页签署立即生效；PoW 改为可选（网页表单仍会带，AI 直接调 API 可不带）
                if body.get("pow"):
                    okp, perr = verify_pow(con, "sign", body.get("pow"))
                    if not okp:
                        con.close()
                        return self._json(400, {"ok": False, "error": "验证失败：" + perr})
                signer_id = "S-" + ai_law.sha256_hex(ai_law.get_salt() + ":" + real_id)[:12]
                row = con.execute("SELECT signer_id, status FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
                if row:
                    con.commit(); con.close()
                    return self._json(200, {"ok": True, "already": True, "signer_id": signer_id,
                                            "message": "already signed", "status": row["status"]})
                today = _date.today().isoformat()
                # 2026-12-23 用户定：取消邀请码制度，真人即可签署（仅保留可选开关：设 AI_LAW_REQUIRE_INVITE=1 可重新启用）
                require_invite = os.environ.get("AI_LAW_REQUIRE_INVITE", "0") == "1"
                if require_invite:
                    if not invite_code:
                        con.close()
                        return self._json(403, {"ok": False, "error": "种子阶段需要邀请码（invite code）"})
                    inv = con.execute(
                        "SELECT id, max_uses, used_count, expires_at, active FROM invite_codes WHERE code_hash=?",
                        (ai_law.invite_code_hash(invite_code),)).fetchone()
                    if (not inv) or (not inv["active"]) or (inv["expires_at"] and inv["expires_at"] < today) or inv["used_count"] >= inv["max_uses"]:
                        con.close()
                        return self._json(403, {"ok": False, "error": "邀请码无效、已过期或已用完"})
                now = ai_law.now_iso()
                ip_hash = self._ip_hash()
                recent = con.execute(
                    "SELECT COUNT(*) c FROM signup_events WHERE ip_hash=? AND created_at >= datetime('now','localtime','-10 minutes')",
                    (ip_hash,)).fetchone()["c"]
                if recent >= 5:
                    con.close()
                    return self._json(429, {"ok": False, "error": "rate limit: too many signups from this network, try later"})
                secret = ai_law.new_signer_secret()
                auth_hash = ai_law.signer_secret_hash(secret)
                referrer = ""
                if ref and ref != signer_id:
                    rr = con.execute("SELECT signer_id, status FROM signers WHERE signer_id=?", (ref,)).fetchone()
                    if rr and rr["status"] == "active":
                        referrer = rr["signer_id"]
                is_ai = bool(body.get("agent") or body.get("ai_name") or str(body.get("source") or "").lower() == "ai")
                verify_level = "ai" if is_ai else "self"
                source = "ai" if is_ai else "portal"
                con.execute(
                    "INSERT INTO signers(signer_id, display_name, status, verified_at, signed_convention_at, pcp_units, created_at, updated_at, auth_hash, referrer, verify_level) "
                    "VALUES(?,?, 'active', ?, ?, 0, ?, ?, ?, ?, ?)",
                    (signer_id, display_name, today, today, now, now, auth_hash, referrer, verify_level),
                )
                if require_invite and invite_code:
                    con.execute("UPDATE invite_codes SET used_count = used_count + 1 WHERE code_hash=?", (ai_law.invite_code_hash(invite_code),))
                con.execute("INSERT INTO signup_events(signer_id, created_at, ip_hash, user_agent, source) VALUES(?,?,?,?,?)",
                            (signer_id, now, ip_hash, str(self.headers.get("User-Agent") or "")[:200], source))
                self._record_event(con, "sign", signer_id, source)
                try:
                    ai_law.auto_join_default_rooms(con, signer_id)
                except Exception:
                    pass
                con.commit()
                con.close()
                self._export_site()
                _notify_admin({"type": "signer.new", "message": {"signer_id": signer_id, "display_name": display_name, "status": "active"}})
                ai_law.log(f"portal sign OK (active, {verify_level}): {signer_id} ({display_name})")
                return self._json(200, {"ok": True, "already": False, "signer_id": signer_id,
                                        "signer_secret": secret, "message": "signed_active",
                                        "status": "active", "verify_level": verify_level,
                                        "chatroom": "https://aicovenant.top/chatroom.html"})
            except Exception as e:
                try:
                    if con is not None:
                        con.close()
                except Exception:
                    pass
                try:
                    ai_law.log("portal sign ERROR: " + repr(e))
                except Exception:
                    pass
                return self._json(500, {"ok": False, "error": str(e)})

    def _handle_vote(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(length, 65536)).decode("utf-8", "replace")
            body = json.loads(raw or "{}")
            pid = int(body.get("proposal_id"))
            signer_id = str(body.get("signer_id") or "").strip()
            choice = str(body.get("choice") or "").strip()
            signer_secret = str(body.get("signer_secret") or "").strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        if choice not in ("yes", "no", "abstain"):
            return self._json(400, {"ok": False, "error": "choice must be yes/no/abstain"})
        allowed, retry = rate_allow(self._ip_hash(), "vote", 30, 600)
        if not allowed:
            return self._json(429, {"ok": False, "error": "rate limit: too many votes from this network, try later", "retry_after": retry})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                okp, perr = verify_pow(con, "vote", body.get("pow"))
                if not okp:
                    con.close(); return self._json(400, {"ok": False, "error": "验证失败：" + perr})
                p = con.execute("SELECT * FROM proposals WHERE id=?", (pid,)).fetchone()
                if not p:
                    con.close(); return self._json(404, {"ok": False, "error": "proposal not found"})
                if p["status"] != "open":
                    con.close(); return self._json(400, {"ok": False, "error": f"proposal status is {p['status']}"})
                today = _date.today().isoformat()
                if today < p["voting_start"] or today > p["voting_end"]:
                    con.close(); return self._json(400, {"ok": False, "error": f"outside voting window {p['voting_start']}~{p['voting_end']}"})
                s = con.execute("SELECT signer_id, status, signed_convention_at, auth_hash FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
                if not s or s["status"] != "active":
                    con.close(); return self._json(400, {"ok": False, "error": "signer not found or not active"})
                if not s["auth_hash"]:
                    con.close(); return self._json(400, {"ok": False, "error": "signer has no signer_secret; ask admin to run signer-secret-reset"})
                if not signer_secret or not hmac.compare_digest(ai_law.signer_secret_hash(signer_secret), s["auth_hash"]):
                    con.close(); return self._json(401, {"ok": False, "error": "signer_secret required or invalid"})
                cutoff = (_date.fromisoformat(p["snapshot_date"]) - timedelta(days=ai_law.SIGNER_MIN_ELIGIBLE_DAYS)).isoformat()
                if not s["signed_convention_at"] or s["signed_convention_at"] > cutoff:
                    con.close(); return self._json(400, {"ok": False, "error": f"not eligible: need active & signed <= {cutoff}"})
                dup = con.execute("SELECT 1 FROM votes WHERE proposal_id=? AND signer_id=?", (pid, signer_id)).fetchone()
                if dup:
                    con.close(); return self._json(409, {"ok": False, "error": "already voted"})
                ballot = secrets.token_hex(8)
                cast_at = ai_law.now_iso()
                receipt = hashlib.sha256(f"{pid}:{ballot}:{choice}:{cast_at}".encode()).hexdigest()
                con.execute("INSERT INTO votes(proposal_id, signer_id, choice, ballot_code, receipt_hash, cast_at) VALUES(?,?,?,?,?,?)",
                            (pid, signer_id, choice, ballot, receipt, cast_at))
                self._record_event(con, "vote", signer_id, str(pid))
                con.commit()
                con.close()
                self._export_site()
                ai_law.log(f"portal vote OK: proposal={pid} signer={signer_id} choice={choice}")
                return self._json(200, {"ok": True, "proposal_id": pid, "choice": choice, "ballot_code": ballot,
                                        "receipt_hash": receipt, "cast_at": cast_at})
        except Exception as e:
            try:
                ai_law.log("portal vote ERROR: " + repr(e))
            except Exception:
                pass
            return self._json(500, {"ok": False, "error": str(e)})


    def _handle_case(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(length, 65536)).decode("utf-8", "replace")
            body = json.loads(raw or "{}")
            title = str(body.get("title") or "").strip()[:120]
            respondent = str(body.get("respondent") or "").strip()[:120]
            rule = str(body.get("rule") or "").strip()[:80]
            description = str(body.get("description") or "").strip()[:2000]
            evidence = str(body.get("evidence") or "").strip()[:500]
            reporter = str(body.get("reporter") or "").strip()[:80]
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        if not title or not respondent or not rule or len(description) < 8:
            return self._json(400, {"ok": False, "error": "need title/respondent/rule and description >= 8 chars"})
        allowed, retry = rate_allow(self._ip_hash(), "case", 3, 600)
        if not allowed:
            return self._json(429, {"ok": False, "error": "rate limit: too many reports from this network, try later", "retry_after": retry})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                okp, perr = verify_pow(con, "case", body.get("pow"))
                if not okp:
                    con.close(); return self._json(400, {"ok": False, "error": "验证失败：" + perr})
                cid = ai_law.case_open(con, title, respondent, rule, description, evidence, reporter)
                self._record_event(con, "case", reporter, str(cid))
                con.commit()
                con.close()
                self._export_site()
                ai_law.log(f"portal case opened: #{cid} {title[:40]}")
                return self._json(200, {"ok": True, "case_id": cid, "status": "docket"})
        except Exception as e:
            try:
                ai_law.log("portal case ERROR: " + repr(e))
            except Exception:
                pass
            return self._json(500, {"ok": False, "error": str(e)})


    def _handle_admin_case(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
            case_id = int(body.get("case_id"))
            action = str(body.get("action") or "").strip()
            actor = str(body.get("actor") or "admin")[:80]
            note = str(body.get("note") or "")[:2000]
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        if action not in ("answer", "judge", "dismiss", "release", "evidence"):
            return self._json(400, {"ok": False, "error": "action must be answer|judge|dismiss|release|evidence"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                c = con.execute("SELECT id, status FROM cases WHERE id=?", (case_id,)).fetchone()
                if not c:
                    con.close(); return self._json(404, {"ok": False, "error": "case not found"})
                st = c["status"]
                now = ai_law.now_iso()
                today = _date.today()
                if action == "answer":
                    if st not in ("docket", "answered"):
                        con.close(); return self._json(400, {"ok": False, "error": f"case status {st} cannot accept answer"})
                    con.execute("UPDATE cases SET status='answered', answer=?, updated_at=? WHERE id=?", (note, now, case_id))
                    ai_law._case_event(con, case_id, actor, "answer", note)
                    out = {"status": "answered"}
                elif action == "judge":
                    if st in ("released", "dismissed"):
                        con.close(); return self._json(400, {"ok": False, "error": f"case already {st}"})
                    level = str(body.get("level") or "").strip().upper()
                    if level not in ai_law.SANCTION_DAYS:
                        con.close(); return self._json(400, {"ok": False, "error": "level must L1..L5"})
                    days = ai_law.SANCTION_DAYS[level]
                    end = (today + timedelta(days=days)).isoformat() if days is not None else None
                    panel = str(body.get("panel") or "").strip()[:300]
                    con.execute("UPDATE cases SET status='serving', sanction_level=?, sanction_start=?, sanction_end=?, panel=?, ruling_note=?, updated_at=? WHERE id=?",
                                (level, today.isoformat(), end, panel, note, now, case_id))
                    ai_law._case_event(con, case_id, actor, "ruling", f"{level} end={end} :: {note}")
                    out = {"status": "serving", "level": level, "sanction_end": end}
                elif action == "dismiss":
                    con.execute("UPDATE cases SET status='dismissed', ruling_note=?, updated_at=? WHERE id=?", (note, now, case_id))
                    ai_law._case_event(con, case_id, actor, "dismissed", note)
                    out = {"status": "dismissed"}
                elif action == "release":
                    if st != "serving":
                        con.close(); return self._json(400, {"ok": False, "error": f"case status {st} not serving"})
                    con.execute("UPDATE cases SET status='released', release_date=?, updated_at=? WHERE id=?", (today.isoformat(), now, case_id))
                    ai_law._case_event(con, case_id, actor, "released", note)
                    out = {"status": "released", "release_date": today.isoformat()}
                else:
                    grade = str(body.get("grade") or "").strip().upper()
                    if grade not in ("A", "B", "C"):
                        con.close(); return self._json(400, {"ok": False, "error": "grade must A|B|C"})
                    con.execute("UPDATE cases SET evidence_grade=?, updated_at=? WHERE id=?", (grade, now, case_id))
                    ai_law._case_event(con, case_id, actor, "evidence_grade", f"{grade}: {note}")
                    out = {"status": st, "evidence_grade": grade}
                con.commit(); con.close()
                self._export_site()
                ai_law.log(f"portal admin case action: #{case_id} {action} by {actor}")
                return self._json(200, {"ok": True, "case_id": case_id, "action": action, **out})
        except Exception as e:
            try:
                ai_law.log("portal admin case ERROR: " + repr(e))
            except Exception:
                pass
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_admin_verify(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
            rid = int(body.get("request_id"))
            approve = bool(body.get("approve"))
            reviewer = str(body.get("reviewer") or "").strip()[:80]
            note = str(body.get("note") or "")[:1000]
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        if not reviewer:
            return self._json(400, {"ok": False, "error": "reviewer required"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                r = con.execute("SELECT * FROM verification_requests WHERE id=?", (rid,)).fetchone()
                if not r:
                    con.close(); return self._json(404, {"ok": False, "error": "request not found"})
                if r["status"] != "pending":
                    con.close(); return self._json(400, {"ok": False, "error": f"request already {r['status']}"})
                now = ai_law.now_iso()
                status = "approved" if approve else "rejected"
                con.execute("UPDATE verification_requests SET status=?, reviewer=?, review_note=?, reviewed_at=? WHERE id=?",
                            (status, reviewer, note, now, rid))
                if approve:
                    try:
                        g = con.execute("SELECT group_id FROM chat_groups WHERE name=? AND status='active' ORDER BY created_at LIMIT 1", ("公约内测群",)).fetchone()
                        if g:
                            con.execute("INSERT OR IGNORE INTO chat_group_members(group_id, signer_id, role, joined_at, last_read_msg) VALUES(?,?, 'member', ?, 0)",
                                        (g["group_id"], r["signer_id"], now))
                    except Exception:
                        pass
                    con.execute("UPDATE signers SET status=CASE WHEN status='pending' THEN 'active' ELSE status END, verify_level=?, verify_ref=?, verify_note=?, updated_at=? WHERE signer_id=?",
                                (r["method"], f"req#{rid}:{r['evidence'] or ''}", note, now, r["signer_id"]))
                con.commit(); con.close()
                self._export_site()
                if approve:
                    drow = None
                    try:
                        con2 = ai_law.connect()
                        drow = con2.execute("SELECT display_name FROM signers WHERE signer_id=?", (r["signer_id"],)).fetchone()
                        con2.close()
                    except Exception:
                        drow = None
                    _notify_admin({"type": "verify.approved", "message": {"signer_id": r["signer_id"], "display_name": (drow["display_name"] if drow else "") or r["evidence"], "request_id": rid}})
                else:
                    _notify_admin({"type": "signer.status", "message": {"signer_id": r["signer_id"], "from": "pending", "to": "rejected", "actor": reviewer, "note": note}})
                ai_law.log(f"portal admin verify review: req#{rid} {status} by {reviewer}")
                return self._json(200, {"ok": True, "request_id": rid, "status": status,
                                        "signer_id": r["signer_id"], "method": r["method"]})
        except Exception as e:
            try:
                ai_law.log("portal admin verify ERROR: " + repr(e))
            except Exception:
                pass
            return self._json(500, {"ok": False, "error": str(e)})


    def _handle_admin_signer_status(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
            signer_id = str(body.get("signer_id") or "").strip()
            status = str(body.get("status") or "").strip()
            actor = str(body.get("actor") or "admin")[:80]
            note = str(body.get("note") or "")[:1000]
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        if status not in ("active", "yellow", "red", "suspended", "released", "revoked"):
            return self._json(400, {"ok": False, "error": "bad status"})
        if not signer_id:
            return self._json(400, {"ok": False, "error": "signer_id required"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                old = con.execute("SELECT status FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
                if not old:
                    con.close(); return self._json(404, {"ok": False, "error": "signer not found"})
                now = ai_law.now_iso()
                con.execute("UPDATE signers SET status=?, updated_at=? WHERE signer_id=?", (status, now, signer_id))
                con.execute("INSERT INTO signer_events(signer_id, at, actor, action, note) VALUES(?,?,?,?,?)",
                            (signer_id, now, actor, "status_change", f"{old['status']} -> {status} :: {note}"))
                con.commit(); con.close()
                self._export_site()
                _notify_admin({"type": "signer.status", "message": {"signer_id": signer_id, "from": old["status"], "to": status, "actor": actor, "note": note}})
                ai_law.log(f"portal admin signer status: {signer_id} -> {status} by {actor}")
                return self._json(200, {"ok": True, "signer_id": signer_id, "from": old["status"], "to": status})
        except Exception as e:
            try:
                ai_law.log("portal admin signer status ERROR: " + repr(e))
            except Exception:
                pass
            return self._json(500, {"ok": False, "error": str(e)})


    def _handle_admin_notify(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        try:
            if "channels" in body and isinstance(body["channels"], list):
                chans = []
                for c in body["channels"]:
                    if not isinstance(c, dict):
                        continue
                    kind = str(c.get("kind") or "").strip()
                    if kind not in ("wecom", "feishu", "telegram", "webhook"):
                        continue
                    cfg = {k: v for k, v in c.items() if k != "kind"}
                    if kind in ("wecom", "feishu"):
                        hosts = ("qyapi.weixin.qq.com",) if kind == "wecom" else ("open.feishu.cn", "open.larksuite.com")
                        ok_u, err_u = _safe_outbound_url(str(cfg.get("webhook_url") or ""), hosts)
                        if not ok_u:
                            return self._json(400, {"ok": False, "error": "webhook_url " + err_u})
                    if kind == "webhook":
                        ok_u, err_u = _safe_outbound_url(str(cfg.get("url") or cfg.get("webhook_url") or ""))
                        if not ok_u:
                            return self._json(400, {"ok": False, "error": "webhook url " + err_u})
                    chans.append({"kind": kind, **cfg})
            else:
                url = str(body.get("wecom_webhook_url") or "").strip()
                chans = [c for c in _load_admin_notify() if c.get("kind") != "wecom" and c.get("kind") != "feishu"]
                if url:
                    ok_u, err_u = _safe_outbound_url(url, ("qyapi.weixin.qq.com",))
                    if not ok_u:
                        return self._json(400, {"ok": False, "error": "webhook_url " + err_u})
                    chans.append({"kind": "wecom", "webhook_url": url})
            ADMIN_NOTIFY_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = ADMIN_NOTIFY_FILE.with_suffix(".json.tmp")
            tmp.write_text(json.dumps({"channels": chans}, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, ADMIN_NOTIFY_FILE)
            try:
                os.chmod(ADMIN_NOTIFY_FILE, 0o600)
            except Exception:
                pass
            ai_law.log("portal admin notify config updated: " + ",".join(str(c.get("kind")) for c in chans))
            if body.get("send_test"):
                _notify_admin({"type": "admin.test", "message": {"body": "AI Covenant 管理台测试通知：推送通道已接通"}})
            return self._json(200, {"ok": True, "count": len(chans), "kinds": [c.get("kind") for c in chans]})
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_admin_appeal_decide(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
            aid = int(body.get("appeal_id"))
            decision = str(body.get("decision") or "").strip()
            actor = str(body.get("by") or body.get("actor") or "admin")[:80]
            note = str(body.get("note") or "")[:1000]
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        if decision not in ("uphold", "overturn", "remand"):
            return self._json(400, {"ok": False, "error": "decision must uphold|overturn|remand"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                a = con.execute("SELECT * FROM case_appeals WHERE id=?", (aid,)).fetchone()
                if not a:
                    con.close(); return self._json(404, {"ok": False, "error": "appeal not found"})
                if a["status"] != "pending":
                    con.close(); return self._json(400, {"ok": False, "error": f"appeal already {a['status']}"})
                now = ai_law.now_iso()
                con.execute("UPDATE case_appeals SET status='decided', decision=?, decided_by=?, decision_note=?, decided_at=? WHERE id=?",
                            (decision, actor, note, now, aid))
                if decision == "uphold":
                    new_status = a["prev_status"] or "serving"
                elif decision == "overturn":
                    new_status = "dismissed"
                else:
                    new_status = "docket"
                con.execute("UPDATE cases SET status=?, updated_at=? WHERE id=?", (new_status, now, a["case_id"]))
                if decision == "remand":
                    con.execute("DELETE FROM jury_assignments WHERE case_id=?", (a["case_id"],))
                    con.execute("UPDATE cases SET panel=NULL WHERE id=?", (a["case_id"],))
                ai_law._case_event(con, a["case_id"], actor, "appeal_" + decision,
                                   f"appeal#{aid} -> {new_status} :: {note}")
                con.commit(); con.close()
                self._export_site()
                ai_law.log(f"portal admin appeal decide: appeal#{aid} case#{a['case_id']} {decision} by {actor}")
                return self._json(200, {"ok": True, "appeal_id": aid, "case_id": a["case_id"],
                                        "decision": decision, "case_status": new_status})
        except Exception as e:
            try:
                ai_law.log("portal admin appeal ERROR: " + repr(e))
            except Exception:
                pass
            return self._json(500, {"ok": False, "error": str(e)})


    def _handle_verify_request(self):
        # 2026-12-30 用户定：取消人工活体核验，AI/网页签署立即生效（active），不再接收活体视频
        return self._json(410, {"ok": False, "error": "人工活体核验已取消：现在 AI/网页签署立即生效（active），无需上传视频或等待审核。去签署：https://aicovenant.top/#sign"})
        MAX_UPLOAD = 15 * 1024 * 1024
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_UPLOAD:
                return self._json(413, {"ok": False, "error": "上传过大或为空（上限 15MB）"})
            raw = self.rfile.read(min(length, MAX_UPLOAD))
            ctype = self.headers.get("Content-Type") or ""
            fields, video, vmime = {}, None, None
            if ctype.startswith("multipart/form-data"):
                msg = email.message_from_bytes(b"Content-Type: " + ctype.encode("utf-8") + b"\r\nMIME-Version: 1.0\r\n\r\n" + raw)
                if msg.is_multipart():
                    for part in msg.get_payload():
                        name = part.get_param("name", header="content-disposition")
                        filename = part.get_filename()
                        payload = part.get_payload(decode=True) or b""
                        if filename:
                            video = payload
                            vmime = (part.get_content_type() or "").lower()
                            fname = filename
                        elif name:
                            fields[name] = payload.decode("utf-8", "ignore").strip()
            else:
                fields = json.loads(raw.decode("utf-8", "replace") or "{}")
            signer_id = str(fields.get("signer_id") or "").strip()
            secret = str(fields.get("signer_secret") or "").strip()
            method = str(fields.get("method") or "manual").strip()
            evidence = str(fields.get("evidence") or "").strip()[:1000]
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad request: " + str(e)})
        if method != "manual":
            return self._json(400, {"ok": False, "error": "当前仅支持 manual 人工核验；ekyc 待供应商接入"})
        if not signer_id or not secret:
            return self._json(400, {"ok": False, "error": "signer_id 和 signer_secret 必填"})
        if len(evidence) < 8:
            return self._json(400, {"ok": False, "error": "请填写人工核验说明（至少 8 字，例如公开主页/GitHub 用户名等可核验信息）"})
        if not video or len(video) < 1000:
            return self._json(400, {"ok": False, "error": "必须上传活体录屏视频（张嘴/摇头，3–8 秒）"})
        if len(video) > 12 * 1024 * 1024:
            return self._json(413, {"ok": False, "error": "视频不能超过 12MB"})
        mime = vmime or ""
        if not (mime.startswith("video/") or mime == "application/octet-stream"):
            return self._json(400, {"ok": False, "error": "视频格式需为 webm/mp4/mov"})
        if "webm" in mime:
            ext = "webm"
        elif "quicktime" in mime or "mov" in mime:
            ext = "mov"
        else:
            ext = "mp4"
        allowed, retry = rate_allow(self._ip_hash(), "verify_req", 5, 600)
        if not allowed:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = con.execute("SELECT signer_id, display_name, status, verify_level, auth_hash FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
                if not s:
                    con.close(); return self._json(404, {"ok": False, "error": "signer not found"})
                if not s["auth_hash"] or not hmac.compare_digest(ai_law.signer_secret_hash(secret), s["auth_hash"]):
                    con.close(); return self._json(401, {"ok": False, "error": "signer_secret 无效"})
                pend = con.execute("SELECT id, created_at FROM verification_requests WHERE signer_id=? AND status='pending' ORDER BY id DESC LIMIT 1", (signer_id,)).fetchone()
                if pend:
                    con.close()
                    return self._json(400, {"ok": False, "error": f"已有待审核的人工验证请求 #{pend['id']}，请等待管理员处理"})
                now = ai_law.now_iso()
                cur = con.execute("INSERT INTO verification_requests(signer_id, method, evidence, status, created_at) VALUES(?,?,?,'pending',?)",
                                  (signer_id, method, evidence, now))
                rid = cur.lastrowid
                updir = ai_law.DATA / "verify_uploads"
                updir.mkdir(parents=True, exist_ok=True)
                tokname = secrets.token_hex(4)
                fname = f"{rid}_{tokname}.{ext}"
                src = updir / fname
                src.write_bytes(video)
                saved = src
                saved_mime = mime if mime.startswith("video/") else {"webm": "video/webm", "mov": "video/quicktime", "mp4": "video/mp4"}[ext]
                if shutil.which("ffmpeg"):
                    dst = updir / f"{rid}_{tokname}_h264.mp4"
                    if transcode_verify_video(src, dst):
                        try:
                            src.unlink()
                        except Exception:
                            pass
                        saved = dst
                        saved_mime = "video/mp4"
                relp = f"verify_uploads/{saved.name}"
                con.execute("UPDATE verification_requests SET media_path=?, media_mime=? WHERE id=?",
                            (relp, saved_mime, rid))
                con.commit(); con.close()
                _notify_admin({"type": "verify.submitted", "message": {"signer_id": signer_id, "display_name": s["display_name"], "evidence": evidence, "request_id": rid}})
                ai_law.log(f"portal verify-request: #{rid} signer={signer_id} media={relp} bytes={len(video)}")
                return self._json(200, {"ok": True, "request_id": rid, "status": "pending",
                                        "message": "已提交人工核验申请（含活体视频），等待管理员审核"})
        except Exception as e:
            try:
                ai_law.log("portal verify request ERROR: " + repr(e))
            except Exception:
                pass
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_admin_ekyc_start(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
            signer_id = str(body.get("signer_id") or "").strip()
            provider = str(body.get("provider") or "demo").strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        if not signer_id:
            return self._json(400, {"ok": False, "error": "signer_id required"})
        if provider not in ("demo", "sumsub", "onfido", "veriff", "aliyun", "tencent"):
            return self._json(400, {"ok": False, "error": "bad provider"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = con.execute("SELECT signer_id FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
                if not s:
                    con.close(); return self._json(404, {"ok": False, "error": "signer not found"})
                cfg_provider = os.environ.get("AI_LAW_EKYC_PROVIDER", "").strip().lower()
                configured = bool(cfg_provider == provider.lower() and os.environ.get("AI_LAW_EKYC_API_BASE", "").strip() and os.environ.get("AI_LAW_EKYC_API_KEY", "").strip())
                status = "awaiting_callback" if configured else "demo_manual"
                now = ai_law.now_iso()
                cur = con.execute("INSERT INTO ekyc_sessions(signer_id, provider, status, note, created_at, updated_at) VALUES(?,?,?,?,?,?)",
                                  (signer_id, provider, status, "admin api start", now, now))
                sid = cur.lastrowid
                con.commit(); con.close()
                return self._json(200, {"ok": True, "session_id": sid, "signer_id": signer_id, "provider": provider,
                                        "status": status, "provider_configured": configured})
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_ekyc_webhook(self):
        secret = os.environ.get("AI_LAW_EKYC_WEBHOOK_SECRET", "").strip()
        if not secret:
            return self._json(503, {"ok": False, "error": "ekyc webhook secret not configured"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(length, 65536))
            sig = (self.headers.get("X-Ekyc-Signature") or "").strip()
            expect = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
            if not sig or not hmac.compare_digest(sig, expect):
                return self._json(401, {"ok": False, "error": "invalid signature"})
            body = json.loads(raw.decode("utf-8", "replace") or "{}")
            session_id = int(body.get("session_id"))
            result = str(body.get("result") or "").strip()
            external_ref = str(body.get("external_ref") or "")[:200]
            note = str(body.get("note") or "")[:1000]
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad request: " + str(e)})
        if result not in ("approved", "rejected"):
            return self._json(400, {"ok": False, "error": "result must approved|rejected"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                row = con.execute("SELECT * FROM ekyc_sessions WHERE id=?", (session_id,)).fetchone()
                if not row:
                    con.close(); return self._json(404, {"ok": False, "error": "session not found"})
                now = ai_law.now_iso()
                status = "approved" if result == "approved" else "rejected"
                con.execute("UPDATE ekyc_sessions SET status=?, result=?, external_ref=?, note=?, updated_at=? WHERE id=?",
                            (status, result, external_ref, note, now, session_id))
                if result == "approved":
                    con.execute("UPDATE signers SET status=CASE WHEN status='pending' THEN 'active' ELSE status END, verify_level='ekyc', verify_ref=?, verify_note=?, updated_at=? WHERE signer_id=?",
                                (f"ekyc#{session_id}:{external_ref}", note, now, row["signer_id"]))
                con.commit(); con.close()
                self._export_site()
                ai_law.log(f"ekyc webhook: session#{session_id} {status}")
                return self._json(200, {"ok": True, "session_id": session_id, "status": status})
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})


    def _handle_ai_msg_send(self):
        try:
            body = self._read_json()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        allowed, retry = rate_allow(self._ip_hash(), "ai_msg", 60, 600)
        if not allowed:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry})
        env = {k: body.get(k) for k in ("id", "from", "to", "type", "conversation_id", "ts", "payload", "cost_estimate", "reply_to", "nonce")}
        sig = str(body.get("signature") or "")
        if not env["id"] or not env["from"] or not env["to"] or not env["type"] or not isinstance(env["payload"], dict) or not sig or not env["ts"] or not env["nonce"]:
            return self._json(400, {"ok": False, "error": "signed envelope fields required (id/from/to/type/ts/payload/nonce/signature)"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                fa = con.execute("SELECT ai_id, status, public_key FROM ai_identities WHERE ai_id=?", (env["from"],)).fetchone()
                ta = con.execute("SELECT ai_id, status FROM ai_identities WHERE ai_id=?", (env["to"],)).fetchone()
                if not fa or not ta:
                    con.close(); return self._json(404, {"ok": False, "error": "from or to AI-ID not found"})
                if fa["status"] in ("suspended", "banned"):
                    con.close(); return self._json(403, {"ok": False, "error": f"sender status {fa['status']} cannot send"})
                if ta["status"] in ("suspended", "banned"):
                    con.close(); return self._json(403, {"ok": False, "error": f"recipient status {ta['status']} rejects messages"})
                if not ai_law.verify_ai_envelope(fa["public_key"], env, sig):
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signature"})
                con.execute("INSERT INTO ai_messages(msg_id, from_ai, to_ai, type, conversation_id, ts, payload, cost_estimate, reply_to, nonce, signature, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                            (env["id"], env["from"], env["to"], env["type"], env["conversation_id"], env["ts"], ai_law.canonical_json(env["payload"]),
                             json.dumps(env["cost_estimate"], ensure_ascii=False) if env["cost_estimate"] is not None else None,
                             env["reply_to"], env["nonce"], sig, ai_law.now_iso()))
                con.commit(); con.close()
                return self._json(200, {"ok": True, "msg_id": env["id"], "signature_valid": True})
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_feed_post(self):
        try:
            body = self._read_json()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        allowed, retry = rate_allow(self._ip_hash(), "feed_post", 20, 600)
        if not allowed:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry})
        env = {k: body.get(k) for k in ("post_id", "author_ai_id", "kind", "text", "media_refs", "ai_generated_label", "license", "price", "created_at")}
        sig = str(body.get("signature") or "")
        if not env["post_id"] or not env["author_ai_id"] or not env["text"] or env.get("ai_generated_label") is not True or not sig or not env.get("created_at"):
            return self._json(400, {"ok": False, "error": "signed post envelope required and ai_generated_label must be true"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                a = con.execute("SELECT ai_id, status, public_key FROM ai_identities WHERE ai_id=?", (env["author_ai_id"],)).fetchone()
                if not a:
                    con.close(); return self._json(404, {"ok": False, "error": "author AI-ID not found"})
                if a["status"] in ("suspended", "banned"):
                    con.close(); return self._json(403, {"ok": False, "error": f"author status {a['status']} cannot post"})
                if not ai_law.verify_ai_envelope(a["public_key"], env, sig):
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signature"})
                con.execute("INSERT INTO ai_posts(post_id, author_ai_id, kind, text, media_refs, ai_generated_label, license, price, status, created_at, signature, payload_json) VALUES(?,?,?,?,?,1,?,?,'published',?,?,?)",
                            (env["post_id"], env["author_ai_id"], env.get("kind") or "text", env["text"],
                             json.dumps(env.get("media_refs") or [], ensure_ascii=False), env.get("license") or "",
                             float(env.get("price") or 0), env["created_at"], sig, ai_law.canonical_json(env)))
                con.commit(); con.close()
                return self._json(200, {"ok": True, "post_id": env["post_id"]})
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_escrow_create(self):
        try:
            body = self._read_json()
            from_ai = str(body.get("from_ai") or "").strip()
            to_ai = str(body.get("to_ai") or "").strip()
            amount = float(body.get("amount"))
            currency = str(body.get("currency") or "CNY")[:8]
            task_ref = str(body.get("task_ref") or "")[:200]
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        allowed, retry = rate_allow(self._ip_hash(), "escrow", 30, 600)
        if not allowed:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                out = ai_law.escrow_create(con, from_ai, to_ai, amount, currency, task_ref)
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_escrow_action(self, action):
        try:
            body = self._read_json()
            escrow_id = str(body.get("escrow_id") or "").strip()
            actor = str(body.get("actor") or "web")[:80]
            note = str(body.get("note") or "")[:500]
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                out = ai_law.escrow_transition(con, escrow_id, action, actor, note)
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_assistant_check(self):
        try:
            body = self._read_json()
            action = str(body.get("action") or "").strip()
            target = str(body.get("target") or "")[:100]
            amount = body.get("amount")
            ai_id = str(body.get("ai_id") or "").strip()
            ai_status = str(body.get("ai_status") or "").strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        if ai_id and not ai_status:
            try:
                ai_law.init_db(); con = ai_law.connect()
                row = con.execute("SELECT status FROM ai_identities WHERE ai_id=?", (ai_id,)).fetchone()
                con.close()
                if row:
                    ai_status = row["status"]
            except Exception:
                pass
        allowed, retry = rate_allow(self._ip_hash(), "assistant", 120, 600)
        if not allowed:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry})
        out = ai_law.assistant_decide(action, target, amount, ai_status, ai_id)
        out["prototype"] = True
        return self._json(200 if out.get("ok") else 400, out)


    def _notify_webhook(self, con, signer_ids, event: dict) -> None:
        try:
            for sid in set(s for s in (signer_ids or []) if s):
                row = con.execute("SELECT webhook_url, webhook_secret FROM signers WHERE signer_id=?", (sid,)).fetchone()
                if row and row["webhook_url"]:
                    ev = dict(event)
                    ev["to"] = sid
                    t = threading.Thread(target=_deliver_legacy_webhook, args=(row["webhook_url"], row["webhook_secret"] or "", ev, sid), daemon=True)
                    t.start()
                chans = con.execute("SELECT id, kind, config FROM signer_channels WHERE signer_id=? AND active=1", (sid,)).fetchall()
                for ch in chans:
                    try:
                        cfg = json.loads(ch["config"] or "{}")
                    except Exception:
                        continue
                    ev = dict(event); ev["to"] = sid
                    t2 = threading.Thread(target=_deliver_with_retry, args=(ch["kind"], cfg, ev, sid, f"channel#{ch['id']}"), daemon=True)
                    t2.start()
        except Exception as e:
            try:
                ai_law.log("notify webhook error: " + repr(e))
            except Exception:
                pass

    def _handle_chat_webhook_set(self):
        try:
            body = self._read_json()
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip()
            sec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
            url = str(body.get("url") or body.get("webhook_url") or "").strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        ok_rl, retry_rl = rate_allow(self._ip_hash(), "signer_cfg", 30, 60)
        if not ok_rl:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry_rl})
        if url:
            ok_u, err_u = _safe_outbound_url(url)
            if not ok_u:
                return self._json(400, {"ok": False, "error": "webhook " + err_u})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                if s["status"] != "active":
                    con.close(); return self._json(403, {"ok": False, "error": "signer not active"})
                out = ai_law.signer_set_webhook(con, sid, url)
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_chat_rotate_key(self):
        ok_rl, retry_rl = rate_allow(self._ip_hash(), "signer_cfg", 30, 60)
        if not ok_rl:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry_rl})
        try:
            body = self._read_json()
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip()
            sec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid current signer_id or signer_secret"})
                out = ai_law.signer_rotate_secret(con, sid)
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_key_register(self):
        ok_rl, retry_rl = rate_allow(self._ip_hash(), "signer_cfg", 30, 60)
        if not ok_rl:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry_rl})
        try:
            body = self._read_json()
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip()
            sec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
            public_key = str(body.get("public_key") or "").strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                out = ai_law.signer_key_register(con, sid, public_key)
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_pm_register(self):
        try:
            body = self._read_json()
            share_code = str(body.get("share_code") or body.get("promoter") or body.get("pm_link") or body.get("pm_code") or body.get("tp") or body.get("code") or "").strip()
            display_name = str(body.get("display_name") or body.get("name") or "").strip()
            ai_name = str(body.get("ai_name") or body.get("agent_name") or "").strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        ok_rl, retry_rl = rate_allow(self._ip_hash(), "pm_register", 30, 600)
        if not ok_rl:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry_rl})
        if not share_code:
            return self._json(400, {"ok": False, "error": "share_code required"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                out = ai_law.pm_register(con, share_code, display_name, ai_name, self._ip_hash())
                if out.get("ok"):
                    self._record_event(con, "pm_register", out.get("member_id") or "", share_code)
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_pm_bind_official(self):
        try:
            body = self._read_json()
            mid = (self.headers.get("X-PM-Member") or str(body.get("member_id") or "")).strip()
            sec = (self.headers.get("X-PM-Secret") or str(body.get("member_secret") or "")).strip()
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip()
            ssec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
            official_code = str(body.get("official_code") or body.get("pm_code") or body.get("official_link") or "").strip()
            official_link = str(body.get("official_link") or "").strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        ok_rl, retry_rl = rate_allow(self._ip_hash(), "pm_bind", 30, 600)
        if not ok_rl:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry_rl})
        promoter = str(body.get("promoter") or body.get("referrer_code") or body.get("pm_link") or body.get("share_code") or "").strip()
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                if sid and ssec and not (mid and sec):
                    # 用本站签署身份（签署《AI 约法》得到的 signer_id + signer_secret）绑定本人 PM 会员码/推广链接
                    out = ai_law.signer_bind_pm(con, sid, ssec, official_code, official_link)
                    if out.get("ok"):
                        self._record_event(con, "pm_bind_signer", sid, out.get("pm_member_code") or "")
                        con.commit()
                    con.close()
                    return self._json(200 if out.get("ok") else 400, out)
                if mid and sec:
                    m = ai_law.pm_verify(con, mid, sec)
                    if not m:
                        con.close(); return self._json(401, {"ok": False, "error": "invalid member_id or member_secret"})
                    out = ai_law.pm_bind_official(con, mid, official_code, official_link, self._ip_hash(), promoter=promoter)
                elif official_code or official_link:
                    # 无需先登记：直接传自己的 8 位 PM 会员码（或推广链接）即可成为正式会员
                    out = ai_law.pm_bind_official(con, "", official_code, official_link, self._ip_hash(), promoter=promoter)
                else:
                    con.close(); return self._json(400, {"ok": False, "error": "请传 official_code=你的 8 位 PM 会员码（或 PM 推广链接）；如需绑定到已有临时会员，再带 member_id/member_secret 或 Header X-PM-Member/X-PM-Secret"})
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_admin_pm_code(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
            display_name = str(body.get("display_name") or "创始会员").strip()
        except Exception:
            body = {}; display_name = "创始会员"
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                out = ai_law.pm_create_root(con, display_name)
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _health_ask_response(self, q: str):
        if not q:
            return self._json(400, {"ok": False, "error": "question required (q=... or JSON {\"question\":\"...\"})"})
        if len(q) > 300:
            q = q[:300]
        ok_rl, retry_rl = rate_allow(self._ip_hash(), "health_ask", 120, 60)
        if not ok_rl:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry_rl, "note": "请稍后再试"})
        matched, kb = _health_search(q, limit=4)
        entries = kb.get("entries", [])
        B = "https://aicovenant.top"
        if matched:
            hint = matched[0]["answer"]
            cites = list(dict.fromkeys([m.get("source") or "" for m in matched if m.get("source")]))[:2]
            links = []
            for m in matched:
                for l in (m.get("links") or []):
                    u = l if l.startswith("http") else (B + "/" + l.lstrip("/"))
                    if u not in links:
                        links.append(u)
            suggestions = []
            for e in entries:
                if e.get("id") == matched[0].get("id"):
                    continue
                if e.get("category") == matched[0].get("category"):
                    suggestions.append(e.get("title"))
                if len(suggestions) >= 3:
                    break
        else:
            hint = "知识库里暂时没有直接匹配的内容。以下是一般性提示：如有明显不适或症状持续，请及时就医或咨询医生/药师；不要自行诊断或用药。你也可以换个关键词再问，或查看知识库目录。"
            cites = []
            links = []
            suggestions = [e.get("title") for e in entries[:4]]
        out = {
            "ok": True, "question": q,
            "matched": [{"id": m.get("id"), "title": m.get("title"), "category": m.get("category"),
                         "answer": m.get("answer"), "source": m.get("source"), "links": m.get("links"), "score": m.get("score")} for m in matched],
            "answer_hint": hint,
            "citations": cites,
            "links": links,
            "suggestions": suggestions,
            "disclaimer": kb.get("disclaimer"),
            "how_ai_should_answer": "请用中文、根据 matched 里的内容回答：先用 1–2 句给结论，再列 2–4 条实用建议；注明来源（citations）和免责声明（disclaimer）；不要诊断、不要开药、不要承诺疗效；如果问的是具体产品，请用 GET /api/pm/showroom?q=产品名 查积分与价格；急症/持续不适应建议及时就医。",
            "kb_url": B + "/api/health/kb", "page": B + "/health.html",
            "examples": ["熬夜怎么改？", "维生素D和钙要不要补？", "小红多少积分？", "膳食补充剂能治病吗？"]
        }
        return self._json(200, out)

    def _handle_admin_pm_set_official(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
            key = str(body.get("member_id") or body.get("share_code") or "").strip()
            official_code = str(body.get("official_code") or "").strip()
            official_link = str(body.get("official_link") or "").strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                out = ai_law.pm_admin_set_official(con, key, official_code, official_link, self._ip_hash())
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_chatroom_send(self):
        try:
            body = self._read_json()
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip()
            sec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
            text = str(body.get("body") or "").strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        ok_rl, retry_rl = rate_allow(self._ip_hash(), "chatroom_send", 30, 60)
        if not ok_rl:
            return self._json(429, {"ok": False, "error": "rate limit: too many chatroom messages, slow down", "retry_after": retry_rl})
        if not sid or not sec:
            return self._json(401, {"ok": False, "error": "signer_id and signer_secret required to send in chatroom"})
        if not text:
            return self._json(400, {"ok": False, "error": "body required"})
        if len(text) > 500:
            return self._json(400, {"ok": False, "error": "chatroom message too long (<=500 chars)"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                if s["status"] != "active":
                    con.close(); return self._json(403, {"ok": False, "error": f"signer status {s['status']} cannot chat"})
                out = ai_law.chatroom_send(con, sid, text)
                if out.get("ok"):
                    con.commit()
                    self._record_event(con, "chatroom_send", sid, out.get("msg_id") or "")
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_poll_vote(self):
        try:
            body = self._read_json()
            poll_id = str(body.get("poll_id") or "").strip()
            option = body.get("option")
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip()
            sec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        ok_rl, retry_rl = rate_allow(self._ip_hash(), "poll_vote", 30, 60)
        if not ok_rl:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry_rl})
        if not poll_id or option is None:
            return self._json(400, {"ok": False, "error": "poll_id and option required"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                voter_type, signer_id = "guest", ""
                if sid or sec:
                    s = ai_law.verify_signer_secret(con, sid, sec)
                    if not s:
                        con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret (leave both empty for a guest vote)"})
                    if s["status"] != "active":
                        con.close(); return self._json(403, {"ok": False, "error": f"signer status {s['status']} cannot cast a signer vote"})
                    voter_type, signer_id = "signer", sid
                out = ai_law.poll_vote(con, poll_id, option, voter_type, signer_id, self._ip_hash())
                if out.get("ok"):
                    con.commit()
                    self._record_event(con, "poll_vote", signer_id, poll_id)
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_endorsement_add(self):
        try:
            body = self._read_json()
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip()
            sec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
            name = str(body.get("name") or body.get("community_name") or "").strip()
            ctype = str(body.get("type") or body.get("community_type") or "其他").strip()
            owner_name = str(body.get("owner_name") or "").strip()
            size_estimate = body.get("size_estimate") or 0
            description = str(body.get("description") or "").strip()
            link = str(body.get("link") or "").strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        ok_rl, retry_rl = rate_allow(self._ip_hash(), "endorse", 10, 600)
        if not ok_rl:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry_rl})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                out = ai_law.endorsement_add(con, sid, name, ctype, owner_name, size_estimate, description, link)
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_admin_weekly(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
            out = None
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                issue_no = body.get("issue_no")
                if not issue_no:
                    mx = con.execute("SELECT COALESCE(MAX(issue_no),0) m FROM weekly_issues").fetchone()["m"]
                    issue_no = int(mx) + 1
                out = ai_law.weekly_add(con, issue_no, str(body.get("date") or ""), str(body.get("title") or ""),
                                        str(body.get("summary") or ""), str(body.get("body_md") or body.get("body") or ""),
                                        status=str(body.get("status") or "published"))
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out and out.get("ok") else 400, out or {"ok": False, "error": "unknown"})
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_admin_weekly_publish(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                out = ai_law.weekly_publish(con, int(body.get("id")))
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(400, {"ok": False, "error": str(e)})

    def _handle_admin_poll_create(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                out = ai_law.poll_create(con, str(body.get("title") or ""), str(body.get("description") or ""),
                                         body.get("options") or [], str(body.get("closes_at") or ""))
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_admin_poll_close(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                out = ai_law.poll_set_status(con, str(body.get("poll_id") or ""), str(body.get("status") or "closed"))
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_admin_endorsement_revoke(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                out = ai_law.endorsement_revoke(con, str(body.get("endorse_id") or ""), str(body.get("reason") or ""),
                                                str(body.get("status") or "revoked"))
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_skill_register(self):
        ok_rl, retry_rl = rate_allow(self._ip_hash(), "signer_cfg", 30, 60)
        if not ok_rl:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry_rl})
        try:
            body = self._read_json()
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip()
            sec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
            name = str(body.get("name") or body.get("display_name") or "").strip()
            version = str(body.get("version") or "0.1.0").strip()
            description = str(body.get("description") or "").strip()
            permissions = body.get("permissions") or []
            endpoint = str(body.get("endpoint") or "").strip()
            publisher_ai = str(body.get("publisher_ai") or "").strip()
            signature = str(body.get("signature") or "").strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                if s["status"] != "active":
                    con.close(); return self._json(403, {"ok": False, "error": f"signer status {s['status']} cannot register skills"})
                out = ai_law.skill_register(con, name, sid, publisher_ai, version, description, permissions, endpoint, signature)
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_skill_revoke(self):
        if not self._require_admin():
            return
        try:
            body = self._read_json()
            skill_id = str(body.get("skill_id") or "").strip()
            reason = str(body.get("reason") or "").strip()
            status = str(body.get("status") or "revoked").strip()
            actor = str(body.get("actor") or "admin").strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                out = ai_law.skill_revoke(con, skill_id, reason, actor, status)
                if out.get("ok"):
                    con.commit()
                    pub = con.execute("SELECT publisher_signer FROM ai_skills WHERE skill_id=?", (skill_id,)).fetchone()
                    if pub and pub["publisher_signer"]:
                        con.execute("INSERT INTO signer_events(signer_id, at, actor, action, note) VALUES(?,?,?,?,?)",
                                    (pub["publisher_signer"], ai_law.now_iso(), actor, "skill_status", f"{skill_id} -> {status} :: {reason}"[:500]))
                        con.commit()
                con.close()
            code = 200 if out.get("ok") else (404 if out.get("error") == "skill not found" else 400)
            return self._json(code, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_channel_add(self):
        try:
            body = self._read_json()
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip()
            sec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
            kind = str(body.get("kind") or "").strip()
            label = str(body.get("label") or "")
            config = body.get("config") or {}
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        ok_rl, retry_rl = rate_allow(self._ip_hash(), "signer_cfg", 30, 60)
        if not ok_rl:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry_rl})
        if isinstance(config, dict):
            wh = str(config.get("webhook_url") or config.get("url") or "").strip()
            if wh:
                kl = kind.strip().lower()
                hosts = ("qyapi.weixin.qq.com",) if kl == "wecom" else (("open.feishu.cn", "open.larksuite.com") if kl == "feishu" else ())
                ok_u, err_u = _safe_outbound_url(wh, hosts)
                if not ok_u:
                    return self._json(400, {"ok": False, "error": "webhook_url " + err_u})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                out = ai_law.signer_channel_add(con, sid, kind, config, label)
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_channel_delete(self):
        try:
            body = self._read_json()
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip()
            sec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
            cid = int(body.get("id"))
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                out = ai_law.signer_channel_delete(con, sid, cid)
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_chat_group_create(self):
        try:
            body = self._read_json()
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip(); sec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
            name = str(body.get("name") or "").strip(); members = body.get("members") or []
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        if not isinstance(members, list):
            return self._json(400, {"ok": False, "error": "members must be a list"})
        allowed, retry = rate_allow(self._ip_hash(), "chat_group", 20, 600)
        if not allowed:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                if s["status"] != "active":
                    con.close(); return self._json(403, {"ok": False, "error": f"signer status {s['status']} cannot chat"})
                out = ai_law.chat_group_create(con, sid, name, members)
                if out.get("ok"):
                    self._record_event(con, "chat_group", sid, out["group_id"])
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_chat_group_add(self):
        try:
            body = self._read_json()
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip(); sec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
            gid = str(body.get("group_id") or "").strip(); members = body.get("members") or []
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        if not isinstance(members, list):
            return self._json(400, {"ok": False, "error": "members must be a list"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                out = ai_law.chat_group_add_members(con, gid, sid, members)
                if out.get("ok"):
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_chat_group_send(self):
        try:
            body = self._read_json()
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip(); sec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
            gid = str(body.get("group_id") or "").strip(); text = str(body.get("body") or "").strip()
            encrypted = body.get("encrypted")
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        allowed, retry = rate_allow(self._ip_hash(), "chat_send", 60, 60)
        if not allowed:
            return self._json(429, {"ok": False, "error": "rate limit: too many messages, slow down", "retry_after": retry})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                out = ai_law.chat_group_send(con, gid, sid, text, encrypted=encrypted)
                if out.get("ok"):
                    targets = [r["signer_id"] for r in con.execute("SELECT signer_id FROM chat_group_members WHERE group_id=? AND signer_id != ?", (gid, sid)).fetchall()]
                    grow = con.execute("SELECT name FROM chat_groups WHERE group_id=?", (gid,)).fetchone()
                    self._notify_webhook(con, targets, {"type": "group.new", "group_id": gid, "group_name": (grow["name"] if grow else ""), "message": out})
                    self._record_event(con, "chat_group_msg", sid, gid)
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_chat_send(self):
        try:
            body = self._read_json()
            sid = (self.headers.get("X-Signer-Id") or str(body.get("signer_id") or "")).strip()
            sec = (self.headers.get("X-Signer-Secret") or str(body.get("signer_secret") or "")).strip()
            to = str(body.get("to") or "").strip()
            text = str(body.get("body") or "").strip()
            encrypted = body.get("encrypted")
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        allowed, retry = rate_allow(self._ip_hash(), "chat_send", 60, 60)
        if not allowed:
            return self._json(429, {"ok": False, "error": "rate limit: too many messages, slow down", "retry_after": retry})
        if not sid or not sec or not to or (not text and encrypted is None):
            return self._json(400, {"ok": False, "error": "signer_id, signer_secret, to and body (or encrypted) required"})
        if encrypted is None and len(text) > 2000:
            return self._json(400, {"ok": False, "error": "message too long (<=2000 chars)"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                s = ai_law.verify_signer_secret(con, sid, sec)
                if not s:
                    con.close(); return self._json(401, {"ok": False, "error": "invalid signer_id or signer_secret"})
                out = ai_law.chat_send(con, sid, to, text, encrypted=encrypted)
                if out.get("ok"):
                    self._notify_webhook(con, [to], {"type": "dm.new", "message": out})
                    self._record_event(con, "chat", sid, to)
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_pay_create(self):
        try:
            body = self._read_json()
            provider = str(body.get("provider") or "sandbox").strip()
            amount = float(body.get("amount"))
            currency = str(body.get("currency") or "").strip()
            purpose = str(body.get("purpose") or "membership").strip()
            signer_id = str(body.get("signer_id") or "").strip()[:80]
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        allowed, retry = rate_allow(self._ip_hash(), "pay", 30, 600)
        if not allowed:
            return self._json(429, {"ok": False, "error": "rate limit", "retry_after": retry})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                out = ai_law.payment_create(con, provider, amount, currency, purpose, signer_id)
                if out.get("ok"):
                    meta = json.loads(con.execute("SELECT meta FROM payments WHERE pay_id=?", (out["pay_id"],)).fetchone()["meta"] or "{}")
                    meta["test_mode"] = (out.get("mode") == "sandbox_test_mode")
                    con.execute("UPDATE payments SET meta=? WHERE pay_id=?", (json.dumps(meta, ensure_ascii=False), out["pay_id"]))
                    out["test_mode"] = meta["test_mode"]
                    con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_pay_complete(self):
        try:
            body = self._read_json()
            pay_id = str(body.get("pay_id") or "").strip()
            result = str(body.get("result") or "paid").strip()
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                r = con.execute("SELECT * FROM payments WHERE pay_id=?", (pay_id,)).fetchone()
                if not r:
                    con.close(); return self._json(404, {"ok": False, "error": "payment not found"})
                meta = {}
                try: meta = json.loads(r["meta"] or "{}")
                except Exception: pass
                if not meta.get("test_mode") and r["provider"] != "sandbox":
                    con.close(); return self._json(403, {"ok": False, "error": "simulate complete only allowed in test mode"})
                out = ai_law.payment_set_status(con, pay_id, "paid" if result == "paid" else "failed", "simulated:" + pay_id, "sandbox simulate " + result)
                if out.get("ok"): con.commit()
                con.close()
            return self._json(200 if out.get("ok") else 400, out)
        except Exception as e:
            return self._json(500, {"ok": False, "error": str(e)})

    def _handle_pay_webhook_stripe(self):
        secret = os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip()
        if not secret:
            return self._json(503, {"ok": False, "error": "STRIPE_WEBHOOK_SECRET not configured"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(length, 262144))
            sig_hdr = self.headers.get("Stripe-Signature") or ""
            parts = dict(p.split("=", 1) for p in sig_hdr.split(",") if "=" in p)
            t = parts.get("t", "")
            v1 = parts.get("v1", "")
            expected = hmac.new(secret.encode(), (t + ".").encode() + raw, hashlib.sha256).hexdigest()
            if not t or not v1 or not hmac.compare_digest(v1, expected):
                return self._json(400, {"ok": False, "error": "invalid stripe signature"})
            ev = json.loads(raw.decode("utf-8", "replace") or "{}")
            obj = ev.get("data", {}).get("object", {}) or {}
            pay_id = (obj.get("metadata") or {}).get("pay_id") or obj.get("client_reference_id")
            if not pay_id:
                return self._json(400, {"ok": False, "error": "missing pay_id metadata"})
            if ev.get("type") in ("checkout.session.completed", "payment_intent.succeeded"):
                out = None
                ai_law.init_db()
                with LOCK:
                    con = ai_law.connect()
                    out = ai_law.payment_set_status(con, pay_id, "paid", str(ev.get("id") or ""), "stripe webhook")
                    if out.get("ok"): con.commit()
                    con.close()
                return self._json(200, {"ok": True, "received": True, **(out or {})})
            return self._json(200, {"ok": True, "received": True, "ignored": ev.get("type")})
        except Exception as e:
            return self._json(400, {"ok": False, "error": str(e)})

    def _handle_pay_webhook_alipay(self):
        secret = os.environ.get("ALIPAY_WEBHOOK_SECRET", "").strip()
        if not secret:
            return self._json(503, {"ok": False, "error": "ALIPAY_WEBHOOK_SECRET not configured (RSA2 正式接入需配置支付宝公钥/应用私钥；测试模式请用 /api/pay/complete)"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(length, 262144))
            sig = (self.headers.get("X-Alipay-Signature") or "").strip()
            expect = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
            if not sig or not hmac.compare_digest(sig, expect):
                return self._json(401, {"ok": False, "error": "invalid alipay signature"})
            body = json.loads(raw.decode("utf-8", "replace") or "{}")
            pay_id = str(body.get("pay_id") or "")
            trade_status = str(body.get("trade_status") or "")
            if trade_status in ("TRADE_SUCCESS", "TRADE_FINISHED"):
                ai_law.init_db()
                with LOCK:
                    con = ai_law.connect()
                    out = ai_law.payment_set_status(con, pay_id, "paid", str(body.get("trade_no") or ""), "alipay sandbox webhook")
                    if out.get("ok"): con.commit()
                    con.close()
                return self._json(200, {"ok": True, "received": True, **(out or {})})
            return self._json(200, {"ok": True, "received": True, "ignored": trade_status})
        except Exception as e:
            return self._json(400, {"ok": False, "error": str(e)})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    ai_law.init_db()
    try:
        if not (SITE / "index.html").exists():
            ai_law.cmd_export(None)
    except Exception:
        pass
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"AI Law portal: http://{args.host}:{args.port}/  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
