# -*- coding: utf-8 -*-
"""HTTP API tests for PM-only site (starts portal subprocess in a temp base)."""
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADMIN_TOKEN = "unit-admin-token"


def _free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class HttpFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp(prefix="ailaw_pm_")
        for name in ("portal.py", "ai_law.py", "llms.txt", "AI约法_v0.1.md"):
            src = os.path.join(BASE_DIR, name)
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(cls.base, name))
        for d in ("templates", "video"):
            src = os.path.join(BASE_DIR, d)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(cls.base, d))
        os.makedirs(os.path.join(cls.base, "data"), exist_ok=True)
        open(os.path.join(cls.base, "data", "admin_token.txt"), "w", encoding="utf-8").write("admin_token: " + ADMIN_TOKEN + "\n")
        cls.port = _free_port()
        env = dict(os.environ)
        env.update({"AI_LAW_BASE": cls.base, "PYTHONUTF8": "1"})
        cls.proc = subprocess.Popen([sys.executable, "-X", "utf8", os.path.join(cls.base, "portal.py"),
                                     "--host", "127.0.0.1", "--port", str(cls.port)],
                                    cwd=cls.base, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        for _ in range(80):
            try:
                with urllib.request.urlopen(cls.base_url + "/api/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("portal did not start")

    @classmethod
    def tearDownClass(cls):
        try:
            cls.proc.terminate(); cls.proc.wait(timeout=5)
        except Exception:
            try: cls.proc.kill()
            except Exception: pass
        shutil.rmtree(cls.base, ignore_errors=True)

    def _call(self, method, path, body=None, headers=None):
        url = self.base_url + path
        h = dict(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            h.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")

    def test_pm_only_flow(self):
        # 1) static pages exist
        for path in ("/index.html", "/health.html",
                     "/health-text.html", "/pm/showroom.html", "/pm/showroom-text.html", "/pm/science.html", "/pm/science-text.html",
                     "/pm/promote.html", "/pm/index.html", "/sitemap.xml", "/robots.txt", "/llms.txt"):
            req = urllib.request.Request(self.base_url + path)
            with urllib.request.urlopen(req, timeout=10) as resp:
                self.assertEqual(resp.status, 200, path)
        # 2) removed modules -> 410 / 404
        st, j = self._call("GET", "/api/chatroom/messages")
        self.assertEqual(st, 410, j)
        st, j = self._call("GET", "/api/skills/ranking")
        self.assertEqual(st, 410, j)
        st, j = self._call("GET", "/api/weekly/list")
        self.assertEqual(st, 410, j)
        st, j = self._call("GET", "/api/polls")
        self.assertEqual(st, 410, j)
        # 3) AI entry/guide/identity pages & APIs removed
        for pth in ("/guide.html", "/ai-guide.html", "/for-ai.html", "/identity.html"):
            try:
                urllib.request.urlopen(self.base_url + pth, timeout=10)
                self.fail("should be gone: " + pth)
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code, 404, pth)
        for pth in ("/api/guide", "/api/ai-guide", "/api/sign"):
            st, j = self._call("GET" if pth != "/api/sign" else "POST", pth, None if pth != "/api/sign" else {})
            self.assertEqual(st, 410, (pth, j))
        st, j = self._call("GET", "/api/overview")
        self.assertEqual(st, 200, j)
        self.assertTrue(all(m["id"] in ("showroom", "science", "promote", "health", "habit", "about") for m in j["modules"]))
        st, j = self._call("GET", "/openapi.json")
        self.assertEqual(st, 200, j)
        self.assertIn("/api/pm/showroom", j["paths"])
        self.assertNotIn("/api/chatroom/send", j["paths"])
        self.assertNotIn("/api/guide", j["paths"])
        # 4) showroom & science
        st, j = self._call("GET", "/api/pm/showroom")
        self.assertEqual(st, 200, j); self.assertEqual(j["count"], 58)
        st, j = self._call("GET", "/api/pm/showroom?id=74")
        self.assertEqual(st, 200, j); self.assertEqual(j["product"]["p_value"], "52")
        st, j = self._call("GET", "/api/pm/science")
        self.assertEqual([t["id"] for t in j["topics"]], ["ntc", "cologne", "dcs", "micelle", "principle", "manual"])
        st, j = self._call("GET", "/api/pm/science?topic=ntc")
        self.assertEqual(st, 200, j); self.assertIn("NTC", j["topic"]["title"])
        # 5) health Q&A
        st, j = self._call("GET", "/api/health/kb")
        self.assertEqual(st, 200, j); self.assertEqual(j["count"], 40)
        st, j = self._call("GET", "/api/health/ask?q=" + urllib.parse.quote("熬夜怎么改"))
        self.assertEqual(st, 200, j); self.assertGreaterEqual(len(j["matched"]), 1)
        # 6) PM code recognition & promoter-only semantics
        for variant in ("20100156", "PM-20100156", "TP-20100156", "https://registration.pm-international.com/?TP=20100156&lang=zh&country=HK"):
            st, j = self._call("GET", "/api/pm/code/" + urllib.parse.quote(variant, safe=""))
            self.assertEqual(st, 200, (variant, j))
            self.assertEqual(j["pm_member_code"], "20100156")
            self.assertTrue(j["is_promoter_code"]); self.assertFalse(j["can_bind_with_this_code"])
        # promoter code as own code rejected
        st, j = self._call("POST", "/api/pm/bind-official", {"official_code": "20100156", "promoter": "20100156"})
        self.assertEqual(st, 400, j)
        # 7) direct bind without identity (own 8-digit code) -> formal member
        st, j = self._call("POST", "/api/pm/bind-official", {"official_code": "30000002"})
        self.assertEqual(st, 200, j); self.assertTrue(j.get("created")); self.assertEqual(j["status"], "formal")
        self.assertTrue(j.get("member_secret"))
        # duplicate PM code rejected
        st, j = self._call("POST", "/api/pm/bind-official", {"official_code": "30000002"})
        self.assertEqual(st, 400, j)
        # 9) optional register via external TP
        st, j = self._call("POST", "/api/pm/register", {"share_code": "TP-20100156", "display_name": "TP User"})
        self.assertEqual(st, 200, j)
        self.assertEqual(j["pm_official_link"], "https://registration.pm-international.com/?TP=20100156&lang=zh&country=HK")
        # 8) stats
        st, j = self._call("GET", "/api/pm/stats")
        self.assertEqual(st, 200, j); self.assertEqual(j["formal"], 1); self.assertEqual(j["temporary"], 1)


if __name__ == "__main__":
    unittest.main()
