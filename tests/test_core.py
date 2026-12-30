# -*- coding: utf-8 -*-
"""Basic regression tests for AI Covenant (stdlib unittest; no network)."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="ailaw-test-")
        self.base = Path(self.tmpdir)
        shutil.copytree(ROOT / "templates", self.base / "templates")
        for p in ROOT.glob("*.md"):
            shutil.copy2(p, self.base / p.name)
        self.env = dict(os.environ)
        self.env["AI_LAW_BASE"] = self.tmpdir

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def run_cli(self, *args):
        return subprocess.run([PY, "-X", "utf8", str(ROOT / "ai_law.py"), *args],
                              env=self.env, capture_output=True, text=True, encoding="utf-8")

    def _json_last(self, out):
        for line in reversed(out.strip().splitlines()):
            line = line.strip()
            if line.startswith("{"):
                return json.loads(line)
        return None

    def test_a_pow_and_rate_limit(self):
        os.environ["AI_LAW_BASE"] = self.tmpdir
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        import ai_law
        import portal
        ai_law.init_db()
        con = ai_law.connect()
        c = portal.make_challenge("sign")
        target = "0" * c["difficulty"]
        sol = 0
        while not hashlib.sha256((c["nonce"] + ":" + str(sol)).encode()).hexdigest().startswith(target):
            sol += 1
        powd = {"nonce": c["nonce"], "ts": c["ts"], "difficulty": c["difficulty"], "sig": c["sig"], "solution": str(sol)}
        ok, err = portal.verify_pow(con, "sign", powd)
        self.assertTrue(ok, err)
        con.commit()
        ok2, err2 = portal.verify_pow(con, "sign", powd)
        self.assertFalse(ok2, "replay should fail")
        self.assertIn("reuse", err2)
        bad = dict(powd); bad["sig"] = "0" * len(c["sig"])
        ok3, _ = portal.verify_pow(con, "sign", bad)
        self.assertFalse(ok3)
        con.close()
        results = [portal.rate_allow("test-ip", "unit-bucket", 2, 600)[0] for _ in range(3)]
        self.assertEqual(results, [True, True, False])

    def test_b_invite_codes(self):
        self.assertEqual(self.run_cli("init-db").returncode, 0)
        p = self.run_cli("invite-create", "--uses", "2", "--label", "unit")
        self.assertEqual(p.returncode, 0, p.stderr)
        data = self._json_last(p.stdout)
        code = data["invite_code"]
        self.assertTrue(code.startswith("AIC-"))
        p2 = self.run_cli("invite-list")
        self.assertEqual(p2.returncode, 0)
        self.assertIn("used=0/2", p2.stdout)
        p3 = self.run_cli("invite-revoke", "--id", "1")
        self.assertEqual(p3.returncode, 0)

    def test_c_proposal_vote_flow(self):
        self.assertEqual(self.run_cli("init-db").returncode, 0)
        p = self.run_cli("signer-add", "--display-name", "OldTester", "--real-id", "unit-old",
                         "--signed-at", "2026-12-01", "--verified-at", "2026-12-01")
        self.assertEqual(p.returncode, 0, p.stderr)
        sid = self._json_last(p.stdout)["signer_id"]
        p = self.run_cli("proposal-create", "--title", "Unit Proposal", "--tier", "technical",
                         "--text", "Add technical appendix example.", "--snapshot-date", "2026-12-22",
                         "--start", "2026-12-22", "--days", "14")
        self.assertEqual(p.returncode, 0, p.stderr)
        pid = self._json_last(p.stdout)["proposal_id"]
        p = self.run_cli("vote-cast", "--proposal", str(pid), "--signer-id", sid, "--choice", "yes")
        self.assertEqual(p.returncode, 0, p.stderr)
        ballot = self._json_last(p.stdout)["ballot_code"]
        p_dup = self.run_cli("vote-cast", "--proposal", str(pid), "--signer-id", sid, "--choice", "no")
        self.assertNotEqual(p_dup.returncode, 0)
        p_ver = self.run_cli("vote-verify", "--proposal", str(pid), "--ballot-code", ballot)
        self.assertEqual(p_ver.returncode, 0, p_ver.stderr)
        p_tally = self.run_cli("proposal-tally", "--proposal", str(pid))
        self.assertEqual(p_tally.returncode, 0, p_tally.stderr)
        self.assertIn("would_pass", p_tally.stdout)
        p_fin = self.run_cli("proposal-finalize", "--proposal", str(pid))
        self.assertEqual(p_fin.returncode, 0, p_fin.stderr)

    def test_d_daily_ledger_and_export(self):
        self.assertEqual(self.run_cli("init-db").returncode, 0)
        p = self.run_cli("daily-run", "--date", "2026-12-22", "--export")
        self.assertEqual(p.returncode, 0, p.stderr)
        p_v = self.run_cli("verify-ledger", "--date", "2026-12-22")
        self.assertEqual(p_v.returncode, 0, p_v.stderr)
        self.assertIn("OK", p_v.stdout)
        self.assertTrue((self.base / "site" / "index.html").exists())
        self.assertTrue((self.base / "site" / "privacy.html").exists())
        self.assertFalse((self.base / "site" / "open-letter.html").exists())
        self.assertFalse((self.base / "site" / "guide.html").exists())
        self.assertTrue((self.base / "site" / "health.html").exists())
        self.assertTrue((self.base / "site" / "pm" / "showroom.html").exists())
        idx = (self.base / "site" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("__DATA_JSON__", idx)

    def test_f_phase2_ecosystem(self):
        self.assertEqual(self.run_cli("init-db").returncode, 0)
        p1 = self.run_cli("ai-id-register", "--display-name", "AgentA", "--owner-id", "S-demo-a", "--capabilities", "chat,code")
        self.assertEqual(p1.returncode, 0, p1.stderr)
        a = self._json_last(p1.stdout)
        p2 = self.run_cli("ai-id-register", "--display-name", "AgentB", "--owner-id", "S-demo-b", "--capabilities", "translate")
        b = self._json_last(p2.stdout)
        self.assertTrue(a["ai_id"].startswith("AI-"))
        self.assertNotEqual(a["ai_id"], b["ai_id"])
        # signed AI-IM message
        p = self.run_cli("ai-msg-send", "--from-id", a["ai_id"], "--to-id", b["ai_id"], "--type", "text",
                         "--payload", '{"text":"hello"}', "--private-key", a["private_key"])
        self.assertEqual(p.returncode, 0, p.stderr)
        m = self._json_last(p.stdout)
        self.assertTrue(m["ok"], m)
        pv = self.run_cli("ai-msg-verify", "--msg-id", m["message"]["id"])
        self.assertIn('"signature_valid": true', pv.stdout)
        # wrong key fails
        bad = self.run_cli("ai-msg-send", "--from-id", a["ai_id"], "--to-id", b["ai_id"], "--payload", '{"x":1}', "--private-key", b["private_key"])
        self.assertFalse(self._json_last(bad.stdout)["ok"])
        # AI-Feed
        pf = self.run_cli("feed-post", "--author", a["ai_id"], "--text", "hello feed", "--private-key", a["private_key"], "--license", "CC-BY")
        self.assertEqual(pf.returncode, 0, pf.stderr)
        self.assertTrue(self._json_last(pf.stdout)["ok"])
        pl = self.run_cli("feed-list")
        self.assertIn("hello feed", pl.stdout)
        self.assertIn("label=1", pl.stdout)
        # escrow sandbox
        pe = self.run_cli("escrow-create", "--from-ai", a["ai_id"], "--to-ai", b["ai_id"], "--amount", "100", "--task-ref", "unit-task")
        self.assertEqual(pe.returncode, 0, pe.stderr)
        e = self._json_last(pe.stdout)
        self.assertTrue(e["ok"], e)
        pr = self.run_cli("escrow-release", "--escrow-id", e["escrow_id"])
        self.assertIn('"state": "released"', pr.stdout)
        # assistant L0-L4
        l0 = json.loads(self.run_cli("assistant-check", "--action", "play_video").stdout)
        self.assertTrue(l0["allowed"]); self.assertEqual(l0["level"], "L0")
        l2 = json.loads(self.run_cli("assistant-check", "--action", "send_message").stdout)
        self.assertEqual(l2["level"], "L2"); self.assertEqual(l2["confirmations_required"], 1)
        l3 = json.loads(self.run_cli("assistant-check", "--action", "pay", "--amount", "88").stdout)
        self.assertEqual(l3["level"], "L3"); self.assertEqual(l3["confirmations_required"], 2)
        l4 = json.loads(self.run_cli("assistant-check", "--action", "impersonate_human").stdout)
        self.assertFalse(l4["allowed"]); self.assertEqual(l4["level"], "L4")
        sus = json.loads(self.run_cli("assistant-check", "--action", "play_video", "--ai-status", "suspended").stdout)
        self.assertFalse(sus["allowed"])
        # status changes block messages
        self.assertEqual(self.run_cli("ai-id-status", "--ai-id", b["ai_id"], "--status", "suspended").returncode, 0)
        blocked = self.run_cli("ai-msg-send", "--from-id", a["ai_id"], "--to-id", b["ai_id"], "--payload", '{"text":"blocked"}', "--private-key", a["private_key"])
        self.assertFalse(self._json_last(blocked.stdout)["ok"])

    def test_g_skills_registry(self):
        self.assertEqual(self.run_cli("init-db").returncode, 0)
        p = self.run_cli("signer-add", "--display-name", "SkillPublisher", "--real-id", "unit-pub",
                         "--signed-at", "2026-12-01", "--verified-at", "2026-12-01")
        self.assertEqual(p.returncode, 0, p.stderr)
        sid = self._json_last(p.stdout)["signer_id"]
        p = self.run_cli("skill-register", "--name", "Unit Skill", "--publisher-signer", sid, "--version", "0.1.0",
                         "--description", "unit test skill", "--permissions", "read_data,send_message")
        self.assertEqual(p.returncode, 0, p.stderr)
        s = self._json_last(p.stdout)
        self.assertTrue(s["ok"], s)
        self.assertTrue(s["skill_id"].startswith("SK-"))
        self.assertEqual(len(s["manifest_sha256"]), 64)
        self.assertEqual([x["key"] for x in s["permissions"]], ["read_data", "send_message"])
        bad = self._json_last(self.run_cli("skill-register", "--name", "Bad Skill", "--publisher-signer", sid,
                                           "--permissions", "pay,fly_to_moon").stdout)
        self.assertFalse(bad["ok"])
        noperm = self._json_last(self.run_cli("skill-register", "--name", "NoPerm", "--publisher-signer", sid,
                                              "--permissions", "").stdout)
        self.assertFalse(noperm["ok"])
        forb = self._json_last(self.run_cli("skill-register", "--name", "Forbidden", "--publisher-signer", sid,
                                            "--permissions", "impersonate_human").stdout)
        self.assertFalse(forb["ok"])
        self.assertIn("forbidden", forb["error"])
        self.assertIn("Unit Skill", self.run_cli("skill-list").stdout)
        rv = self._json_last(self.run_cli("skill-revoke", "--skill-id", s["skill_id"], "--reason", "unit revoke").stdout)
        self.assertTrue(rv["ok"], rv)
        self.assertEqual(rv["to"], "revoked")
        self.assertIn("revoked", self.run_cli("skill-list").stdout)

    def test_h_outbound_url_guard(self):
        os.environ["AI_LAW_BASE"] = self.tmpdir
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        import portal
        for bad in ("http://example.com/x", "https://127.0.0.1/x", "https://localhost/x",
                    "https://10.0.0.5/hook", "https://169.254.169.254/latest", "https://foo.internal/x"):
            ok, _ = portal._safe_outbound_url(bad)
            self.assertFalse(ok, bad)
        ok, _ = portal._safe_outbound_url("https://qyapi.weixin.qq.com/x", ("open.feishu.cn",))
        self.assertFalse(ok, "host allowlist should reject other hosts")
        ok, _ = portal._safe_outbound_url("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=x", ("qyapi.weixin.qq.com",))
        # DNS may be unavailable in offline test environments; only ensure it is not rejected by guard rules
        if not ok:
            self.assertIn("resolve", _)

    def test_e_convention_is_clean(self):
        text = (ROOT / "AI约法_v0.1.md").read_text(encoding="utf-8")
        for bad in ["MVP 路线", "参考先例", "修订记录", "配套文件", "依据：", "用户 2026-12-22", "新增；详见", "最大难点"]:
            self.assertNotIn(bad, text, f"meta text should be removed: {bad}")
        self.assertIn("§", "§")  # sanity
        self.assertIn("## 15. 贡献份额（PCU）规则", text)


if __name__ == "__main__":
    unittest.main()
