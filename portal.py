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
import hashlib
import json
import secrets
import sqlite3
import sys
import threading
import urllib.parse
from datetime import date as _date, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import ai_law  # noqa: E402

SITE = BASE / "site"
LOCK = threading.Lock()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(SITE), **kwargs)

    def log_message(self, fmt, *args):
        try:
            ai_law.log("portal " + (fmt % args))
        except Exception:
            pass

    def _json(self, code: int, obj: dict):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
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
        return super().do_GET()

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/vote":
            return self._handle_vote()
        if path == "/api/case":
            return self._handle_case()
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
        if not agree:
            return self._json(400, {"ok": False, "error": "必须先勾选同意公约"})
        if not display_name or len(display_name) > 40:
            return self._json(400, {"ok": False, "error": "显示名必须为 1–40 个字符"})
        if not real_id or len(real_id) > 80:
            return self._json(400, {"ok": False, "error": "实名标识必须为 1–80 个字符（演示用，请勿填真实证件号）"})

        with LOCK:
            try:
                ai_law.init_db()
                signer_id = "S-" + ai_law.sha256_hex(ai_law.get_salt() + ":" + real_id)[:12]
                con = ai_law.connect()
                row = con.execute("SELECT signer_id, status FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
                if row:
                    con.close()
                    return self._json(200, {"ok": True, "already": True, "signer_id": signer_id,
                                            "message": "already signed", "status": row["status"]})
                today = _date.today().isoformat()
                now = ai_law.now_iso()
                # 反女巫：同 IP 哈希 10 分钟内新签超限则拒绝
                ip = self.client_address[0] if self.client_address else ""
                ip_hash = ai_law.sha256_hex(ai_law.get_salt() + ":ip:" + ip)[:24]
                recent = con.execute(
                    "SELECT COUNT(*) c FROM signup_events WHERE ip_hash=? AND created_at >= datetime('now','localtime','-10 minutes')",
                    (ip_hash,)).fetchone()["c"]
                if recent >= 10:
                    con.close()
                    return self._json(429, {"ok": False, "error": "rate limit: too many signups from this network, try later"})
                con.execute(
                    "INSERT INTO signers(signer_id, display_name, status, verified_at, signed_convention_at, pcp_units, created_at, updated_at) "
                    "VALUES(?,?,?,?,?,0,?,?)",
                    (signer_id, display_name, "active", today, today, now, now),
                )
                con.execute("INSERT INTO signup_events(signer_id, created_at, ip_hash, user_agent, source) VALUES(?,?,?,?,?)",
                            (signer_id, now, ip_hash, str(self.headers.get("User-Agent") or "")[:200], "portal"))
                con.commit()
                con.close()
                # 重新导出静态页（内嵌最新数据）
                try:
                    ai_law.cmd_export(None)
                except Exception as e:
                    ai_law.log("export after sign failed: " + repr(e))
                ai_law.log(f"portal sign OK: {signer_id} ({display_name})")
                return self._json(200, {"ok": True, "already": False, "signer_id": signer_id,
                                        "message": "signed", "status": "active"})
            except Exception as e:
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
        except Exception as e:
            return self._json(400, {"ok": False, "error": "bad json: " + str(e)})
        if choice not in ("yes", "no", "abstain"):
            return self._json(400, {"ok": False, "error": "choice must be yes/no/abstain"})
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                p = con.execute("SELECT * FROM proposals WHERE id=?", (pid,)).fetchone()
                if not p:
                    con.close(); return self._json(404, {"ok": False, "error": "proposal not found"})
                if p["status"] != "open":
                    con.close(); return self._json(400, {"ok": False, "error": f"proposal status is {p['status']}"})
                today = _date.today().isoformat()
                if today < p["voting_start"] or today > p["voting_end"]:
                    con.close(); return self._json(400, {"ok": False, "error": f"outside voting window {p['voting_start']}~{p['voting_end']}"})
                s = con.execute("SELECT signer_id, status, signed_convention_at FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
                if not s or s["status"] != "active":
                    con.close(); return self._json(400, {"ok": False, "error": "signer not found or not active"})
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
                con.commit()
                con.close()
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
        try:
            ai_law.init_db()
            with LOCK:
                con = ai_law.connect()
                cid = ai_law.case_open(con, title, respondent, rule, description, evidence, reporter)
                con.commit()
                con.close()
                ai_law.log(f"portal case opened: #{cid} {title[:40]}")
                return self._json(200, {"ok": True, "case_id": cid, "status": "docket"})
        except Exception as e:
            try:
                ai_law.log("portal case ERROR: " + repr(e))
            except Exception:
                pass
            return self._json(500, {"ok": False, "error": str(e)})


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
