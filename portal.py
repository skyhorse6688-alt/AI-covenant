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
import json
import sqlite3
import sys
import threading
from datetime import date as _date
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
        elif path == "/api/summary":
            try:
                d = ai_law.build_site_data()
                return self._json(200, {"ok": True, "summary": d["summary"], "generated_at": d["generated_at"]})
            except Exception as e:
                return self._json(500, {"ok": False, "error": str(e)})
        return super().do_GET()

    def do_POST(self):
        path = self.path.split("?", 1)[0]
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
                con.execute(
                    "INSERT INTO signers(signer_id, display_name, status, verified_at, signed_convention_at, pcp_units, created_at, updated_at) "
                    "VALUES(?,?,?,?,?,0,?,?)",
                    (signer_id, display_name, "active", today, today, now, now),
                )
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
