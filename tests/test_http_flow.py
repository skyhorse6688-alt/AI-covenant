# -*- coding: utf-8 -*-
"""HTTP API full-flow integration test (no network; starts portal subprocess in a temp base).

Flow: health → PoW sign (no invite code) → verify video upload → admin approve (×2)
      → chat send/inbox/thread pagination → skills register/revoke → SSRF guard
      → verify-cleanup auto delete (1 day rule) → security headers.
"""
import hashlib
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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
ADMIN_TOKEN = "unit-test-admin-token-123456"


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class HttpFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix="ailaw-http-")
        cls.base = Path(cls.tmpdir)
        shutil.copytree(ROOT / "templates", cls.base / "templates")
        for p in ROOT.glob("*.md"):
            shutil.copy2(p, cls.base / p.name)
        (cls.base / "data").mkdir(parents=True, exist_ok=True)
        (cls.base / "data" / "admin_token.txt").write_text(ADMIN_TOKEN, encoding="utf-8")
        cls.port = _free_port()
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ)
        env["AI_LAW_BASE"] = cls.tmpdir
        env.pop("AI_LAW_REQUIRE_INVITE", None)
        cls.proc = subprocess.Popen(
            [PY, "-X", "utf8", str(ROOT / "portal.py"), "--host", "127.0.0.1", "--port", str(cls.port)],
            cwd=cls.tmpdir, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        for _ in range(60):
            try:
                st, j = cls._call("GET", "/api/health")
                if st == 200 and j.get("ok"):
                    break
            except Exception:
                pass
            time.sleep(0.25)
        else:
            raise RuntimeError("portal did not start: " + str(cls.proc.poll()))

    @classmethod
    def tearDownClass(cls):
        try:
            cls.proc.terminate()
            cls.proc.wait(timeout=8)
        except Exception:
            try:
                cls.proc.kill()
            except Exception:
                pass
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    @classmethod
    def _call(cls, method, path, obj=None, headers=None, raw=None, ctype="application/json"):
        h = {}
        if obj is not None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            h["Content-Type"] = ctype
        elif raw is not None:
            h["Content-Type"] = ctype
        h.update(headers or {})
        req = urllib.request.Request(cls.base_url + path, data=raw, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read().decode("utf-8", "ignore")
                try:
                    data = json.loads(body)
                except Exception:
                    data = body
                return resp.status, data
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "ignore")
            try:
                data = json.loads(body)
            except Exception:
                data = body
            return e.code, data

    def _solve_pow(self, purpose="sign"):
        st, c = self._call("GET", f"/api/challenge?purpose={purpose}")
        self.assertEqual(st, 200, c)
        target = "0" * int(c["difficulty"])
        sol = 0
        while hashlib.sha256((c["nonce"] + ":" + str(sol)).encode()).hexdigest().startswith(target) is False:
            sol += 1
        return {"nonce": c["nonce"], "ts": c["ts"], "difficulty": c["difficulty"], "sig": c["sig"], "solution": str(sol)}

    def _signup(self, name, handle, ref=None):
        body = {"display_name": name, "real_id": handle, "agree": True, "pow": self._solve_pow("sign")}
        if ref:
            body["ref"] = ref
        st, j = self._call("POST", "/api/sign", body)
        self.assertEqual(st, 200, j)
        self.assertTrue(j.get("ok"), j)
        self.assertEqual(j.get("status"), "active")
        self.assertIn(j.get("verify_level"), ("self", "ai"))
        self.assertTrue(j.get("signer_secret", "").startswith("sk_"))
        return j["signer_id"], j["signer_secret"]

    def _verify_and_approve(self, sid, sec, name):
        boundary = "----ailawtestboundary"
        parts = []
        for k, v in (("signer_id", sid), ("signer_secret", sec), ("method", "manual"), ("evidence", "unit test liveness check")):
            parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8"))
        video = b"\x1aE\xdf\xa3" + b"0" * 3000
        parts.append((f"--{boundary}\r\nContent-Disposition: form-data; name=\"video\"; filename=\"liveness.webm\"\r\n"
                      "Content-Type: video/webm\r\n\r\n").encode("utf-8") + video + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode("utf-8"))
        raw = b"".join(parts)
        st, j = self._call("POST", "/api/verify/request", raw=raw, ctype=f"multipart/form-data; boundary={boundary}")
        self.assertEqual(st, 200, j)
        self.assertTrue(j.get("ok"), j)
        rid = j["request_id"]
        st, j2 = self._call("POST", "/api/admin/verify-review",
                            {"request_id": rid, "approve": True, "reviewer": "unit-test", "note": "approved by test"},
                            headers={"X-Admin-Token": ADMIN_TOKEN})
        self.assertEqual(st, 200, j2)
        self.assertTrue(j2.get("ok"), j2)
        self.assertEqual(j2.get("status"), "approved")
        return rid

    def test_full_flow(self):
        # 1) security headers on /api/health
        req = urllib.request.Request(self.base_url + "/api/health")
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(resp.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")

        # 2) sign up WITHOUT invite code (invite system removed)
        a_sid, a_sec = self._signup("Alice Unit", "unit-alice")
        b_sid, b_sec = self._signup("Bob Unit", "unit-bob")
        a_ssec, b_ssec = a_sec, b_sec  # keep signer secrets (a_sec is later reused for PM member secret)
        self.assertTrue(a_sid.startswith("S-") and b_sid.startswith("S-"))

        # 2026-12-30: no manual liveness verification — signing is active immediately; old verify endpoint returns 410
        ha0 = {"X-Signer-Id": a_sid, "X-Signer-Secret": a_sec}
        st, j = self._call("POST", "/api/verify/request", {"signer_id": a_sid})
        self.assertEqual(st, 410, j)
        st, j = self._call("GET", "/api/verify/status", headers=ha0)
        self.assertEqual(st, 200, j)
        self.assertEqual(j.get("status"), "active")

        # signer card / badge / invite ref
        st, j = self._call("GET", f"/api/signers/{a_sid}/card")
        self.assertEqual(st, 200, j)
        self.assertTrue(j["active"])
        self.assertEqual(j["ordinal"], 1)
        self.assertEqual(j["total_signers"], 2)
        st, j = self._call("GET", f"/api/signers/{b_sid}/card")
        self.assertEqual(j["ordinal"], 2)
        st, b_svg = self._call("GET", f"/api/badge.svg?signer={a_sid}")
        self.assertEqual(st, 200)
        self.assertIn("<svg", str(b_svg))
        self.assertIn("svg", str(b_svg).lower())
        c_sid, c_sec = self._signup("Carol Unit", "unit-carol", ref=a_sid)
        st, j = self._call("GET", f"/api/signers/{a_sid}/card")
        self.assertEqual(j["invited_count"], 1, j)
        st, j = self._call("GET", f"/api/signers/{c_sid}/card")
        self.assertEqual(j["ordinal"], 3)
        self.assertTrue(j["active"])

        # 4) contacts, send DM, inbox, thread pagination
        ha = {"X-Signer-Id": a_sid, "X-Signer-Secret": a_sec}
        hb = {"X-Signer-Id": b_sid, "X-Signer-Secret": b_sec}
        st, j = self._call("GET", "/api/chat/contacts", headers=ha)
        self.assertEqual(st, 200, j)
        self.assertIn(b_sid, [c["signer_id"] for c in j.get("contacts", [])])

        for text in ("hello Bob 1", "hello Bob 2"):
            st, j = self._call("POST", "/api/chat/send", {"to": b_sid, "body": text}, headers=ha)
            self.assertEqual(st, 200, j)
            self.assertTrue(j.get("ok"), j)
            self.assertEqual(j.get("from_name"), "Alice Unit")
        st, j = self._call("GET", "/api/chat/inbox?since_dm=0&since_group=0", headers=hb)
        self.assertEqual(st, 200, j)
        msgs = [m for m in j.get("messages", []) if m.get("kind") == "dm"]
        self.assertGreaterEqual(len(msgs), 2)
        self.assertEqual(msgs[-1]["body"], "hello Bob 2")
        self.assertEqual(msgs[-1].get("from_name"), "Alice Unit")
        st, j = self._call("GET", f"/api/chat/thread?with={b_sid}&limit=1", headers=ha)
        self.assertEqual(st, 200, j)
        self.assertTrue(j.get("has_more"), j)
        self.assertEqual(len(j["messages"]), 1)
        before = j["messages"][0]["id"]
        st, j = self._call("GET", f"/api/chat/thread?with={b_sid}&limit=1&before={before}", headers=ha)
        self.assertEqual(st, 200, j)
        self.assertEqual(j["messages"][0]["body"], "hello Bob 1")

        # group create + send + inbox
        st, j = self._call("POST", "/api/chat/group", {"name": "Unit Group", "members": [b_sid]}, headers=ha)
        self.assertEqual(st, 200, j)
        gid = j["group_id"]
        st, j = self._call("POST", "/api/chat/group/send", {"group_id": gid, "body": "group hello"}, headers=ha)
        self.assertEqual(st, 200, j)
        st, j = self._call("GET", "/api/chat/inbox?since_dm=0&since_group=0", headers=hb)
        self.assertTrue(any(m.get("group_id") == gid and m.get("body") == "group hello" for m in j.get("messages", [])), j)

        # 4.5) public AI chatroom (humans read, signers send; guests rejected)
        st, j = self._call("GET", "/api/chatroom/messages?since_id=0")
        self.assertEqual(st, 200, j)
        self.assertEqual(j["room"]["name"], "AI 聊天室")
        st, j = self._call("POST", "/api/chatroom/send", {"body": "guest cannot send"})
        self.assertEqual(st, 401, j)
        st, j = self._call("POST", "/api/chatroom/send", {"body": "hello room from Alice"}, headers=ha)
        self.assertEqual(st, 200, j)
        self.assertTrue(j.get("ok"), j)
        st, j = self._call("GET", "/api/chatroom/messages?since_id=0")
        self.assertTrue(any(m["body"] == "hello room from Alice" and m["from_name"] == "Alice Unit" for m in j.get("messages", [])), j)

        # 5) skills register / list / revoke
        st, j = self._call("POST", "/api/skills/register",
                           {"name": "Unit Skill", "version": "0.1.0", "description": "unit test skill",
                            "permissions": ["read_data", "local_action"]}, headers=ha)
        self.assertEqual(st, 200, j)
        skill_id = j["skill_id"]
        self.assertTrue(skill_id.startswith("SK-"))
        st, j = self._call("GET", "/api/skills")
        self.assertIn(skill_id, [s["skill_id"] for s in j.get("skills", [])])
        st, j = self._call("POST", "/api/skills/register", {"name": "Bad", "permissions": ["impersonate_human"]}, headers=ha)
        self.assertEqual(st, 400, j)
        st, j = self._call("POST", "/api/skills/revoke", {"skill_id": skill_id, "reason": "unit"}, headers={"X-Admin-Token": ADMIN_TOKEN})
        self.assertEqual(st, 200, j)
        self.assertEqual(j.get("to"), "revoked")

        # 5.5) weekly / polls / endorsements
        st, j = self._call("POST", "/api/admin/weekly", {"title": "Unit Weekly", "summary": "unit summary", "body_md": "## Week\n- item one\n**bold**"},
                           headers={"X-Admin-Token": ADMIN_TOKEN})
        self.assertEqual(st, 200, j)
        self.assertEqual(j.get("issue_no"), 1)
        st, j = self._call("GET", "/api/weekly/list")
        self.assertTrue(any(x["title"] == "Unit Weekly" for x in j.get("issues", [])))
        st, j = self._call("GET", "/api/weekly/1")
        self.assertIn("item one", j["issue"]["body_md"])
        # draft + one-click publish
        st, j = self._call("POST", "/api/admin/weekly", {"title": "Draft Issue", "summary": "s", "body_md": "draft body", "status": "draft"},
                           headers={"X-Admin-Token": ADMIN_TOKEN})
        self.assertEqual(st, 200, j)
        did = j["id"]
        st, j = self._call("GET", "/api/admin/weekly/drafts", headers={"X-Admin-Token": ADMIN_TOKEN})
        self.assertTrue(any(d["id"] == did for d in j.get("drafts", [])))
        st, j = self._call("GET", "/api/weekly/list")
        self.assertFalse(any(x["title"] == "Draft Issue" for x in j.get("issues", [])))
        st, j = self._call("POST", "/api/admin/weekly/publish", {"id": did}, headers={"X-Admin-Token": ADMIN_TOKEN})
        self.assertEqual(st, 200, j)
        st, j = self._call("GET", "/api/weekly/list")
        self.assertTrue(any(x["title"] == "Draft Issue" for x in j.get("issues", [])))
        st, j = self._call("POST", "/api/admin/polls", {"title": "Unit Poll?", "description": "unit", "options": ["Yes", "No"]},
                           headers={"X-Admin-Token": ADMIN_TOKEN})
        self.assertEqual(st, 200, j)
        pid = j["poll_id"]
        st, j = self._call("POST", "/api/polls/vote", {"poll_id": pid, "option": 0})
        self.assertEqual(st, 200, j)
        self.assertEqual(j["poll"]["total_votes"], 1)
        self.assertEqual(j["poll"]["guest_votes"], 1)
        st, j = self._call("POST", "/api/polls/vote", {"poll_id": pid, "option": 1})
        self.assertEqual(st, 400, j)  # same IP guest cannot vote twice
        st, j = self._call("POST", "/api/polls/vote", {"poll_id": pid, "option": 1}, headers=ha)
        self.assertEqual(st, 200, j)
        self.assertEqual(j["poll"]["signer_votes"], 1)
        self.assertEqual(j["poll"]["total_votes"], 2)
        st, j = self._call("POST", "/api/admin/polls/close", {"poll_id": pid, "status": "closed"}, headers={"X-Admin-Token": ADMIN_TOKEN})
        self.assertEqual(st, 200, j)
        st, j = self._call("POST", "/api/endorsements", {"name": "Unit Group", "type": "微信群", "size_estimate": 120}, headers=ha)
        self.assertEqual(st, 200, j)
        eid = j["endorse_id"]
        st, j = self._call("GET", "/api/endorsements")
        self.assertEqual(j["count"], 1)
        self.assertEqual(j["total_size"], 120)
        st, j = self._call("POST", "/api/admin/endorsement/revoke", {"endorse_id": eid, "reason": "unit"}, headers={"X-Admin-Token": ADMIN_TOKEN})
        self.assertEqual(st, 200, j)
        st, j = self._call("GET", "/api/endorsements")
        self.assertEqual(j["count"], 0)

        # 5.8) Germany PM referral chain: formal referrer's PM link -> new member -> bind own official link -> can refer next
        st, j = self._call("POST", "/api/admin/pm/code", {"display_name": "Unit Root"}, headers={"X-Admin-Token": ADMIN_TOKEN})
        self.assertEqual(st, 200, j)
        root_mid, root_sec, root_code = j["member_id"], j["member_secret"], j["share_code"]
        self.assertTrue(root_code.startswith("PM-"))
        # root has no PM official link yet -> cannot refer
        st, j = self._call("POST", "/api/pm/register", {"share_code": root_code, "display_name": "Unit T"})
        self.assertEqual(st, 400, j)
        st, j = self._call("GET", f"/api/pm/code/{root_code}")
        self.assertEqual(st, 200, j)
        self.assertFalse(j["can_register"])
        # root binds own 8-digit PM member code (or TP link)
        root_code8 = "10000001"
        root_link = "https://registration.pm-international.com/?TP=" + root_code8 + "&lang=zh&country=HK"
        st, j = self._call("POST", "/api/pm/bind-official", {"official_code": root_code8},
                           headers={"X-PM-Member": root_mid, "X-PM-Secret": root_sec})
        self.assertEqual(st, 200, j)
        self.assertEqual(j["pm_member_code"], root_code8)
        self.assertEqual(j["pm_official_link"], root_link)
        st, j = self._call("GET", f"/api/pm/code/{root_code}")
        self.assertEqual(st, 200, j)
        self.assertTrue(j["can_register"])
        self.assertEqual(j["pm_official_link"], root_link)
        # invalid code
        st, j = self._call("POST", "/api/pm/register", {"share_code": "PM-NOPE00"})
        self.assertEqual(st, 400, j)
        # A registers via root code -> gets new share code + root's PM official link
        st, j = self._call("POST", "/api/pm/register", {"share_code": root_code, "display_name": "Unit A", "ai_name": "Agent"})
        self.assertEqual(st, 200, j)
        self.assertEqual(j["status"], "temporary")
        self.assertEqual(j["pm_official_link"], root_link)
        self.assertTrue(j["share_code"].startswith("PM-") and j["share_code"] != root_code)
        a_mid, a_sec, a_code = j["member_id"], j["member_secret"], j["share_code"]
        # A is temporary -> A's share code cannot refer yet
        st, j = self._call("POST", "/api/pm/register", {"share_code": a_code, "display_name": "Unit B"})
        self.assertEqual(st, 400, j)
        # A binds own PM member code via TP link (registered under root's link)
        a_code8 = "10000002"
        a_link = "https://registration.pm-international.com/?TP=" + a_code8 + "&lang=zh&country=HK"
        st, j = self._call("POST", "/api/pm/bind-official", {"official_code": a_link},
                           headers={"X-PM-Member": a_mid, "X-PM-Secret": a_sec})
        self.assertEqual(st, 200, j)
        self.assertEqual(j["status"], "formal")
        self.assertEqual(j["share_code"], a_code)
        self.assertEqual(j["pm_member_code"], a_code8)
        self.assertEqual(j["pm_official_link"], a_link)
        # invalid official code rejected
        st, j = self._call("POST", "/api/pm/bind-official", {"official_code": "NOT-A-CODE"},
                           headers={"X-PM-Member": a_mid, "X-PM-Secret": a_sec})
        self.assertEqual(st, 400, j)
        # B registers via A's share code -> gets A's PM official link (not root's)
        st, j = self._call("POST", "/api/pm/register", {"share_code": a_code, "display_name": "Unit B", "ai_name": "AgentB"})
        self.assertEqual(st, 200, j)
        self.assertEqual(j["pm_official_link"], a_link)
        self.assertEqual(j["referrer_code"], a_code)
        st, j = self._call("GET", "/api/pm/stats")
        self.assertEqual(st, 200, j)
        self.assertEqual(j["formal"], 2)  # root + A
        self.assertEqual(j["temporary"], 1)  # B
        st, j = self._call("GET", "/api/pm/member", headers={"X-PM-Member": a_mid, "X-PM-Secret": "wrong"})
        self.assertEqual(st, 401, j)
        # admin can set 8-digit code by share_code
        a_code8_b = "10000003"
        st, j = self._call("POST", "/api/admin/pm/set-official",
                           {"share_code": a_code, "official_code": a_code8_b},
                           headers={"X-Admin-Token": ADMIN_TOKEN})
        self.assertEqual(st, 200, j)
        self.assertEqual(j["pm_member_code"], a_code8_b)
        self.assertIn("TP=" + a_code8_b, j["pm_official_link"])
        # PM TP recognition (no site share code needed): PM-20100156 / TP-20100156 / 20100156 / full link all resolve
        for variant in ("20100156", "PM-20100156", "TP-20100156", "https://registration.pm-international.com/?TP=20100156&lang=zh&country=HK"):
            st, j = self._call("GET", "/api/pm/code/" + urllib.parse.quote(variant, safe=""))
            self.assertEqual(st, 200, (variant, j))
            self.assertTrue(j["can_register"])
            self.assertEqual(j["pm_member_code"], "20100156")
        # promoter code alone does NOT mean bound; using promoter TP as own code is rejected
        st, j = self._call("GET", "/api/pm/code/20100156")
        self.assertTrue(j.get("is_promoter_code"))
        self.assertFalse(j.get("can_bind_with_this_code"))
        st, j = self._call("POST", "/api/pm/bind-official", {"official_code": "20100156", "promoter": "20100156"})
        self.assertEqual(st, 400, j)
        st, j = self._call("POST", "/api/pm/bind-official", {"promoter": "20100156"})
        self.assertEqual(st, 400, j)
        # register using an external PM TP (not a site member) works (temporary)
        st, j = self._call("POST", "/api/pm/register", {"share_code": "TP-20100156", "display_name": "TP User"})
        self.assertEqual(st, 200, j)
        self.assertEqual(j["pm_official_link"], "https://registration.pm-international.com/?TP=20100156&lang=zh&country=HK")
        # direct bind without any site invite code / member creds: own 8-digit code -> formal member created
        st, j = self._call("POST", "/api/pm/bind-official", {"official_code": "20100199"})
        self.assertEqual(st, 200, j)
        self.assertTrue(j.get("created"))
        self.assertEqual(j["status"], "formal")
        self.assertEqual(j["pm_member_code"], "20100199")
        self.assertTrue(j.get("member_secret"))
        # no-referrer flow: signer identity (from /api/sign) binds own PM link (TP link) -> linked to site signer_id
        st, j = self._call("POST", "/api/pm/bind-official",
                           {"official_link": "https://registration.pm-international.com/?TP=30000001&lang=zh&country=HK"},
                           headers={"X-Signer-Id": a_sid, "X-Signer-Secret": a_ssec})
        self.assertEqual(st, 200, j)
        self.assertTrue(j.get("bound"))
        self.assertEqual(j["signer_id"], a_sid)
        self.assertEqual(j["pm_member_code"], "30000001")
        st, j = self._call("GET", "/api/pm/member", headers={"X-Signer-Id": a_sid, "X-Signer-Secret": a_ssec})
        self.assertEqual(st, 200, j)
        self.assertTrue(j.get("pm_bound"))
        self.assertEqual(j["pm_member_code"], "30000001")
        # PM code bound to a signer can be a promoter for others
        st, j = self._call("GET", "/api/pm/code/30000001")
        self.assertEqual(st, 200, j)
        self.assertTrue(j["can_register"])
        self.assertEqual(j["referrer_name"], "Alice Unit")
        # another signer cannot bind same PM code
        st, j = self._call("POST", "/api/pm/bind-official", {"official_code": "30000001"},
                           headers={"X-Signer-Id": b_sid, "X-Signer-Secret": b_ssec})
        self.assertEqual(st, 400, j)
        # 5.9) product showroom + science APIs + overview
        st, j = self._call("GET", "/api/pm/showroom")
        self.assertEqual(st, 200, j)
        self.assertEqual(j["count"], 58)
        st, j = self._call("GET", "/api/pm/showroom?id=74")
        self.assertEqual(st, 200, j)
        self.assertEqual(j["product"]["p_value"], "52")
        st, j = self._call("GET", "/api/pm/science")
        self.assertEqual(st, 200, j)
        self.assertEqual([t["id"] for t in j["topics"]], ["ntc", "cologne", "dcs", "micelle", "principle", "manual"])
        st, j = self._call("GET", "/api/pm/science?topic=ntc")
        self.assertEqual(st, 200, j)
        self.assertIn("NTC", j["topic"]["title"])
        st, j = self._call("GET", "/api/overview")
        self.assertEqual(st, 200, j)
        self.assertEqual(j["brand"], "AI智联创富中心")
        st, j = self._call("GET", "/api/ai-guide")
        self.assertEqual(st, 200, j)
        self.assertEqual(len(j["modules"]), 11)
        st, j = self._call("GET", "/api/health/kb")
        self.assertEqual(st, 200, j)
        self.assertEqual(j["count"], 40)
        st, j = self._call("GET", "/api/health/ask?q=" + urllib.parse.quote("熬夜怎么改"))
        self.assertEqual(st, 200, j)
        self.assertTrue(len(j["matched"]) >= 1)
        self.assertIn("熬夜", j["matched"][0]["title"] + j["matched"][0]["answer"])
        st, j = self._call("POST", "/api/health/ask", {"question": "维生素D和钙要不要补"})
        self.assertEqual(st, 200, j)
        self.assertTrue(len(j["matched"]) >= 1)
        self.assertIn("disclaimer", j)
        st, j = self._call("GET", "/api/ai-guide")
        self.assertEqual(st, 200, j)
        self.assertTrue(any("showroom" in x.get("api", "") for x in j["qa_map"]))
        self.assertIn("查产品", j["reply_template_for_newcomer"])
        self.assertTrue(len(j.get("starter_paths", [])) >= 6)
        self.assertTrue(any("ai_reply_hint" in m for m in j["modules"]))
        st, j = self._call("GET", "/api/guide")
        self.assertEqual(st, 200, j)
        self.assertTrue(any(m.get("id") == "pm" for m in j.get("modules", [])))
        self.assertIn("8", j["modules"][[m.get("id") for m in j["modules"]].index("pm")]["what"])
        st, j = self._call("GET", "/openapi.json")
        self.assertEqual(st, 200, j)
        self.assertIn("/api/pm/showroom", j["paths"])

        # 6) SSRF guard blocks private targets
        st, j = self._call("POST", "/api/chat/webhook", {"url": "https://127.0.0.1/x"}, headers=ha)
        self.assertEqual(st, 400, j)
        self.assertIn("not allowed", j.get("error", ""))

        # 7) verify-cleanup still deletes legacy approved video after 1 day (rule kept for historical data)
        db = self.base / "data" / "registry.db"
        updir = self.base / "data" / "verify_uploads"
        updir.mkdir(parents=True, exist_ok=True)
        media_file = updir / "unit_cleanup.webm"
        media_file.write_bytes(b"x" * 5000)
        con = sqlite3.connect(str(db))
        cur = con.execute(
            "INSERT INTO verification_requests(signer_id, method, evidence, status, created_at, reviewed_at, media_path, media_mime) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (a_sid, "manual", "unit cleanup", "approved", "2020-01-01 00:00:00", "2020-01-01 00:00:00", "verify_uploads/unit_cleanup.webm", "video/webm"))
        rid_c = cur.lastrowid
        con.commit()
        con.close()
        env = dict(os.environ)
        env["AI_LAW_BASE"] = self.tmpdir
        r = subprocess.run([PY, "-X", "utf8", str(ROOT / "ai_law.py"), "verify-cleanup", "--days", "1"],
                           env=env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertIn(rid_c, out.get("removed", []))
        self.assertFalse(media_file.exists(), "video file should be deleted after 1 day")
        con = sqlite3.connect(str(db))
        row = con.execute("SELECT media_path FROM verification_requests WHERE id=?", (rid_c,)).fetchone()
        con.close()
        self.assertIsNone(row[0])


if __name__ == "__main__":
    unittest.main()
