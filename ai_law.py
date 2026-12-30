# -*- coding: utf-8 -*-
"""ai_law.py — AI 约法登记处 Phase 0（本地 SQLite + 日账本 Merkle + 静态查询页）

命令：
  python -X utf8 ai_law.py init-db
  python -X utf8 ai_law.py signer-add --display-name "Alice" --real-id "demo-alice" [--status active]
  python -X utf8 ai_law.py signer-status <signer_id> <status>   # active/yellow/red/suspended/released/revoked
  python -X utf8 ai_law.py daily-run [--date YYYY-MM-DD] [--export] [--force]
  python -X utf8 ai_law.py export
  python -X utf8 ai_law.py verify-ledger [--date YYYY-MM-DD]
  python -X utf8 ai_law.py list

规则：PCP 1 unit = 0.0001 PCP；仅 status=active 的签署者每日 +1 unit（=0.0001 PCP）。
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import html as html_lib
import json
import os
import random
import re
import secrets
import shutil
import sqlite3
import sys
from datetime import date as _date, datetime, timedelta
from pathlib import Path

BASE = Path(os.environ.get("AI_LAW_BASE") or Path(__file__).resolve().parent)
DATA = BASE / "data"
LEDGER_DIR = DATA / "ledger"
SITE = BASE / "site"
DB = DATA / "registry.db"
SALT_FILE = DATA / "salt.txt"
LOG_FILE = DATA / "daily.log"
SITE_DATA = SITE / "data.json"
SITE_HTML = SITE / "index.html"

PCP_UNIT = 1  # 1 unit = 0.0001 PCP
UNITS_PER_PCP = 10000
EMPTY_SHA = hashlib.sha256(b"").hexdigest()

# ---- PCU 贡献份额（2026-12-22 全部确认，写进公约 §15）----
PCU_TOTAL = 1_000_000
PCU_FOUNDER = 50_000
PCU_POOLS = {
    "signer_pool": 285_000,
    "api_pool": 285_000,
    "audit_pool": 95_000,
    "patron_pool": 95_000,
    "treasury_pool": 142_500,
    "team_pool": 47_500,
}
PCU_POOL_LABELS = {
    "signer_pool": "签署者参与池",
    "api_pool": "API/服务接入池",
    "audit_pool": "审计/陪审/安全/社区池",
    "patron_pool": "资助/捐赠致谢池",
    "treasury_pool": "生态储备/未来贡献池",
    "team_pool": "核心贡献团队池",
    "founder": "发起人",
}
PCU_EPOCH_DAYS = 90
PCU_QUARTER_RELEASE_RATIO = 0.10  # 每季度释放签署者池 <=10%
PCU_ANNUAL_CAP = 114_000          # 4 个 epoch 周期上限（全年 <=40%）
PCU_SIGNER_PER_EPOCH_CAP_RATIO = 0.01  # 单期每人 <= 当季释放 1%
PCU_SIGNER_LIFETIME_CAP = 5_000   # 单人终身从签署者池 <= 总盘 0.5%
PCU_TEAM_INDIVIDUAL_CAP = 10_000  # 团队池个人上限 1% 总盘


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log(msg: str) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{now_iso()}] {msg}\n")


def get_salt() -> str:
    DATA.mkdir(parents=True, exist_ok=True)
    if SALT_FILE.exists():
        return SALT_FILE.read_text(encoding="utf-8").strip()
    s = secrets.token_hex(16)
    SALT_FILE.write_text(s, encoding="utf-8")
    return s


def connect() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def init_db() -> None:
    con = connect()
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS signers (
            signer_id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            verified_at TEXT,
            signed_convention_at TEXT,
            pcp_units INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS pcp_ledger (
            date TEXT NOT NULL,
            signer_id TEXT NOT NULL,
            units INTEGER NOT NULL,
            balance_after INTEGER NOT NULL,
            PRIMARY KEY (date, signer_id)
        );
        CREATE TABLE IF NOT EXISTS daily_ledger (
            date TEXT PRIMARY KEY,
            signer_count INTEGER NOT NULL,
            pcp_issued_units INTEGER NOT NULL,
            signer_merkle_root TEXT NOT NULL,
            votes_tally_hash TEXT NOT NULL,
            rulings_hash TEXT NOT NULL,
            prev_hash TEXT NOT NULL,
            ledger_hash TEXT NOT NULL,
            anchor_method TEXT,
            anchor_ref TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS pcu_meta (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        CREATE TABLE IF NOT EXISTS pcu_accounts (
            account TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            units REAL NOT NULL DEFAULT 0,
            note TEXT
        );
        CREATE TABLE IF NOT EXISTS pcu_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            epoch TEXT,
            pool TEXT NOT NULL,
            account TEXT NOT NULL,
            units REAL NOT NULL,
            reason TEXT,
            note TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS pcu_allocations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            epoch TEXT NOT NULL,
            pool TEXT NOT NULL,
            date TEXT NOT NULL,
            units REAL NOT NULL,
            meta TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(epoch, pool)
        );
        CREATE TABLE IF NOT EXISTS proposals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            tier TEXT NOT NULL,
            text TEXT NOT NULL,
            proposer_signer_id TEXT,
            snapshot_date TEXT NOT NULL,
            voting_start TEXT NOT NULL,
            voting_end TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            result TEXT,
            created_at TEXT NOT NULL,
            finalized_at TEXT
        );
        CREATE TABLE IF NOT EXISTS votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            proposal_id INTEGER NOT NULL,
            signer_id TEXT NOT NULL,
            choice TEXT NOT NULL,
            ballot_code TEXT NOT NULL,
            receipt_hash TEXT NOT NULL,
            cast_at TEXT NOT NULL,
            UNIQUE(proposal_id, signer_id),
            UNIQUE(ballot_code)
        );
        CREATE TABLE IF NOT EXISTS verification_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            signer_id TEXT NOT NULL,
            method TEXT NOT NULL,
            evidence TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            reviewer TEXT,
            review_note TEXT,
            created_at TEXT NOT NULL,
            reviewed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS signup_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            signer_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            ip_hash TEXT,
            user_agent TEXT,
            source TEXT
        );
        CREATE TABLE IF NOT EXISTS ekyc_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            signer_id TEXT NOT NULL,
            provider TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'created',
            external_ref TEXT,
            result TEXT,
            note TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS request_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            at TEXT NOT NULL,
            ip_hash TEXT,
            endpoint TEXT NOT NULL,
            signer_id TEXT,
            ref TEXT,
            user_agent TEXT
        );
        CREATE TABLE IF NOT EXISTS invite_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code_hash TEXT NOT NULL UNIQUE,
            label TEXT,
            max_uses INTEGER NOT NULL DEFAULT 1,
            used_count INTEGER NOT NULL DEFAULT 0,
            expires_at TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS pow_used (
            nonce TEXT PRIMARY KEY,
            used_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS ai_identities (
            ai_id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            provider TEXT,
            display_name TEXT NOT NULL,
            capabilities TEXT,
            model_family TEXT,
            endpoint TEXT,
            public_key TEXT NOT NULL,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            convention_signed_at TEXT,
            jurisdiction TEXT,
            contact TEXT,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS ai_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            msg_id TEXT UNIQUE NOT NULL,
            from_ai TEXT NOT NULL,
            to_ai TEXT NOT NULL,
            type TEXT NOT NULL,
            conversation_id TEXT,
            ts TEXT NOT NULL,
            payload TEXT,
            cost_estimate TEXT,
            reply_to TEXT,
            nonce TEXT,
            signature TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS ai_escrow (
            escrow_id TEXT PRIMARY KEY,
            from_ai TEXT NOT NULL,
            to_ai TEXT NOT NULL,
            amount REAL NOT NULL,
            currency TEXT NOT NULL DEFAULT 'CNY',
            task_ref TEXT,
            state TEXT NOT NULL DEFAULT 'held',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            timeline TEXT
        );
        CREATE TABLE IF NOT EXISTS ai_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id TEXT UNIQUE NOT NULL,
            author_ai_id TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'text',
            text TEXT NOT NULL,
            media_refs TEXT,
            ai_generated_label INTEGER NOT NULL DEFAULT 1,
            license TEXT,
            price REAL NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'published',
            created_at TEXT NOT NULL,
            signature TEXT,
            payload_json TEXT
        );
        CREATE TABLE IF NOT EXISTS weekly_issues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            issue_no INTEGER NOT NULL,
            date TEXT NOT NULL,
            title TEXT NOT NULL,
            summary TEXT,
            body_md TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'published',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS public_polls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            poll_id TEXT UNIQUE NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            options TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            closes_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS public_poll_votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            poll_id TEXT NOT NULL,
            option_idx INTEGER NOT NULL,
            voter_type TEXT NOT NULL DEFAULT 'guest',
            signer_id TEXT,
            ip_hash TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_poll_votes_poll ON public_poll_votes(poll_id, option_idx);
        CREATE INDEX IF NOT EXISTS idx_poll_votes_signer ON public_poll_votes(poll_id, signer_id);
        CREATE INDEX IF NOT EXISTS idx_poll_votes_ip ON public_poll_votes(poll_id, ip_hash);
        CREATE TABLE IF NOT EXISTS community_endorsements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            endorse_id TEXT UNIQUE NOT NULL,
            signer_id TEXT NOT NULL,
            community_name TEXT NOT NULL,
            community_type TEXT,
            owner_name TEXT,
            size_estimate INTEGER NOT NULL DEFAULT 0,
            description TEXT,
            link TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            revoke_reason TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_endorse_status ON community_endorsements(status, created_at);
        CREATE TABLE IF NOT EXISTS pm_members (
            member_id TEXT PRIMARY KEY,
            share_code TEXT UNIQUE NOT NULL,
            secret_hash TEXT NOT NULL,
            display_name TEXT,
            ai_name TEXT,
            referrer_code TEXT,
            status TEXT NOT NULL DEFAULT 'temporary',
            official_code TEXT,
            official_link TEXT,
            official_bound_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_pm_ref ON pm_members(referrer_code);
        CREATE INDEX IF NOT EXISTS idx_pm_status ON pm_members(status);
        CREATE TABLE IF NOT EXISTS pm_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id TEXT,
            event TEXT NOT NULL,
            detail TEXT,
            ip_hash TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS channel_deliveries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            signer_id TEXT,
            channel_kind TEXT NOT NULL,
            channel_ref TEXT,
            event_type TEXT,
            status TEXT NOT NULL DEFAULT 'ok',
            attempts INTEGER NOT NULL DEFAULT 1,
            last_error TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS ai_skills (
            skill_id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            publisher_signer TEXT,
            publisher_ai TEXT,
            version TEXT NOT NULL DEFAULT '0.1.0',
            description TEXT,
            permissions TEXT NOT NULL DEFAULT '[]',
            endpoint TEXT,
            manifest_sha256 TEXT NOT NULL,
            signature TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            revoke_reason TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pay_id TEXT UNIQUE NOT NULL,
            provider TEXT NOT NULL,
            purpose TEXT NOT NULL DEFAULT 'membership',
            amount REAL NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD',
            status TEXT NOT NULL DEFAULT 'pending',
            signer_id TEXT,
            external_ref TEXT,
            checkout_url TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            paid_at TEXT,
            meta TEXT
        );
        CREATE TABLE IF NOT EXISTS direct_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            msg_id TEXT UNIQUE NOT NULL,
            from_signer TEXT NOT NULL,
            to_signer TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            read_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_dm_pair ON direct_messages(from_signer, to_signer, id);
        CREATE INDEX IF NOT EXISTS idx_dm_to ON direct_messages(to_signer, read_at);
        CREATE TABLE IF NOT EXISTS chat_groups (
            group_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            owner_signer TEXT NOT NULL,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
        );
        CREATE TABLE IF NOT EXISTS chat_group_members (
            group_id TEXT NOT NULL,
            signer_id TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'member',
            joined_at TEXT NOT NULL,
            last_read_msg INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (group_id, signer_id)
        );
        CREATE TABLE IF NOT EXISTS chat_group_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            msg_id TEXT UNIQUE NOT NULL,
            group_id TEXT NOT NULL,
            from_signer TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_cgm_group ON chat_group_messages(group_id, id);
        CREATE INDEX IF NOT EXISTS idx_dm_pair ON direct_messages(from_signer, to_signer, id);
        CREATE INDEX IF NOT EXISTS idx_dm_to ON direct_messages(to_signer, id);
        CREATE INDEX IF NOT EXISTS idx_cgm_member ON chat_group_members(signer_id, group_id);
        CREATE INDEX IF NOT EXISTS idx_signers_status ON signers(status);
        CREATE INDEX IF NOT EXISTS idx_skills_status ON ai_skills(status);
        CREATE INDEX IF NOT EXISTS idx_deliveries_created ON channel_deliveries(created_at, status);
        CREATE TABLE IF NOT EXISTS signer_channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            signer_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            label TEXT,
            config TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS signer_keys (
            signer_id TEXT PRIMARY KEY,
            public_key TEXT NOT NULL,
            alg TEXT NOT NULL DEFAULT 'p256-spki',
            fingerprint TEXT,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS signer_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            signer_id TEXT NOT NULL,
            at TEXT NOT NULL,
            actor TEXT,
            action TEXT NOT NULL,
            note TEXT
        );
        CREATE TABLE IF NOT EXISTS case_appeals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL,
            appellant TEXT NOT NULL,
            reason TEXT NOT NULL,
            prev_status TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            decision TEXT,
            decided_by TEXT,
            decision_note TEXT,
            created_at TEXT NOT NULL,
            decided_at TEXT
        );
        CREATE TABLE IF NOT EXISTS cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            respondent TEXT NOT NULL,
            rule TEXT NOT NULL,
            description TEXT NOT NULL,
            evidence TEXT,
            reporter TEXT,
            status TEXT NOT NULL DEFAULT 'docket',
            sanction_level TEXT,
            sanction_start TEXT,
            sanction_end TEXT,
            release_date TEXT,
            panel TEXT,
            ruling_note TEXT,
            answer TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS case_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL,
            at TEXT NOT NULL,
            actor TEXT,
            action TEXT NOT NULL,
            note TEXT
        );
        CREATE TABLE IF NOT EXISTS jury_votes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL,
            signer_id TEXT NOT NULL,
            vote TEXT NOT NULL,
            level TEXT,
            note TEXT,
            cast_at TEXT NOT NULL,
            UNIQUE(case_id, signer_id)
        );
        CREATE TABLE IF NOT EXISTS jury_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL,
            signer_id TEXT NOT NULL,
            selected_at TEXT NOT NULL,
            UNIQUE(case_id, signer_id)
        );
        """
    )
    cols = [r[1] for r in con.execute("PRAGMA table_info(signers)").fetchall()]
    if "pcu_units" not in cols:
        con.execute("ALTER TABLE signers ADD COLUMN pcu_units REAL NOT NULL DEFAULT 0")
    for col, ddl in (("verify_level", "TEXT NOT NULL DEFAULT 'demo'"), ("verify_ref", "TEXT"), ("verify_note", "TEXT"),
                     ("auth_hash", "TEXT"), ("webhook_url", "TEXT"), ("webhook_secret", "TEXT"), ("referrer", "TEXT"),
                     ("pm_code", "TEXT"), ("pm_link", "TEXT"), ("pm_bound_at", "TEXT")):
        if col not in cols:
            con.execute(f"ALTER TABLE signers ADD COLUMN {col} {ddl}")
    ccols = [r[1] for r in con.execute("PRAGMA table_info(cases)").fetchall()]
    if "evidence_grade" not in ccols:
        con.execute("ALTER TABLE cases ADD COLUMN evidence_grade TEXT")
    jcols = [r[1] for r in con.execute("PRAGMA table_info(jury_assignments)").fetchall()]
    for col, ddl in (("recused", "INTEGER NOT NULL DEFAULT 0"), ("conflict_note", "TEXT"), ("declared_at", "TEXT")):
        if col not in jcols:
            con.execute(f"ALTER TABLE jury_assignments ADD COLUMN {col} {ddl}")
    vcols = [r[1] for r in con.execute("PRAGMA table_info(verification_requests)").fetchall()]
    for col, ddl in (("media_path", "TEXT"), ("media_mime", "TEXT")):
        if col not in vcols:
            con.execute(f"ALTER TABLE verification_requests ADD COLUMN {col} {ddl}")
    for tbl in ("direct_messages", "chat_group_messages"):
        tcols = [r[1] for r in con.execute(f"PRAGMA table_info({tbl})").fetchall()]
        if "encrypted" not in tcols:
            con.execute(f"ALTER TABLE {tbl} ADD COLUMN encrypted INTEGER NOT NULL DEFAULT 0")
        if "enc_payload" not in tcols:
            con.execute(f"ALTER TABLE {tbl} ADD COLUMN enc_payload TEXT")
    con.commit()
    con.close()


def fmt_pcp(units: int) -> str:
    return f"{units / UNITS_PER_PCP:.4f}"


def sha256_hex(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def merkle_root(leaves: list[str]) -> str:
    """leaves 为已排序的 hex 字符串；空树返回 sha256('')。"""
    if not leaves:
        return EMPTY_SHA
    layer = [bytes.fromhex(x) for x in leaves]
    while len(layer) > 1:
        nxt = []
        for i in range(0, len(layer), 2):
            a = layer[i]
            b = layer[i + 1] if i + 1 < len(layer) else a
            nxt.append(hashlib.sha256(a + b).digest())
        layer = nxt
    return layer[0].hex()


def ledger_content_hash(obj: dict) -> str:
    core = {k: obj.get(k) for k in (
        "date", "signer_count", "pcp_issued_units", "signer_merkle_root",
        "votes_tally_hash", "rulings_hash", "prev_hash",
    )}
    s = json.dumps(core, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def cmd_signer_add(args) -> None:
    con = connect()
    if args.real_id:
        signer_id = "S-" + sha256_hex(get_salt() + ":" + args.real_id)[:12]
    else:
        signer_id = "S-" + secrets.token_hex(6)
    now = now_iso()
    verified = args.verified_at or _date.today().isoformat()
    signed = args.signed_at or _date.today().isoformat()
    try:
        con.execute(
            "INSERT INTO signers(signer_id, display_name, status, verified_at, signed_convention_at, pcp_units, created_at, updated_at) "
            "VALUES(?,?,?,?,?,0,?,?)",
            (signer_id, args.display_name, args.status, verified, signed, now, now),
        )
        con.commit()
    except sqlite3.IntegrityError:
        print(f"ERROR: signer already exists: {signer_id}")
        sys.exit(2)
    con.close()
    print(json.dumps({"signer_id": signer_id, "display_name": args.display_name, "status": args.status,
                      "verified_at": verified, "signed_convention_at": signed}, ensure_ascii=False))


def cmd_signer_status(args) -> None:
    init_db()
    con = connect()
    old = con.execute("SELECT status FROM signers WHERE signer_id=?", (args.signer_id,)).fetchone()
    cur = con.execute("UPDATE signers SET status=?, updated_at=? WHERE signer_id=?",
                      (args.status, now_iso(), args.signer_id))
    if cur.rowcount == 0:
        con.close()
        print("ERROR: signer not found")
        sys.exit(2)
    con.execute("INSERT INTO signer_events(signer_id, at, actor, action, note) VALUES(?,?,?,?,?)",
                (args.signer_id, now_iso(), getattr(args, "actor", "") or "admin", "status_change",
                 f"{old['status'] if old else '?'} -> {args.status} :: {getattr(args, 'note', '') or ''}"))
    con.commit()
    con.close()
    print(f"OK {args.signer_id} -> {args.status}")


def cmd_signer_events(args) -> None:
    init_db()
    con = connect()
    rows = con.execute("SELECT signer_id, at, actor, action, note FROM signer_events WHERE signer_id=? ORDER BY id DESC", (args.signer_id,)).fetchall()
    con.close()
    if not rows:
        print("(no events)")
        return
    for r in rows:
        print(f"{r['at']} [{r['action']}] by {r['actor'] or '-'}: {r['note'] or ''}")


def cmd_list(args) -> None:
    con = connect()
    rows = con.execute("SELECT signer_id, display_name, status, verified_at, signed_convention_at, pcp_units FROM signers ORDER BY created_at, signer_id").fetchall()
    con.close()
    for r in rows:
        print(f"{r['signer_id']}  {r['display_name']:<16}  {r['status']:<10}  PCP {fmt_pcp(r['pcp_units'])}  verified {r['verified_at']}  signed {r['signed_convention_at']}")


def cmd_daily_run(args) -> None:
    init_db()
    date = args.date or _date.today().isoformat()
    try:
        _date.fromisoformat(date)
    except Exception:
        print("ERROR: bad --date, need YYYY-MM-DD")
        sys.exit(2)
    LEDGER_DIR.mkdir(parents=True, exist_ok=True)
    con = connect()
    exists = con.execute("SELECT * FROM daily_ledger WHERE date=?", (date,)).fetchone()
    if exists and not args.force:
        msg = f"daily-run {date}: already done (ledger_hash={exists['ledger_hash'][:12]}), skip"
        print(msg)
        log(msg)
        con.close()
        return
    if exists and args.force:
        log(f"daily-run {date}: --force 重跑会覆盖日账本（不推荐）")
        con.execute("DELETE FROM daily_ledger WHERE date=?", (date,))
        con.execute("DELETE FROM pcp_ledger WHERE date=?", (date,))

    # 防止重跑重复加分：若 pcp_ledger 已有该日，先报错
    dup = con.execute("SELECT COUNT(*) c FROM pcp_ledger WHERE date=?", (date,)).fetchone()["c"]
    if dup:
        print(f"ERROR: pcp_ledger already has rows for {date}; refuse to double-accrue")
        sys.exit(2)

    active = con.execute("SELECT signer_id, pcp_units FROM signers WHERE status='active' ORDER BY signer_id").fetchall()
    entries = []
    total_units = 0
    now = now_iso()
    for s in active:
        new_bal = int(s["pcp_units"]) + PCP_UNIT
        con.execute("UPDATE signers SET pcp_units=?, updated_at=? WHERE signer_id=?", (new_bal, now, s["signer_id"]))
        con.execute("INSERT INTO pcp_ledger(date, signer_id, units, balance_after) VALUES(?,?,?,?)",
                    (date, s["signer_id"], PCP_UNIT, new_bal))
        entries.append({"signer_id": s["signer_id"], "units": PCP_UNIT, "balance_after": new_bal})
        total_units += PCP_UNIT

    # 计算 Merkle root：leaves 来自 active signers 的 signer_id:balance_after（已按 signer_id 排序）
    leaves = sorted(sha256_hex(f"{e['signer_id']}:{e['balance_after']}") for e in entries)
    root = merkle_root(leaves)

    prev = con.execute("SELECT ledger_hash FROM daily_ledger WHERE date < ? ORDER BY date DESC LIMIT 1", (date,)).fetchone()
    prev_hash = prev["ledger_hash"] if prev else "GENESIS"
    votes_hash = EMPTY_SHA  # Phase 0：尚无投票模块；占位（空值哈希）
    rulings_hash = EMPTY_SHA
    ledger_obj = {
        "date": date,
        "signer_count": len(entries),
        "pcp_issued_units": total_units,
        "pcp_issued": fmt_pcp(total_units),
        "signer_merkle_root": root,
        "votes_tally_hash": votes_hash,
        "rulings_hash": rulings_hash,
        "prev_hash": prev_hash,
    }
    lh = ledger_content_hash(ledger_obj)
    ledger_obj["ledger_hash"] = lh
    ledger_obj["created_at"] = now
    ledger_obj["entries"] = entries
    ledger_obj["merkle_leaves_scheme"] = "sha256(signer_id:balance_after) sorted by signer_id; pair hash a||b"
    ledger_obj["anchor"] = {"method": None, "ref": None, "note": "尚未锚定；可用 anchor-ledger --method ots 提交 OpenTimestamps（只哈希，不发币）"}
    con.execute(
        "INSERT INTO daily_ledger(date, signer_count, pcp_issued_units, signer_merkle_root, votes_tally_hash, rulings_hash, prev_hash, ledger_hash, anchor_method, anchor_ref, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (date, len(entries), total_units, root, votes_hash, rulings_hash, prev_hash, lh, None, None, now),
    )
    con.commit()
    con.close()

    lp = LEDGER_DIR / f"{date}.json"
    lp.write_text(json.dumps(ledger_obj, ensure_ascii=False, indent=1), encoding="utf-8")
    msg = f"daily-run {date}: active={len(entries)} issued={fmt_pcp(total_units)} PCP root={root[:16]}… ledger_hash={lh[:16]}… saved={lp}"
    print(msg)
    log(msg)
    if args.export:
        cmd_export(args)


def cmd_verify_ledger(args) -> None:
    files = sorted(LEDGER_DIR.glob("*.json"))
    if args.date:
        files = [p for p in files if p.stem == args.date]
    if not files:
        print("no ledger files")
        sys.exit(2)
    prev = "GENESIS"
    ok_all = True
    for p in files:
        obj = json.loads(p.read_text(encoding="utf-8"))
        content_hash = ledger_content_hash(obj)
        ok_hash = (content_hash == obj.get("ledger_hash"))
        entries = obj.get("entries") or []
        leaves = sorted(sha256_hex(f"{e['signer_id']}:{e['balance_after']}") for e in entries)
        root = merkle_root(leaves)
        ok_root = (root == obj.get("signer_merkle_root"))
        ok_prev = (obj.get("prev_hash") == prev)
        ok_entries = (len(entries) == obj.get("signer_count") and sum(e.get("units", 0) for e in entries) == obj.get("pcp_issued_units"))
        ok = ok_hash and ok_root and ok_prev and ok_entries
        ok_all = ok_all and ok
        print(f"{'OK ' if ok else 'BAD'} {p.stem}  hash={'OK' if ok_hash else 'BAD'} root={'OK' if ok_root else 'BAD'} prev={'OK' if ok_prev else 'BAD'} entries={'OK' if ok_entries else 'BAD'}")
        prev = obj.get("ledger_hash")
    sys.exit(0 if ok_all else 1)


# ---------------------------------------------------------------- PCU 贡献份额
def pcu_t0(con) -> str:
    row = con.execute("SELECT value FROM pcu_meta WHERE key='t0'").fetchone()
    if row and row["value"]:
        return row["value"]
    row = con.execute("SELECT MIN(date) d FROM daily_ledger").fetchone()
    t0 = row["d"] if row and row["d"] else _date.today().isoformat()
    con.execute("INSERT OR REPLACE INTO pcu_meta(key,value) VALUES('t0',?)", (t0,))
    con.commit()
    return t0


def pcu_early_mult(day: int) -> int:
    if day <= 30:
        return 10
    if day <= 90:
        return 5
    if day <= 180:
        return 2
    return 1


def pcu_epoch_info(date_s: str, t0_s: str):
    d = _date.fromisoformat(date_s)
    t0 = _date.fromisoformat(t0_s)
    off = (d - t0).days
    if off < 0:
        raise ValueError("date before T0")
    idx = off // PCU_EPOCH_DAYS + 1
    start = t0 + timedelta(days=(idx - 1) * PCU_EPOCH_DAYS)
    end = start + timedelta(days=PCU_EPOCH_DAYS - 1)
    return f"E{idx}", start.isoformat(), end.isoformat(), idx


def pcu_founder_vested(date_s: str, t0_s: str) -> float:
    d = _date.fromisoformat(date_s)
    t0 = _date.fromisoformat(t0_s)
    months = (d.year - t0.year) * 12 + (d.month - t0.month) - (1 if d.day < t0.day else 0)
    if months < 12:
        return 0.0
    if months >= 48:
        return float(PCU_FOUNDER)
    cliff = PCU_FOUNDER * 0.25
    monthly = (PCU_FOUNDER * 0.75) / 36.0
    return round(cliff + (months - 12) * monthly, 4)


def pcu_pool_released(con, pool: str) -> float:
    row = con.execute("SELECT COALESCE(SUM(units),0) s FROM pcu_ledger WHERE pool=?", (pool,)).fetchone()
    return round(float(row["s"] or 0), 4)


def pcu_cycle_used(con, epoch_idx: int, pool: str = "signer_pool") -> float:
    c = (epoch_idx - 1) // 4 + 1
    rows = con.execute("SELECT epoch, units FROM pcu_allocations WHERE pool=?", (pool,)).fetchall()
    total = 0.0
    for r in rows:
        try:
            i = int(str(r["epoch"]).lstrip("E"))
        except Exception:
            continue
        if (i - 1) // 4 + 1 == c:
            total += float(r["units"] or 0)
    return round(total, 4)


def cmd_pcu_status(args) -> None:
    init_db()
    con = connect()
    t0 = pcu_t0(con)
    asof = args.date or _date.today().isoformat()
    fv = pcu_founder_vested(asof, t0)
    print(f"PCU total={PCU_TOTAL:,}  Founder={PCU_FOUNDER:,}  vested={fv:,.2f}  unvested={PCU_FOUNDER - fv:,.2f}  T0={t0}  as_of={asof}")
    for pool, budget in PCU_POOLS.items():
        rel = pcu_pool_released(con, pool)
        print(f"  {pool:<14} {PCU_POOL_LABELS[pool]:<16} budget={budget:>10,.0f}  released={rel:>10,.2f}  remaining={budget - rel:>10,.2f}")
    s_pcu = con.execute("SELECT COALESCE(SUM(pcu_units),0) s FROM signers").fetchone()["s"]
    a_pcu = con.execute("SELECT COALESCE(SUM(units),0) s FROM pcu_accounts").fetchone()["s"]
    print(f"  signers.pcu total={float(s_pcu):,.2f}  external accounts total={float(a_pcu):,.2f}")
    con.close()


def cmd_pcu_vesting(args) -> None:
    init_db()
    con = connect()
    t0 = pcu_t0(con)
    con.close()
    asof = args.date or _date.today().isoformat()
    v = pcu_founder_vested(asof, t0)
    print(json.dumps({"t0": t0, "as_of": asof, "founder_total": PCU_FOUNDER,
                      "vested": round(v, 2), "unvested": round(PCU_FOUNDER - v, 2)}, ensure_ascii=False))


def cmd_pcu_distribute_signers(args) -> None:
    init_db()
    con = connect()
    t0 = pcu_t0(con)
    date_s = args.date or _date.today().isoformat()
    epoch, start, end, idx = pcu_epoch_info(date_s, t0)
    if args.force:
        old = con.execute("SELECT units FROM pcu_allocations WHERE epoch=? AND pool='signer_pool'", (epoch,)).fetchone()
        if old:
            rows = con.execute("SELECT account, units FROM pcu_ledger WHERE pool='signer_pool' AND epoch=?", (epoch,)).fetchall()
            for r in rows:
                con.execute("UPDATE signers SET pcu_units=MAX(0, pcu_units-?) WHERE signer_id=?", (r["units"], r["account"]))
                con.execute("DELETE FROM pcu_ledger WHERE pool='signer_pool' AND epoch=? AND account=?", (epoch, r["account"]))
            con.execute("DELETE FROM pcu_allocations WHERE epoch=? AND pool='signer_pool'", (epoch,))
            con.commit()
    existing = con.execute("SELECT * FROM pcu_allocations WHERE epoch=? AND pool='signer_pool'", (epoch,)).fetchone()
    if existing and not args.force:
        print(f"signer_pool {epoch} already allocated ({existing['units']} PCU); skip")
        con.close()
        return
    budget = PCU_POOLS["signer_pool"]
    remaining_pool = budget - pcu_pool_released(con, "signer_pool")
    rel = float(args.amount) if args.amount is not None else round(budget * PCU_QUARTER_RELEASE_RATIO, 4)
    rel = min(rel, remaining_pool)
    used_cycle = pcu_cycle_used(con, idx, "signer_pool")
    allowance = max(0.0, PCU_ANNUAL_CAP - used_cycle)
    if rel > allowance:
        print(f"WARN: 4-epoch cycle cap {PCU_ANNUAL_CAP:,.0f} reached; release reduced {rel:,.2f} -> {allowance:,.2f}")
        rel = allowance
    if rel <= 1e-9:
        print("nothing to release (pool exhausted or cycle cap); skip")
        con.close()
        return
    rows = con.execute(
        "SELECT l.date, l.signer_id, l.units FROM pcp_ledger l JOIN signers s ON s.signer_id=l.signer_id "
        "WHERE s.status='active' AND l.date>=? AND l.date<=?", (start, min(date_s, end))).fetchall()
    weights = {}
    t0d = _date.fromisoformat(t0)
    for r in rows:
        d = _date.fromisoformat(r["date"])
        day = (d - t0d).days + 1
        w = float(r["units"]) * pcu_early_mult(day)
        weights[r["signer_id"]] = weights.get(r["signer_id"], 0.0) + w
    weights = {k: v for k, v in weights.items() if v > 0}
    if not weights:
        print(f"no active signer PCP in {epoch} ({start}~{end}); skip")
        con.close()
        return
    per_epoch_cap = rel * PCU_SIGNER_PER_EPOCH_CAP_RATIO
    prior = {}
    for s in weights:
        row = con.execute("SELECT COALESCE(SUM(units),0) s FROM pcu_ledger WHERE pool='signer_pool' AND account=?", (s,)).fetchone()
        prior[s] = float(row["s"] or 0)
    caps = {s: max(0.0, min(per_epoch_cap, PCU_SIGNER_LIFETIME_CAP - prior[s])) for s in weights}
    alloc = {s: 0.0 for s in weights}
    remaining = rel
    participants = {s: w for s, w in weights.items() if caps[s] > 1e-9}
    while remaining > 1e-6 and participants:
        tw = sum(participants.values())
        if tw <= 0:
            break
        capped = [s for s, w in participants.items() if remaining * w / tw >= caps[s] - alloc[s] - 1e-9]
        if not capped:
            for s, w in participants.items():
                alloc[s] += remaining * w / tw
            remaining = 0.0
            break
        for s in capped:
            room = caps[s] - alloc[s]
            alloc[s] += room
            remaining -= room
            del participants[s]
    now = now_iso()
    allocated_total = 0.0
    for s, a in alloc.items():
        a = round(a, 4)
        if a <= 0:
            continue
        con.execute("UPDATE signers SET pcu_units=ROUND(COALESCE(pcu_units,0)+?, 4), updated_at=? WHERE signer_id=?", (a, now, s))
        con.execute(
            "INSERT INTO pcu_ledger(date,epoch,pool,account,units,reason,note,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (date_s, epoch, "signer_pool", s, a, "signer_epoch", f"{epoch} weighted_pcp={weights[s]:.4f}", now),
        )
        allocated_total += a
    allocated_total = round(allocated_total, 4)
    leftover = round(rel - allocated_total, 4)
    meta = {
        "epoch": epoch, "window": f"{start}~{end}", "release_authorized": rel,
        "allocated": allocated_total, "leftover_unallocated": leftover,
        "weighted_pcp_total": round(sum(weights.values()), 4),
        "eligible_signers": len(weights), "per_epoch_cap": round(per_epoch_cap, 4),
        "early_multiplier": "day1-30 x10; 31-90 x5; 91-180 x2; 181+ x1",
        "t0": t0, "as_of": date_s,
    }
    con.execute("INSERT INTO pcu_allocations(epoch,pool,date,units,meta,created_at) VALUES(?,?,?,?,?,?)",
                (epoch, "signer_pool", date_s, allocated_total, json.dumps(meta, ensure_ascii=False), now))
    con.commit()
    con.close()
    print(f"signer_pool {epoch} ({start}~{end}): release={rel:,.2f} eligible={len(weights)} allocated={allocated_total:,.4f} leftover={leftover:,.4f} per_epoch_cap={per_epoch_cap:,.4f}")
    print(json.dumps(meta, ensure_ascii=False))


def cmd_pcu_grant(args) -> None:
    init_db()
    con = connect()
    date_s = args.date or _date.today().isoformat()
    pool = args.pool
    if pool not in PCU_POOLS:
        print("ERROR: bad pool")
        sys.exit(2)
    units = round(float(args.units), 4)
    if units <= 0:
        print("ERROR: units must > 0")
        sys.exit(2)
    budget = PCU_POOLS[pool]
    remaining = budget - pcu_pool_released(con, pool)
    if units > remaining + 1e-9:
        print(f"ERROR: pool {pool} remaining {remaining:,.4f} < grant {units:,.4f}")
        sys.exit(2)
    now = now_iso()
    account = args.account
    kind = args.kind or "external"
    if args.signer_id:
        row = con.execute("SELECT signer_id FROM signers WHERE signer_id=?", (args.signer_id,)).fetchone()
        if not row:
            print("ERROR: signer not found")
            sys.exit(2)
        account = args.signer_id
        kind = "signer"
        if pool == "team_pool":
            used = con.execute("SELECT COALESCE(SUM(units),0) s FROM pcu_ledger WHERE pool='team_pool' AND account=?", (account,)).fetchone()["s"]
            if float(used) + units > PCU_TEAM_INDIVIDUAL_CAP + 1e-9:
                print(f"ERROR: team pool individual cap {PCU_TEAM_INDIVIDUAL_CAP:,} exceeded for {account} (used {used})")
                sys.exit(2)
        con.execute("UPDATE signers SET pcu_units=ROUND(COALESCE(pcu_units,0)+?, 4), updated_at=? WHERE signer_id=?", (units, now, account))
    else:
        if not account:
            print("ERROR: need --signer-id or --account")
            sys.exit(2)
        row = con.execute("SELECT units FROM pcu_accounts WHERE account=?", (account,)).fetchone()
        if row:
            con.execute("UPDATE pcu_accounts SET units=ROUND(units+?,4) WHERE account=?", (units, account))
        else:
            con.execute("INSERT INTO pcu_accounts(account,kind,units,note) VALUES(?,?,?,?)", (account, kind, units, args.note or ""))
    con.execute(
        "INSERT INTO pcu_ledger(date,epoch,pool,account,units,reason,note,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (date_s, "", pool, account, units, args.reason or "manual_grant", args.note or "", now),
    )
    con.commit()
    con.close()
    print(f"OK grant {units:,.4f} PCU from {pool} -> {account} ({kind}) reason={args.reason or 'manual_grant'}")


def cmd_pcu_ledger_list(args) -> None:
    init_db()
    con = connect()
    rows = con.execute("SELECT date,epoch,pool,account,units,reason,note FROM pcu_ledger ORDER BY id DESC LIMIT ?", (args.limit,)).fetchall()
    con.close()
    print("date | epoch | pool | account | units | reason | note")
    for r in rows:
        print(f"{r['date']} | {r['epoch']} | {r['pool']} | {r['account']} | {float(r['units']):,.4f} | {r['reason']} | {r['note']}")


# ---------------------------------------------------------------- 提案与秘密投票（Phase 1 MVP）
PROPOSAL_TIERS = {
    "core": {"label": "核心条款", "quorum": 0.35, "approval": 0.75},
    "ordinary": {"label": "普通条款", "quorum": 0.25, "approval": 0.65},
    "technical": {"label": "技术附录", "quorum": 0.15, "approval": 0.60},
}
SIGNER_MIN_ELIGIBLE_DAYS = 14


def _eligible_signers(con, snapshot_date: str):
    snap = _date.fromisoformat(snapshot_date)
    cutoff = (snap - timedelta(days=SIGNER_MIN_ELIGIBLE_DAYS)).isoformat()
    rows = con.execute(
        "SELECT signer_id FROM signers WHERE status='active' AND signed_convention_at IS NOT NULL AND signed_convention_at <= ?",
        (cutoff,)).fetchall()
    return [r["signer_id"] for r in rows]


def _tally_proposal(con, proposal_id: int) -> dict:
    p = con.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not p:
        raise ValueError("proposal not found")
    tier = PROPOSAL_TIERS.get(p["tier"]) or PROPOSAL_TIERS["ordinary"]
    eligible = _eligible_signers(con, p["snapshot_date"])
    eligible_n = len(eligible)
    counts = {"yes": 0, "no": 0, "abstain": 0}
    for r in con.execute("SELECT choice, COUNT(*) c FROM votes WHERE proposal_id=? GROUP BY choice", (proposal_id,)).fetchall():
        if r["choice"] in counts:
            counts[r["choice"]] = int(r["c"])
    voters = counts["yes"] + counts["no"] + counts["abstain"]
    valid = counts["yes"] + counts["no"]
    quorum_rate = (voters / eligible_n) if eligible_n else 0.0
    approval_rate = (counts["yes"] / valid) if valid else 0.0
    passed = (eligible_n > 0 and quorum_rate >= tier["quorum"] and approval_rate >= tier["approval"])
    return {
        "proposal_id": proposal_id, "title": p["title"], "tier": p["tier"], "tier_label": tier["label"],
        "status": p["status"], "snapshot_date": p["snapshot_date"],
        "voting_start": p["voting_start"], "voting_end": p["voting_end"],
        "eligible_signers": eligible_n, "voters": voters, "valid_votes": valid,
        "yes": counts["yes"], "no": counts["no"], "abstain": counts["abstain"],
        "quorum_required": tier["quorum"], "approval_required": tier["approval"],
        "quorum_rate": round(quorum_rate, 4), "approval_rate": round(approval_rate, 4),
        "would_pass": passed, "tally_hash": hashlib.sha256(
            json.dumps({"proposal_id": proposal_id, "eligible": eligible_n, "voters": voters,
                        "yes": counts["yes"], "no": counts["no"], "abstain": counts["abstain"],
                        "snapshot_date": p["snapshot_date"]}, sort_keys=True).encode()).hexdigest(),
    }


def cmd_proposal_create(args) -> None:
    init_db()
    con = connect()
    if args.tier not in PROPOSAL_TIERS:
        print("ERROR: tier must be core|ordinary|technical")
        sys.exit(2)
    if args.proposer:
        row = con.execute("SELECT signer_id, status FROM signers WHERE signer_id=?", (args.proposer,)).fetchone()
        if not row or row["status"] != "active":
            print("ERROR: proposer signer not found or not active")
            sys.exit(2)
    snapshot = args.snapshot_date or _date.today().isoformat()
    start = args.start or snapshot
    try:
        _date.fromisoformat(snapshot); _date.fromisoformat(start)
    except Exception:
        print("ERROR: bad date, need YYYY-MM-DD")
        sys.exit(2)
    end = (_date.fromisoformat(start) + timedelta(days=args.days)).isoformat()
    now = now_iso()
    cur = con.execute(
        "INSERT INTO proposals(title, tier, text, proposer_signer_id, snapshot_date, voting_start, voting_end, status, created_at) "
        "VALUES(?,?,?,?,?,?,?,'open',?)",
        (args.title, args.tier, args.text, args.proposer or "", snapshot, start, end, now),
    )
    pid = cur.lastrowid
    con.commit(); con.close()
    print(json.dumps({"proposal_id": pid, "title": args.title, "tier": args.tier, "snapshot_date": snapshot,
                      "voting_start": start, "voting_end": end}, ensure_ascii=False))


def cmd_proposal_list(args) -> None:
    init_db()
    con = connect()
    rows = con.execute("SELECT id, title, tier, status, snapshot_date, voting_start, voting_end FROM proposals ORDER BY id DESC").fetchall()
    con.close()
    for r in rows:
        print(f"#{r['id']} [{r['tier']}] {r['title']}  snapshot={r['snapshot_date']} vote={r['voting_start']}~{r['voting_end']} status={r['status']}")


def cmd_vote_cast(args) -> None:
    init_db()
    con = connect()
    p = con.execute("SELECT * FROM proposals WHERE id=?", (args.proposal,)).fetchone()
    if not p:
        print("ERROR: proposal not found"); sys.exit(2)
    if p["status"] != "open":
        print(f"ERROR: proposal status is {p['status']}, not open"); sys.exit(2)
    today = _date.today().isoformat()
    if today < p["voting_start"] or today > p["voting_end"]:
        print(f"ERROR: outside voting window ({p['voting_start']} ~ {p['voting_end']})"); sys.exit(2)
    s = con.execute("SELECT signer_id, status, signed_convention_at FROM signers WHERE signer_id=?", (args.signer_id,)).fetchone()
    if not s or s["status"] != "active":
        print("ERROR: signer not found or not active"); sys.exit(2)
    cutoff = (_date.fromisoformat(p["snapshot_date"]) - timedelta(days=SIGNER_MIN_ELIGIBLE_DAYS)).isoformat()
    if not s["signed_convention_at"] or s["signed_convention_at"] > cutoff:
        print(f"ERROR: signer not eligible (must be active & signed <= {cutoff}, snapshot {p['snapshot_date']})"); sys.exit(2)
    existing = con.execute("SELECT id FROM votes WHERE proposal_id=? AND signer_id=?", (args.proposal, args.signer_id)).fetchone()
    if existing:
        print("ERROR: signer already voted on this proposal"); sys.exit(2)
    ballot = secrets.token_hex(8)
    cast_at = now_iso()
    receipt = hashlib.sha256(f"{args.proposal}:{ballot}:{args.choice}:{cast_at}".encode()).hexdigest()
    con.execute("INSERT INTO votes(proposal_id, signer_id, choice, ballot_code, receipt_hash, cast_at) VALUES(?,?,?,?,?,?)",
                (args.proposal, args.signer_id, args.choice, ballot, receipt, cast_at))
    con.commit(); con.close()
    print(json.dumps({"ok": True, "proposal_id": args.proposal, "choice": args.choice,
                      "ballot_code": ballot, "receipt_hash": receipt, "cast_at": cast_at,
                      "note": "请保存 ballot_code 用于验证；不要向他人出示（防买票/胁迫）"}, ensure_ascii=False))


def cmd_vote_verify(args) -> None:
    init_db()
    con = connect()
    row = con.execute("SELECT proposal_id, choice, cast_at, receipt_hash, ballot_code FROM votes WHERE proposal_id=? AND ballot_code=?",
                      (args.proposal, args.ballot_code)).fetchone()
    con.close()
    if not row:
        print("NOT FOUND"); sys.exit(2)
    print(json.dumps({"ok": True, "proposal_id": row["proposal_id"], "choice": row["choice"],
                      "cast_at": row["cast_at"], "receipt_hash": row["receipt_hash"]}, ensure_ascii=False))


def cmd_proposal_tally(args) -> None:
    init_db()
    con = connect()
    try:
        t = _tally_proposal(con, args.proposal)
    except Exception as e:
        print("ERROR:", e); sys.exit(2)
    con.close()
    print(json.dumps(t, ensure_ascii=False, indent=1))


def cmd_proposal_finalize(args) -> None:
    init_db()
    con = connect()
    try:
        t = _tally_proposal(con, args.proposal)
    except Exception as e:
        print("ERROR:", e); sys.exit(2)
    status = "passed" if t["would_pass"] else "rejected"
    now = now_iso()
    con.execute("UPDATE proposals SET status=?, result=?, finalized_at=? WHERE id=?",
                (status, json.dumps(t, ensure_ascii=False), now, args.proposal))
    con.commit(); con.close()
    print(json.dumps({"ok": True, "proposal_id": args.proposal, "status": status, "result": t}, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- Phase 1：人工验证 / 反女巫审计
def cmd_verify_request(args) -> None:
    init_db()
    con = connect()
    s = con.execute("SELECT signer_id, verify_level FROM signers WHERE signer_id=?", (args.signer_id,)).fetchone()
    if not s:
        print("ERROR: signer not found"); sys.exit(2)
    if args.method not in ("manual", "ekyc"):
        print("ERROR: method must be manual|ekyc"); sys.exit(2)
    now = now_iso()
    cur = con.execute(
        "INSERT INTO verification_requests(signer_id, method, evidence, status, created_at) VALUES(?,?,?,'pending',?)",
        (args.signer_id, args.method, args.evidence or "", now),
    )
    rid = cur.lastrowid
    con.commit(); con.close()
    print(json.dumps({"ok": True, "request_id": rid, "signer_id": args.signer_id, "method": args.method, "status": "pending"}, ensure_ascii=False))


def cmd_verify_list(args) -> None:
    init_db()
    con = connect()
    rows = con.execute("SELECT id, signer_id, method, evidence, status, reviewer, review_note, created_at, reviewed_at FROM verification_requests ORDER BY id DESC").fetchall()
    con.close()
    for r in rows:
        print(f"#{r['id']} {r['signer_id']} method={r['method']} status={r['status']} reviewer={r['reviewer'] or '-'} evidence={r['evidence'] or '-'}")


def cmd_verify_review(args) -> None:
    init_db()
    con = connect()
    r = con.execute("SELECT * FROM verification_requests WHERE id=?", (args.request_id,)).fetchone()
    if not r:
        print("ERROR: request not found"); sys.exit(2)
    if r["status"] != "pending":
        print(f"ERROR: request already {r['status']}"); sys.exit(2)
    now = now_iso()
    status = "approved" if args.approve else "rejected"
    con.execute("UPDATE verification_requests SET status=?, reviewer=?, review_note=?, reviewed_at=? WHERE id=?",
                (status, args.reviewer, args.note or "", now, args.request_id))
    if args.approve:
        con.execute("UPDATE signers SET status=CASE WHEN status='pending' THEN 'active' ELSE status END, verify_level=?, verify_ref=?, verify_note=?, updated_at=? WHERE signer_id=?",
                    (r["method"], f"req#{r['id']}:{r['evidence'] or ''}", args.note or "", now, r["signer_id"]))
    con.commit(); con.close()
    print(json.dumps({"ok": True, "request_id": args.request_id, "status": status, "reviewer": args.reviewer,
                      "signer_id": r["signer_id"], "method": r["method"]}, ensure_ascii=False))


# ---------------------------------------------------------------- Phase 1：eKYC / 活体 adapter（占位，可接持牌供应商）
def _ekyc_provider_config(provider: str) -> dict:
    """读取环境变量里的 eKYC 供应商配置（不落库、不回显密钥）。
    约定：AI_LAW_EKYC_PROVIDER=<name>, AI_LAW_EKYC_API_BASE, AI_LAW_EKYC_API_KEY, AI_LAW_EKYC_WEBHOOK_SECRET
    当前只校验是否配置；真实对接（SDK/HTTP 调用、回调验签、活体）由接入方实现。
    """
    env = os.environ
    configured = env.get("AI_LAW_EKYC_PROVIDER", "").strip().lower() == provider.lower()
    return {
        "provider": provider,
        "configured": configured,
        "has_api_base": bool(env.get("AI_LAW_EKYC_API_BASE", "").strip()),
        "has_api_key": bool(env.get("AI_LAW_EKYC_API_KEY", "").strip()),
        "has_webhook_secret": bool(env.get("AI_LAW_EKYC_WEBHOOK_SECRET", "").strip()),
        "allowed_providers": ["demo", "sumsub", "onfido", "veriff", "aliyun", "tencent"],
    }


def cmd_ekyc_start(args) -> None:
    init_db()
    con = connect()
    s = con.execute("SELECT signer_id, verify_level FROM signers WHERE signer_id=?", (args.signer_id,)).fetchone()
    if not s:
        print("ERROR: signer not found"); con.close(); sys.exit(2)
    cfg = _ekyc_provider_config(args.provider)
    now = now_iso()
    status = "awaiting_callback" if cfg["configured"] and cfg["has_api_base"] and cfg["has_api_key"] else "demo_manual"
    cur = con.execute(
        "INSERT INTO ekyc_sessions(signer_id, provider, status, note, created_at, updated_at) VALUES(?,?,?,?,?,?)",
        (args.signer_id, args.provider, status,
         "provider configured" if status == "awaiting_callback" else "provider not configured; fallback to manual review / demo",
         now, now))
    sid = cur.lastrowid
    con.commit(); con.close()
    print(json.dumps({
        "ok": True, "session_id": sid, "signer_id": args.signer_id, "provider": args.provider,
        "status": status, "provider_config": cfg,
        "next": "接入持牌供应商后：把供应商返回的 sessionId/redirect URL 给签署者完成实名+活体，再 ekyc-complete（或供应商 webhook 验签回调）。未配置时按人工复核流程。",
    }, ensure_ascii=False, indent=1))


def cmd_ekyc_complete(args) -> None:
    init_db()
    con = connect()
    row = con.execute("SELECT * FROM ekyc_sessions WHERE id=?", (args.session_id,)).fetchone()
    if not row:
        print("ERROR: ekyc session not found"); con.close(); sys.exit(2)
    if args.result not in ("approved", "rejected"):
        print("ERROR: result must approved|rejected"); con.close(); sys.exit(2)
    now = now_iso()
    status = "approved" if args.result == "approved" else "rejected"
    con.execute("UPDATE ekyc_sessions SET status=?, result=?, external_ref=?, note=?, updated_at=? WHERE id=?",
                (status, args.result, args.external_ref or "", args.note or "", now, args.session_id))
    if args.result == "approved":
        con.execute("UPDATE signers SET verify_level='ekyc', verify_ref=?, verify_note=?, updated_at=? WHERE signer_id=?",
                    (f"ekyc#{args.session_id}:{args.external_ref or ''}", args.note or "", now, row["signer_id"]))
    con.commit(); con.close()
    print(json.dumps({"ok": True, "session_id": args.session_id, "signer_id": row["signer_id"],
                      "result": status, "external_ref": args.external_ref or ""}, ensure_ascii=False))


def cmd_ekyc_list(args) -> None:
    init_db()
    con = connect()
    rows = con.execute("SELECT id, signer_id, provider, status, result, external_ref, created_at, updated_at FROM ekyc_sessions ORDER BY id DESC").fetchall()
    con.close()
    for r in rows:
        print(f"#{r['id']} {r['signer_id']} provider={r['provider']} status={r['status']} result={r['result'] or '-'} ref={r['external_ref'] or '-'}")


def cmd_sybil_audit(args) -> None:
    print(json.dumps(sybil_audit_data(), ensure_ascii=False, indent=1))


def sybil_audit_data() -> dict:
    init_db()
    con = connect()
    findings = {
        "same_ip_clusters": [],          # 全期同 IP 多账号注册（>=2）
        "recent_ip_clusters_24h": [],    # 24h 内同 IP 多账号注册（>=2）
        "same_ua_clusters": [],          # 同 User-Agent 多账号注册（>=3）
        "burst_minutes": [],             # 同分钟 >=3 注册
        "same_ip_votes": [],             # 同 IP 多账号投票（distinct signer >=2）
        "burst_case_submissions": [],    # 同 IP 单日举报 >=3
    }
    for r in con.execute("SELECT ip_hash, COUNT(*) c, GROUP_CONCAT(signer_id) ids FROM signup_events WHERE ip_hash IS NOT NULL AND ip_hash != '' GROUP BY ip_hash HAVING c > 1 ORDER BY c DESC LIMIT 20").fetchall():
        findings["same_ip_clusters"].append({"ip_hash": r["ip_hash"][:16] + "…", "count": r["c"], "signer_ids": r["ids"].split(",")})
    for r in con.execute("SELECT ip_hash, COUNT(*) c, GROUP_CONCAT(signer_id) ids FROM signup_events WHERE ip_hash IS NOT NULL AND ip_hash != '' AND created_at >= datetime('now','localtime','-1 day') GROUP BY ip_hash HAVING c > 1 ORDER BY c DESC LIMIT 20").fetchall():
        findings["recent_ip_clusters_24h"].append({"ip_hash": r["ip_hash"][:16] + "…", "count": r["c"], "signer_ids": r["ids"].split(",")})
    for r in con.execute("SELECT user_agent, COUNT(*) c, COUNT(DISTINCT signer_id) d, GROUP_CONCAT(signer_id) ids FROM signup_events WHERE user_agent IS NOT NULL AND user_agent != '' GROUP BY user_agent HAVING c >= 3 ORDER BY c DESC LIMIT 20").fetchall():
        findings["same_ua_clusters"].append({"user_agent": (r["user_agent"] or "")[:80], "count": r["c"],
                                             "distinct_signers": r["d"], "signer_ids": (r["ids"] or "").split(",")[:20]})
    for r in con.execute("SELECT display_name, COUNT(*) c, GROUP_CONCAT(signer_id) ids FROM signers GROUP BY display_name HAVING c > 1 ORDER BY c DESC LIMIT 20").fetchall():
        findings["same_display_name"].append({"display_name": r["display_name"], "count": r["c"], "signer_ids": r["ids"].split(",")})
    for r in con.execute("SELECT substr(created_at,1,16) minute, COUNT(*) c, GROUP_CONCAT(signer_id) ids FROM signup_events GROUP BY minute HAVING c >= 3 ORDER BY c DESC LIMIT 20").fetchall():
        findings["burst_minutes"].append({"minute": r["minute"], "count": r["c"], "signer_ids": r["ids"].split(",")})
    # 同 IP 多账号投票（portal 记录的 request_events；CLI 投票无 IP）
    for r in con.execute("SELECT ip_hash, COUNT(DISTINCT signer_id) d, COUNT(*) c, GROUP_CONCAT(DISTINCT signer_id) ids, GROUP_CONCAT(DISTINCT ref) refs FROM request_events WHERE endpoint='vote' AND ip_hash IS NOT NULL AND ip_hash != '' AND signer_id IS NOT NULL GROUP BY ip_hash HAVING d > 1 ORDER BY d DESC LIMIT 20").fetchall():
        findings["same_ip_votes"].append({"ip_hash": r["ip_hash"][:16] + "…", "distinct_signers": r["d"], "vote_events": r["c"],
                                          "signer_ids": (r["ids"] or "").split(","), "proposals": (r["refs"] or "").split(",")})
    # 同 IP 单日举报 >=3
    for r in con.execute("SELECT ip_hash, substr(at,1,10) day, COUNT(*) c, GROUP_CONCAT(ref) refs FROM request_events WHERE endpoint='case' AND ip_hash IS NOT NULL AND ip_hash != '' GROUP BY ip_hash, day HAVING c >= 3 ORDER BY c DESC LIMIT 20").fetchall():
        findings["burst_case_submissions"].append({"ip_hash": r["ip_hash"][:16] + "…", "day": r["day"], "count": r["c"], "case_ids": (r["refs"] or "").split(",")})
    con.close()
    # 简单风险分级（只作线索，不自动处罚）
    risk = "low"
    if findings["same_ip_votes"] or findings["burst_case_submissions"]:
        risk = "high"
    elif findings["recent_ip_clusters_24h"] or findings["same_ua_clusters"] or findings["burst_minutes"]:
        risk = "medium"
    summary = {k: len(v) for k, v in findings.items()}
    return {"ok": True, "generated_at": now_iso(), "risk_level": risk, "summary": summary,
            "findings": findings,
            "note": "Phase 1 启发式审计：同 IP 哈希/同名/同 UA/同分钟批量/同 IP 多账号投票/单日批量举报；仅作线索，需人工复核 + 申诉，不自动处罚"}


# ---------------------------------------------------------------- Phase 1：举报/裁决/服刑名单
SANCTION_DAYS = {"L1": 7, "L2": 30, "L3": 90, "L4": 365, "L5": None}


def _case_event(con, case_id: int, actor: str, action: str, note: str = "") -> None:
    con.execute("INSERT INTO case_events(case_id, at, actor, action, note) VALUES(?,?,?,?,?)",
                (case_id, now_iso(), actor or "", action, note or ""))


def case_open(con, title: str, respondent: str, rule: str, description: str,
              evidence: str = "", reporter: str = "") -> int:
    now = now_iso()
    cur = con.execute(
        "INSERT INTO cases(title, respondent, rule, description, evidence, reporter, status, created_at, updated_at) "
        "VALUES(?,?,?,?,?,?,'docket',?,?)",
        (title, respondent, rule, description, evidence, reporter, now, now))
    cid = cur.lastrowid
    _case_event(con, cid, reporter or "public", "opened", f"rule={rule}")
    return cid


def cmd_case_open(args) -> None:
    init_db()
    con = connect()
    cid = case_open(con, args.title, args.respondent, args.rule, args.description, args.evidence or "", args.reporter or "")
    con.commit(); con.close()
    print(json.dumps({"ok": True, "case_id": cid, "status": "docket", "title": args.title, "respondent": args.respondent}, ensure_ascii=False))


def cmd_case_list(args) -> None:
    init_db()
    con = connect()
    rows = con.execute("SELECT id,title,respondent,rule,status,sanction_level,sanction_start,sanction_end,release_date,evidence_grade FROM cases ORDER BY id DESC").fetchall()
    con.close()
    today = _date.today().isoformat()
    for r in rows:
        serving = r["status"] == "serving" and (not r["sanction_end"] or r["sanction_end"] >= today)
        print(f"#{r['id']} [{r['status']}{'·服刑中' if serving else ''}] {r['title']} | {r['respondent']} | rule={r['rule']} | grade={r['evidence_grade'] or '-'} | level={r['sanction_level'] or '-'} | end={r['sanction_end'] or '-'}")


def cmd_case_show(args) -> None:
    init_db()
    con = connect()
    r = con.execute("SELECT * FROM cases WHERE id=?", (args.case_id,)).fetchone()
    if not r:
        print("ERROR: case not found"); sys.exit(2)
    ev = [dict(x) for x in con.execute("SELECT at,actor,action,note FROM case_events WHERE case_id=? ORDER BY id", (args.case_id,)).fetchall()]
    jury = [dict(x) for x in con.execute(
        "SELECT signer_id, selected_at, recused, conflict_note, declared_at FROM jury_assignments WHERE case_id=? ORDER BY id",
        (args.case_id,)).fetchall()]
    appeals = [dict(x) for x in con.execute(
        "SELECT id, appellant, reason, prev_status, status, decision, decided_by, decision_note, created_at, decided_at FROM case_appeals WHERE case_id=? ORDER BY id",
        (args.case_id,)).fetchall()]
    votes = [dict(x) for x in con.execute(
        "SELECT signer_id, vote, level, note, cast_at FROM jury_votes WHERE case_id=? ORDER BY id",
        (args.case_id,)).fetchall()]
    con.close()
    out = dict(r); out["events"] = ev; out["jury_assignments"] = jury; out["appeals"] = appeals; out["jury_votes"] = votes
    print(json.dumps(out, ensure_ascii=False, indent=1))


def cmd_case_answer(args) -> None:
    init_db()
    con = connect()
    r = con.execute("SELECT status FROM cases WHERE id=?", (args.case_id,)).fetchone()
    if not r:
        print("ERROR: case not found"); sys.exit(2)
    if r["status"] not in ("docket", "answered"):
        print(f"ERROR: case status {r['status']} cannot accept answer"); sys.exit(2)
    con.execute("UPDATE cases SET status='answered', answer=?, updated_at=? WHERE id=?", (args.note, now_iso(), args.case_id))
    _case_event(con, args.case_id, args.actor, "answer", args.note)
    con.commit(); con.close()
    print(json.dumps({"ok": True, "case_id": args.case_id, "status": "answered"}, ensure_ascii=False))


def cmd_case_judge(args) -> None:
    init_db()
    con = connect()
    r = con.execute("SELECT status FROM cases WHERE id=?", (args.case_id,)).fetchone()
    if not r:
        print("ERROR: case not found"); sys.exit(2)
    if r["status"] in ("released", "dismissed"):
        print(f"ERROR: case already {r['status']}"); sys.exit(2)
    if args.level not in SANCTION_DAYS:
        print("ERROR: level must L1|L2|L3|L4|L5"); sys.exit(2)
    today = _date.today()
    days = SANCTION_DAYS[args.level]
    end = (today + timedelta(days=days)).isoformat() if days is not None else None
    con.execute("UPDATE cases SET status='serving', sanction_level=?, sanction_start=?, sanction_end=?, panel=?, ruling_note=?, updated_at=? WHERE id=?",
                (args.level, today.isoformat(), end, args.panel, args.note, now_iso(), args.case_id))
    _case_event(con, args.case_id, args.panel, "ruling", f"{args.level} end={end} :: {args.note}")
    con.commit(); con.close()
    print(json.dumps({"ok": True, "case_id": args.case_id, "status": "serving", "level": args.level,
                      "sanction_start": today.isoformat(), "sanction_end": end}, ensure_ascii=False))


def cmd_case_dismiss(args) -> None:
    init_db()
    con = connect()
    con.execute("UPDATE cases SET status='dismissed', ruling_note=?, updated_at=? WHERE id=?", (args.note, now_iso(), args.case_id))
    _case_event(con, args.case_id, "panel", "dismissed", args.note)
    con.commit(); con.close()
    print(json.dumps({"ok": True, "case_id": args.case_id, "status": "dismissed"}, ensure_ascii=False))


def cmd_case_release(args) -> None:
    init_db()
    con = connect()
    r = con.execute("SELECT status, sanction_end FROM cases WHERE id=?", (args.case_id,)).fetchone()
    if not r:
        print("ERROR: case not found"); sys.exit(2)
    if r["status"] != "serving":
        print(f"ERROR: case status {r['status']} not serving"); sys.exit(2)
    today = _date.today().isoformat()
    con.execute("UPDATE cases SET status='released', release_date=?, updated_at=? WHERE id=?", (today, now_iso(), args.case_id))
    _case_event(con, args.case_id, args.actor, "released", args.note or "")
    con.commit(); con.close()
    print(json.dumps({"ok": True, "case_id": args.case_id, "status": "released", "release_date": today}, ensure_ascii=False))


def cmd_case_appeal(args) -> None:
    init_db()
    con = connect()
    r = con.execute("SELECT id, status FROM cases WHERE id=?", (args.case_id,)).fetchone()
    if not r:
        print("ERROR: case not found"); con.close(); sys.exit(2)
    if r["status"] not in ("serving", "dismissed", "released"):
        print(f"ERROR: case status {r['status']} cannot be appealed now"); con.close(); sys.exit(2)
    pending = con.execute("SELECT id FROM case_appeals WHERE case_id=? AND status='pending'", (args.case_id,)).fetchone()
    if pending:
        print(f"ERROR: case already has pending appeal #{pending['id']}"); con.close(); sys.exit(2)
    now = now_iso()
    prev_status = r["status"]
    cur = con.execute(
        "INSERT INTO case_appeals(case_id, appellant, reason, prev_status, status, created_at) VALUES(?,?,?,?,'pending',?)",
        (args.case_id, args.appellant, args.reason, prev_status, now))
    aid = cur.lastrowid
    con.execute("UPDATE cases SET status='appealed', updated_at=? WHERE id=?", (now, args.case_id))
    _case_event(con, args.case_id, args.appellant, "appealed", f"appeal#{aid} (prev={prev_status}) {args.reason}")
    con.commit(); con.close()
    print(json.dumps({"ok": True, "appeal_id": aid, "case_id": args.case_id, "status": "pending",
                      "case_status": "appealed", "prev_status": prev_status}, ensure_ascii=False))


def cmd_case_appeal_decide(args) -> None:
    init_db()
    con = connect()
    a = con.execute("SELECT * FROM case_appeals WHERE id=?", (args.appeal_id,)).fetchone()
    if not a:
        print("ERROR: appeal not found"); con.close(); sys.exit(2)
    if a["status"] != "pending":
        print(f"ERROR: appeal already {a['status']}"); con.close(); sys.exit(2)
    if args.decision not in ("uphold", "overturn", "remand"):
        print("ERROR: decision must uphold|overturn|remand"); con.close(); sys.exit(2)
    now = now_iso()
    con.execute("UPDATE case_appeals SET status='decided', decision=?, decided_by=?, decision_note=?, decided_at=? WHERE id=?",
                (args.decision, args.decided_by, args.note or "", now, args.appeal_id))
    if args.decision == "uphold":
        new_status = a["prev_status"] or "serving"
        note = f"appeal#{a['id']} upheld -> {new_status}"
    elif args.decision == "overturn":
        new_status = "dismissed"
        note = f"appeal#{a['id']} overturned -> dismissed"
    else:  # remand
        new_status = "docket"
        note = f"appeal#{a['id']} remanded -> docket (re-hearing)"
    con.execute("UPDATE cases SET status=?, updated_at=? WHERE id=?", (new_status, now, a["case_id"]))
    if args.decision == "remand":
        con.execute("DELETE FROM jury_assignments WHERE case_id=?", (a["case_id"],))
        con.execute("UPDATE cases SET panel=NULL WHERE id=?", (a["case_id"],))
    _case_event(con, a["case_id"], args.decided_by, "appeal_" + args.decision, f"{note} :: {args.note or ''}")
    con.commit(); con.close()
    print(json.dumps({"ok": True, "appeal_id": args.appeal_id, "case_id": a["case_id"],
                      "decision": args.decision, "case_status": new_status}, ensure_ascii=False))


def cmd_case_appeal_list(args) -> None:
    init_db()
    con = connect()
    rows = con.execute("SELECT id, case_id, appellant, reason, prev_status, status, decision, decided_by, decision_note, created_at, decided_at FROM case_appeals WHERE case_id=? ORDER BY id", (args.case_id,)).fetchall()
    con.close()
    if not rows:
        print("(no appeals)")
        return
    for r in rows:
        print(f"appeal#{r['id']} case#{r['case_id']} by {r['appellant']} status={r['status']} decision={r['decision'] or '-'} (prev={r['prev_status']}) {r['reason']}")


# ---------------------------------------------------------------- Phase 1：陪审团抽签 / 锚定
def cmd_jury_draw(args) -> None:
    init_db()
    con = connect()
    case = con.execute("SELECT id, status, reporter FROM cases WHERE id=?", (args.case_id,)).fetchone()
    if not case:
        print("ERROR: case not found"); sys.exit(2)
    if case["status"] in ("released", "dismissed", "serving"):
        print(f"ERROR: case status {case['status']} does not accept jury draw"); sys.exit(2)
    existing = con.execute("SELECT signer_id FROM jury_assignments WHERE case_id=?", (args.case_id,)).fetchall()
    if existing and not args.force:
        print("ERROR: case already has jury (use --force to redraw)"); sys.exit(2)
    if args.force:
        con.execute("DELETE FROM jury_assignments WHERE case_id=?", (args.case_id,))
    cutoff = (_date.today() - timedelta(days=args.min_days)).isoformat()
    pool = [r["signer_id"] for r in con.execute(
        "SELECT signer_id FROM signers WHERE status='active' AND signed_convention_at IS NOT NULL AND signed_convention_at <= ? ORDER BY signer_id",
        (cutoff,)).fetchall()]
    # 避免与举报人/既有陪审冲突（如果 reporter 恰好是 signer_id 也排除）
    pool = [s for s in pool if s != (case["reporter"] or "")]
    if not pool:
        print(f"ERROR: no eligible signers for jury (need active & signed <= {cutoff}; try --min-days 0 in demo)")
        con.close(); sys.exit(2)
    size = min(args.size, len(pool))
    rng = random.Random(args.seed) if args.seed is not None else random.SystemRandom()
    picked = rng.sample(pool, size)
    now = now_iso()
    for sid in picked:
        con.execute("INSERT INTO jury_assignments(case_id, signer_id, selected_at) VALUES(?,?,?)", (args.case_id, sid, now))
    con.execute("UPDATE cases SET panel=?, updated_at=? WHERE id=?", (",".join(picked), now, args.case_id))
    _case_event(con, args.case_id, "jury-draw", "jury_selected", f"pool={len(pool)} picked={','.join(picked)} (min_days={args.min_days})")
    con.commit(); con.close()
    print(json.dumps({"ok": True, "case_id": args.case_id, "eligible_pool": len(pool), "jury": picked,
                      "size_requested": args.size, "min_days": args.min_days, "seed": args.seed}, ensure_ascii=False))


def cmd_jury_list(args) -> None:
    init_db()
    con = connect()
    rows = con.execute(
        "SELECT j.case_id, j.signer_id, j.selected_at, j.recused, j.conflict_note, j.declared_at, s.display_name, s.status, s.verify_level "
        "FROM jury_assignments j LEFT JOIN signers s ON s.signer_id=j.signer_id WHERE j.case_id=? ORDER BY j.id",
        (args.case_id,)).fetchall()
    con.close()
    for r in rows:
        flag = ' [RECUSED]' if r['recused'] else ''
        print(f"case#{r['case_id']} jury={r['signer_id']} {r['display_name'] or ''} status={r['status'] or '?'} verify={r['verify_level'] or '?'} selected={r['selected_at']}{flag} {r['conflict_note'] or ''}")


def cmd_jury_declare(args) -> None:
    init_db()
    con = connect()
    row = con.execute("SELECT * FROM jury_assignments WHERE case_id=? AND signer_id=?", (args.case_id, args.signer_id)).fetchone()
    if not row:
        print("ERROR: jury assignment not found"); sys.exit(2)
    recused = 1 if args.status == "recused" else 0
    now = now_iso()
    con.execute("UPDATE jury_assignments SET recused=?, conflict_note=?, declared_at=? WHERE case_id=? AND signer_id=?",
                (recused, args.note or "", now, args.case_id, args.signer_id))
    # 更新 cases.panel 为未回避成员
    active = [r["signer_id"] for r in con.execute(
        "SELECT signer_id FROM jury_assignments WHERE case_id=? AND recused=0 ORDER BY id", (args.case_id,)).fetchall()]
    con.execute("UPDATE cases SET panel=?, updated_at=? WHERE id=?", (",".join(active), now, args.case_id))
    _case_event(con, args.case_id, args.signer_id, "jury_" + args.status, args.note or "")
    con.commit(); con.close()
    print(json.dumps({"ok": True, "case_id": args.case_id, "signer_id": args.signer_id,
                      "status": args.status, "panel_now": active}, ensure_ascii=False))


def cmd_jury_replace(args) -> None:
    init_db()
    con = connect()
    case = con.execute("SELECT id, status, reporter FROM cases WHERE id=?", (args.case_id,)).fetchone()
    if not case:
        print("ERROR: case not found"); sys.exit(2)
    old = con.execute("SELECT * FROM jury_assignments WHERE case_id=? AND signer_id=?", (args.case_id, args.signer_id)).fetchone()
    if not old:
        print("ERROR: jury assignment not found"); sys.exit(2)
    if not old["recused"]:
        print("ERROR: signer is not recused; declare --status recused first"); sys.exit(2)
    current = {r["signer_id"] for r in con.execute("SELECT signer_id FROM jury_assignments WHERE case_id=?", (args.case_id,)).fetchall()}
    cutoff = (_date.today() - timedelta(days=args.min_days)).isoformat()
    pool = [r["signer_id"] for r in con.execute(
        "SELECT signer_id FROM signers WHERE status='active' AND signed_convention_at IS NOT NULL AND signed_convention_at <= ? ORDER BY signer_id",
        (cutoff,)).fetchall() if r["signer_id"] not in current and r["signer_id"] != (case["reporter"] or "")]
    if not pool:
        print("ERROR: no eligible replacement signer"); con.close(); sys.exit(2)
    rng = random.Random(args.seed) if args.seed is not None else random.SystemRandom()
    new_sid = rng.choice(pool)
    now = now_iso()
    con.execute("INSERT INTO jury_assignments(case_id, signer_id, selected_at) VALUES(?,?,?)", (args.case_id, new_sid, now))
    active = [r["signer_id"] for r in con.execute(
        "SELECT signer_id FROM jury_assignments WHERE case_id=? AND recused=0 ORDER BY id", (args.case_id,)).fetchall()]
    con.execute("UPDATE cases SET panel=?, updated_at=? WHERE id=?", (",".join(active), now, args.case_id))
    _case_event(con, args.case_id, "jury-draw", "jury_replaced", f"out={args.signer_id} in={new_sid} (min_days={args.min_days})")
    con.commit(); con.close()
    print(json.dumps({"ok": True, "case_id": args.case_id, "replaced": args.signer_id,
                      "replacement": new_sid, "panel_now": active}, ensure_ascii=False))


def _jury_tally(con, case_id: int) -> dict:
    eligible = [r["signer_id"] for r in con.execute(
        "SELECT signer_id FROM jury_assignments WHERE case_id=? AND recused=0 ORDER BY id", (case_id,)).fetchall()]
    votes = [dict(r) for r in con.execute(
        "SELECT signer_id, vote, level, note, cast_at FROM jury_votes WHERE case_id=? ORDER BY id", (case_id,)).fetchall()]
    counts = {"guilty": 0, "not_guilty": 0}
    levels = []
    for v in votes:
        if v["vote"] in counts:
            counts[v["vote"]] += 1
        if v["vote"] == "guilty" and v.get("level"):
            levels.append(int(str(v["level"]).replace("L", "")))
    n = len(eligible)
    guilty = counts["guilty"]
    not_guilty = counts["not_guilty"]
    if n == 0:
        outcome = "pending"
    elif guilty * 2 > n:
        outcome = "guilty"
    elif not_guilty * 2 > n:
        outcome = "not_guilty"
    else:
        outcome = "pending"
    rec_level = None
    if levels:
        freq = {}
        for x in levels:
            freq[x] = freq.get(x, 0) + 1
        best = max(freq.values())
        tied = sorted(k for k, v in freq.items() if v == best)
        rec_level = "L" + str(tied[0])  # 平票取较轻
    return {"case_id": case_id, "eligible": n, "eligible_jurors": eligible, "voters": len(votes),
            "guilty": guilty, "not_guilty": not_guilty, "outcome": outcome,
            "recommended_level": rec_level, "votes": votes}


def cmd_case_jury_vote(args) -> None:
    init_db()
    con = connect()
    c = con.execute("SELECT id, status FROM cases WHERE id=?", (args.case_id,)).fetchone()
    if not c:
        print("ERROR: case not found"); con.close(); sys.exit(2)
    if c["status"] in ("serving", "released", "dismissed"):
        print(f"ERROR: case status {c['status']} does not accept jury votes"); con.close(); sys.exit(2)
    j = con.execute("SELECT recused FROM jury_assignments WHERE case_id=? AND signer_id=?",
                    (args.case_id, args.signer_id)).fetchone()
    if not j:
        print("ERROR: signer is not on this case jury"); con.close(); sys.exit(2)
    if j["recused"]:
        print("ERROR: signer is recused from this case"); con.close(); sys.exit(2)
    if args.vote == "guilty" and args.level is None:
        print("ERROR: --level L1..L5 required when voting guilty"); con.close(); sys.exit(2)
    dup = con.execute("SELECT 1 FROM jury_votes WHERE case_id=? AND signer_id=?", (args.case_id, args.signer_id)).fetchone()
    if dup:
        print("ERROR: jury member already voted"); con.close(); sys.exit(2)
    now = now_iso()
    con.execute("INSERT INTO jury_votes(case_id, signer_id, vote, level, note, cast_at) VALUES(?,?,?,?,?,?)",
                (args.case_id, args.signer_id, args.vote, args.level if args.vote == "guilty" else None, args.note or "", now))
    _case_event(con, args.case_id, args.signer_id, "jury_vote", f"{args.vote}" + (f" {args.level}" if args.level else "") + (f" :: {args.note}" if args.note else ""))
    con.commit(); con.close()
    out = {"ok": True, "case_id": args.case_id, "signer_id": args.signer_id, "vote": args.vote, "level": args.level}
    print(json.dumps(out, ensure_ascii=False))


def cmd_case_jury_tally(args) -> None:
    init_db()
    con = connect()
    c = con.execute("SELECT id FROM cases WHERE id=?", (args.case_id,)).fetchone()
    if not c:
        print("ERROR: case not found"); con.close(); sys.exit(2)
    t = _jury_tally(con, args.case_id)
    con.close()
    print(json.dumps({"ok": True, **t}, ensure_ascii=False, indent=1))


def cmd_case_jury_finalize(args) -> None:
    init_db()
    con = connect()
    c = con.execute("SELECT id, status FROM cases WHERE id=?", (args.case_id,)).fetchone()
    if not c:
        print("ERROR: case not found"); con.close(); sys.exit(2)
    if c["status"] in ("serving", "released", "dismissed"):
        print(f"ERROR: case status {c['status']} already decided"); con.close(); sys.exit(2)
    t = _jury_tally(con, args.case_id)
    if t["outcome"] == "pending":
        con.close()
        print(json.dumps({"ok": False, "error": "jury votes not decisive yet", **t}, ensure_ascii=False, indent=1))
        sys.exit(2)
    now = now_iso()
    panel = ",".join(t["eligible_jurors"])
    if t["outcome"] == "guilty":
        level = t["recommended_level"] or args.default_level
        days = SANCTION_DAYS[level]
        today = _date.today()
        end = (today + timedelta(days=days)).isoformat() if days is not None else None
        note = f"jury {t['guilty']}-{t['not_guilty']} guilty; level={level} :: {args.note or ''}"
        con.execute("UPDATE cases SET status='serving', sanction_level=?, sanction_start=?, sanction_end=?, panel=?, ruling_note=?, updated_at=? WHERE id=?",
                    (level, today.isoformat(), end, panel, note, now, args.case_id))
        _case_event(con, args.case_id, "jury-tally", "jury_ruling", note)
        con.commit(); con.close()
        print(json.dumps({"ok": True, "case_id": args.case_id, "outcome": "guilty", "status": "serving",
                          "sanction_level": level, "sanction_start": today.isoformat(), "sanction_end": end,
                          "votes": {"guilty": t["guilty"], "not_guilty": t["not_guilty"]}}, ensure_ascii=False))
    else:
        note = f"jury {t['guilty']}-{t['not_guilty']} not guilty :: {args.note or ''}"
        con.execute("UPDATE cases SET status='dismissed', ruling_note=?, updated_at=? WHERE id=?",
                    (note, now, args.case_id))
        _case_event(con, args.case_id, "jury-tally", "jury_ruling", note)
        con.commit(); con.close()
        print(json.dumps({"ok": True, "case_id": args.case_id, "outcome": "not_guilty", "status": "dismissed",
                          "votes": {"guilty": t["guilty"], "not_guilty": t["not_guilty"]}}, ensure_ascii=False))


def cmd_evidence_grade(args) -> None:
    accts = args.accounts
    reps = args.repeats
    meta = bool(args.metadata)
    blind = bool(args.blind_review)
    public = bool(args.public_claim)
    missing = []
    if accts < 2:
        missing.append("多账号/多套餐/多地区对照 (>=2)")
    if not meta:
        missing.append("API 元数据 model/usage/system_fingerprint")
    if reps < 3:
        missing.append("相同提示词重复 >=3 次")
    if not (blind or public):
        missing.append("盲评/第三方复核 或 运营方公开承诺截图")
    if accts >= 2 and meta and reps >= 3 and (blind or public):
        grade = "A"
        rec = "可直接支持 L4/L5 裁决（仍需审查员复核）"
    elif accts >= 1 and reps >= 2 and (blind or public or meta):
        grade = "B"
        rec = "可立案；默认支持 L3；补齐 A 级证据后可升 L4"
    else:
        grade = "C"
        rec = "证据不足，退回补正/仅作线索记录"
    out = {"ok": True, "grade": grade, "recommended": rec, "missing_for_A": missing,
           "inputs": {"accounts": accts, "repeats": reps, "metadata": meta, "blind_review": blind, "public_claim": public}}
    if args.upsell:
        out["aggravating"] = "疑似诱导升级（从重情节）"
    print(json.dumps(out, ensure_ascii=False, indent=1))


def cmd_case_evidence(args) -> None:
    init_db()
    con = connect()
    r = con.execute("SELECT id FROM cases WHERE id=?", (args.case_id,)).fetchone()
    if not r:
        print("ERROR: case not found"); sys.exit(2)
    con.execute("UPDATE cases SET evidence_grade=?, updated_at=? WHERE id=?", (args.grade, now_iso(), args.case_id))
    _case_event(con, args.case_id, args.reviewer or "panel", "evidence_grade", f"{args.grade}: {args.note or ''}")
    con.commit(); con.close()
    print(json.dumps({"ok": True, "case_id": args.case_id, "evidence_grade": args.grade}, ensure_ascii=False))


def _self_grade(accounts: int, repeats: int, metadata: bool, blind: bool, public: bool) -> tuple[str, str, list[str]]:
    missing = []
    if accounts < 2:
        missing.append("多账号/多套餐/多地区对照 (>=2)")
    if not metadata:
        missing.append("API 元数据 model/usage/system_fingerprint")
    if repeats < 3:
        missing.append("相同提示词重复 >=3 次")
    if not (blind or public):
        missing.append("盲评/第三方复核 或 运营方公开承诺截图")
    if accounts >= 2 and metadata and repeats >= 3 and (blind or public):
        return "A", "可直接支持 L4/L5 裁决（仍需审查员复核）", missing
    if accounts >= 1 and repeats >= 2 and (blind or public or metadata):
        return "B", "可立案；默认支持 L3；补齐 A 级证据后可升 L4", missing
    return "C", "证据不足，退回补正/仅作线索记录", missing


def cmd_report_template(args) -> None:
    grade, rec, missing = _self_grade(args.accounts, args.repeats, bool(args.metadata),
                                      bool(args.blind_review), bool(args.public_claim))
    import re as _re
    slug = _re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5]+", "_", args.product).strip("_")[:40] or "product"
    today = _date.today().isoformat()
    out_dir = BASE / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = Path(args.out) if args.out else (out_dir / f"report_{today}_{slug}.md")
    md = f"""# AI 约法 · 违规举报模板（自动生成，{today}）

> 生成器：`ai_law.py report-template`。请只填写可核验的事实与证据；不得造谣、诽谤或伪造材料。
> 提交方式：本地 `portal.py` → `/cases.html#report` 提交，或把本文件内容粘贴进举报表单；提交后进入 `docket`，等待审查/答辩。

## 1. 基本信息

| 项目 | 内容 |
|---|---|
| 被举报运营方 / 产品 | {args.operator} / {args.product} |
| 涉及模型 / 版本 | {args.model or '（填写模型名与版本/日期）'} |
| 发现时间 | {args.occurred or '（填写 YYYY-MM-DD 及大致时段）'} |
| 举报人 | {args.reporter or '（可选，可匿名）'} |
| 联系/证据链接 | （填写） |

## 2. 涉嫌违规条款（勾选）

- [ ] §3.1 欺骗 / 虚假完成（声称已做实际未做）
- [ ] §3.3 后台暗改（未经确认修改数据/文件）
- [ ] §3.7 后台差别降智（按账号/套餐/地区暗中降低能力）
- [ ] 隐瞒版本/事故；[ ] 越权操作；[ ] 伪造来源；[ ] 其他：____

## 3. 事实经过（时间线）

{args.summary or '（按时间顺序写：做了什么 → 预期 → 实际发生了什么 → 影响）'}

## 4. 证据（对照测试）

- 对照账号 / 套餐 / 地区数：**{args.accounts}**
- 相同提示词重复次数：**{args.repeats}**
- API 元数据（model / usage / system_fingerprint）：**{'已保留' if args.metadata else '未提供'}**
- 盲评 / 第三方复核：**{'有' if args.blind_review else '无'}**；运营方公开承诺截图：**{'有' if args.public_claim else '无'}**
- 证据清单（文件名/链接/时间戳）：
  - [ ] 截图 1：
  - [ ] 元数据日志 1：
  - [ ] 复现步骤记录：

## 5. 复现步骤

1. （账号 A：套餐/地区……）
2. （账号 B：套餐/地区……）
3. （同一提示词，重复 ≥3 次，记录输出与元数据）
4. （对比结论：……）

## 6. 影响与诉求

- 影响范围：____
- 是否造成损失 / 是否累犯：____
- 诉求（整改 / 公开说明 / 处罚等级建议）：____

## 7. 证据等级自评（工具生成）

- 自评等级：**{grade}** — {rec}
- 距 A 级缺口：{'; '.join(missing) if missing else '无（仍需独立审查员复核）'}

## 8. 举报人声明

本人确认以上事实与证据真实、可核验，愿意配合审查员复盘；知悉恶意举报/伪造证据将按公约处理。
"""
    out_path.write_text(md, encoding="utf-8")
    print(json.dumps({"ok": True, "path": str(out_path), "grade": grade, "recommended": rec,
                      "missing_for_A": missing}, ensure_ascii=False, indent=1))


def _ots_stamp(ledger_date: str, ledger_hash: str, timeout: float = 15.0) -> dict:
    """用 OpenTimestamps 客户端库把一个规范文本（含 ledger_hash）提交到公共日历。
    返回 {txt_path, ots_path, file_sha256, calendars_ok, calendars_failed, merged}。"""
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
    try:
        import opentimestamps.calendar as otcal
        from opentimestamps.calendar import RemoteCalendar
        from opentimestamps.core.timestamp import DetachedTimestampFile
        from opentimestamps.core.op import OpSHA256
        from opentimestamps.core.serialize import StreamSerializationContext
    except Exception as e:
        raise SystemExit("ERROR: opentimestamps not installed; run: python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple opentimestamps-client  (" + str(e) + ")")
    # 让库的 opener 走环境变量代理（HTTPS_PROXY/HTTP_PROXY）；直连时 ProxyHandler() 自动为直连
    otcal._opener = urllib.request.build_opener(otcal._SameHostHttpsRedirectHandler, urllib.request.ProxyHandler())
    ots_dir = DATA / "ots"
    ots_dir.mkdir(parents=True, exist_ok=True)
    txt = ots_dir / f"{ledger_date}.txt"
    content = f"AI Covenant daily ledger anchor\ndate: {ledger_date}\nledger_hash: {ledger_hash}\n"
    if (not txt.exists()) or txt.read_text(encoding="utf-8") != content:
        txt.write_text(content, encoding="utf-8")
    with open(txt, "rb") as fd:
        ft = DetachedTimestampFile.from_fd(OpSHA256(), fd)
    file_sha = ft.timestamp.msg.hex()
    ots_path = ots_dir / f"{ledger_date}.txt.ots"
    calendars = [
        "https://a.pool.opentimestamps.org",
        "https://alice.btc.calendar.opentimestamps.org",
        "https://b.pool.opentimestamps.org",
        "https://a.pool.eternitywall.com",
        "https://ots.btc.catallaxy.com",
    ]
    ok, failed = [], []
    ex = ThreadPoolExecutor(max_workers=len(calendars))
    futs = {ex.submit(RemoteCalendar(u).submit, ft.timestamp.msg, timeout): u for u in calendars}
    deadline = timeout + 8
    import time as _time
    end = _time.time() + deadline
    merged = 0
    try:
        while futs and _time.time() < end:
            done, _ = wait(list(futs.keys()), timeout=max(0.1, end - _time.time()), return_when=FIRST_COMPLETED)
            if not done:
                break
            for fu in done:
                u = futs.pop(fu)
                try:
                    ts = fu.result()
                    ft.timestamp.merge(ts)
                    merged += 1
                    ok.append(u)
                except Exception as e:
                    failed.append({"url": u, "error": repr(e)[:120]})
    finally:
        for fu in futs:
            fu.cancel()
        ex.shutdown(wait=False, cancel_futures=True)
    if merged == 0:
        raise SystemExit("ERROR: OTS submit failed on all calendars: " + json.dumps(failed[:3], ensure_ascii=False))
    with open(ots_path, "wb") as f:
        ft.serialize(StreamSerializationContext(f))
    return {"txt_path": str(txt.relative_to(BASE)), "ots_path": str(ots_path.relative_to(BASE)),
            "file_sha256": file_sha, "calendars_ok": ok, "calendars_failed": failed[:3],
            "merged": merged, "ots_file_sha256": hashlib.sha256(ots_path.read_bytes()).hexdigest()}


def _ots_upgrade_one(ots_path: Path, timeout: float = 15.0) -> dict:
    """尝试把 .ots 里的 PendingAttestation 升级为 Bitcoin 等确认证明；返回升级结果。"""
    import urllib.request
    import opentimestamps.calendar as otcal
    from opentimestamps.calendar import RemoteCalendar
    from opentimestamps.core.timestamp import DetachedTimestampFile
    from opentimestamps.core.notary import PendingAttestation, BitcoinBlockHeaderAttestation, LitecoinBlockHeaderAttestation
    from opentimestamps.core.serialize import BytesDeserializationContext, StreamSerializationContext
    otcal._opener = urllib.request.build_opener(otcal._SameHostHttpsRedirectHandler, urllib.request.ProxyHandler())
    raw = ots_path.read_bytes()
    ft = DetachedTimestampFile.deserialize(BytesDeserializationContext(raw))
    changed = False
    attempts, errors = [], []
    done_msgs = set()
    known = ["https://a.pool.opentimestamps.org", "https://b.pool.opentimestamps.org",
             "https://alice.btc.calendar.opentimestamps.org", "https://a.pool.eternitywall.com",
             "https://finney.calendar.eternitywall.com"]

    def walk(stamp):
        yield stamp
        for sub in stamp.ops.values():
            yield from walk(sub)

    # Find pending commitments and query their calendar(s) for upgrades
    pending_jobs = []
    for sub in list(walk(ft.timestamp)):
        for att in list(sub.attestations):
            if isinstance(att, PendingAttestation) and sub.msg not in done_msgs:
                done_msgs.add(sub.msg)
                pending_jobs.append((sub, att.uri))
    for sub, uri in pending_jobs:
        urls = [uri] + [u for u in known if u != uri]
        got = False
        for u in urls:
            try:
                attempts.append({"url": u, "commitment": sub.msg.hex()[:16]})
                upgraded = RemoteCalendar(u).get_timestamp(sub.msg, timeout=timeout)
                sub.merge(upgraded)
                changed = True
                got = True
                break
            except Exception as e:
                errors.append({"url": u, "error": repr(e)[:100]})
                if got:
                    break
    # Count attestations
    btc, ltc, pending = [], [], 0
    for sub in walk(ft.timestamp):
        for att in sub.attestations:
            if isinstance(att, BitcoinBlockHeaderAttestation):
                btc.append({"height": att.height, "commitment": sub.msg.hex()[:16]})
            elif isinstance(att, LitecoinBlockHeaderAttestation):
                ltc.append({"height": att.height})
            elif isinstance(att, PendingAttestation):
                pending += 1
    if changed:
        with open(ots_path, "wb") as f:
            ft.serialize(StreamSerializationContext(f))
    return {"ots_path": str(ots_path.relative_to(BASE)), "changed": changed,
            "complete": bool(btc or ltc), "bitcoin_attestations": btc, "litecoin_attestations": ltc,
            "pending": pending, "attempts": attempts[:6], "errors": errors[:4],
            "ots_file_sha256": hashlib.sha256(ots_path.read_bytes()).hexdigest()}


def cmd_ots_upgrade(args) -> None:
    init_db()
    ots_dir = DATA / "ots"
    paths = []
    if args.date:
        p = ots_dir / f"{args.date}.txt.ots"
        if not p.exists():
            print(f"ERROR: ots proof not found: {p}"); sys.exit(2)
        paths = [p]
    else:
        paths = sorted(ots_dir.glob("*.txt.ots"))
        if not paths:
            print("ERROR: no ots proofs under data/ots; run anchor-ledger --method ots first"); sys.exit(2)
    results = []
    for p in paths:
        try:
            r = _ots_upgrade_one(p, timeout=args.timeout)
        except Exception as e:
            r = {"ots_path": str(p.relative_to(BASE)), "error": repr(e)[:200]}
        # 找对应日期 & ledger_hash
        date = p.name.replace(".txt.ots", "")
        lp = LEDGER_DIR / f"{date}.json"
        ledger_hash = ""
        if lp.exists():
            obj = json.loads(lp.read_text(encoding="utf-8"))
            ledger_hash = obj.get("ledger_hash", "")
            obj.setdefault("anchor", {})["ots_upgrade"] = {
                "checked_at": now_iso(), "complete": r.get("complete"),
                "bitcoin_attestations": r.get("bitcoin_attestations"),
                "pending": r.get("pending"), "ots_file_sha256": r.get("ots_file_sha256"),
            }
            lp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
        rec = {"date": date, "ledger_hash": ledger_hash, "method": "ots_upgrade",
               "ref": f"ots:{r.get('ots_path')} sha256={r.get('ots_file_sha256')}",
               "anchored_at": now_iso(), "ots_upgrade": r}
        if r.get("changed") or r.get("complete"):
            with open(DATA / "anchors.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        results.append(rec)
    print(json.dumps({"ok": True, "results": results}, ensure_ascii=False, indent=1))


def cmd_anchor_ledger(args) -> None:
    init_db()
    con = connect()
    p = LEDGER_DIR / f"{args.date}.json"
    if not p.exists():
        print("ERROR: ledger day not found; run daily-run first"); con.close(); sys.exit(2)
    obj = json.loads(p.read_text(encoding="utf-8"))
    now = now_iso()
    method = args.method or "local"
    ref = args.ref or ""
    extra = {}
    if method == "ots":
        try:
            ots = _ots_stamp(args.date, obj.get("ledger_hash", ""), timeout=args.timeout)
        except SystemExit as e:
            con.close()
            print(str(e))
            sys.exit(2)
        ref = f"ots:{ots['ots_path']} sha256={ots['file_sha256']}"
        extra = {"ots": ots}
    obj.setdefault("anchor", {})
    obj["anchor"].update({"method": method, "ref": ref, "anchored_at": now,
                          "note": "外部锚定（OpenTimestamps/公开引用；只哈希，不发币）" if method == "ots" else "外部锚定引用（只哈希，不发币）"})
    if extra:
        obj["anchor"].update(extra)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    con.execute("UPDATE daily_ledger SET anchor_method=?, anchor_ref=? WHERE date=?", (method, ref, args.date))
    con.commit(); con.close()
    # append anchor log
    DATA.mkdir(parents=True, exist_ok=True)
    rec = {"date": args.date, "ledger_hash": obj.get("ledger_hash"), "method": method, "ref": ref, "anchored_at": now}
    if extra:
        rec.update(extra)
    with open(DATA / "anchors.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps({"ok": True, **rec}, ensure_ascii=False))


# ---------------------------------------------------------------- Phase 2 原型：AI-ID / AI-IM / AI-Pay 沙箱 / AI-Feed / 手机助手权限
AI_STATUSES = ("active", "yellow", "red", "suspended", "released", "banned")


def canonical_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _ed25519():
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from cryptography.hazmat.primitives import serialization
    return ed25519, serialization


def ed25519_generate() -> tuple[str, str]:
    ed25519, serialization = _ed25519()
    priv = ed25519.Ed25519PrivateKey.generate()
    priv_b64 = base64.b64encode(priv.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                                   serialization.NoEncryption())).decode("ascii")
    pub_hex = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    return priv_b64, pub_hex


def ed25519_sign(priv_b64: str, obj: dict) -> str:
    ed25519, serialization = _ed25519()
    raw = base64.b64decode(priv_b64)
    priv = ed25519.Ed25519PrivateKey.from_private_bytes(raw)
    return priv.sign(canonical_json(obj).encode("utf-8")).hex()


def ed25519_verify(pub_hex: str, obj: dict, sig_hex: str) -> bool:
    ed25519, serialization = _ed25519()
    try:
        pub = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(pub_hex))
        pub.verify(bytes.fromhex(sig_hex), canonical_json(obj).encode("utf-8"))
        return True
    except Exception:
        return False


def verify_ai_envelope(pub_hex: str, envelope: dict, signature_hex: str) -> bool:
    body = {k: v for k, v in envelope.items() if k != "signature"}
    return ed25519_verify(pub_hex, body, signature_hex)


def _new_ai_id(con) -> str:
    for _ in range(50):
        cand = "AI-" + str(secrets.randbelow(900000000) + 100000000)
        if not con.execute("SELECT 1 FROM ai_identities WHERE ai_id=?", (cand,)).fetchone():
            return cand
    raise RuntimeError("could not allocate ai_id")


def ai_id_register(con, display_name: str, owner_id: str, provider: str = "", capabilities: str = "",
                   model_family: str = "", endpoint: str = "", jurisdiction: str = "", contact: str = "") -> dict:
    priv_b64, pub_hex = ed25519_generate()
    ai_id = _new_ai_id(con)
    now = now_iso()
    con.execute(
        "INSERT INTO ai_identities(ai_id, owner_id, provider, display_name, capabilities, model_family, endpoint, public_key, created_at, status, convention_signed_at, jurisdiction, contact, updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?, 'active', ?,?,?,?)",
        (ai_id, owner_id, provider, display_name, capabilities, model_family, endpoint, pub_hex, now,
         _date.today().isoformat(), jurisdiction, contact, now))
    con.commit()
    return {"ok": True, "ai_id": ai_id, "diy_did": "did:ailaw:" + ai_id[3:], "public_key": pub_hex,
            "private_key": priv_b64, "status": "active", "display_name": display_name,
            "note": "private_key is shown once; sign messages/posts with it; never store in public repo"}


def cmd_ai_id_register(args) -> None:
    init_db()
    con = connect()
    out = ai_id_register(con, args.display_name, args.owner_id, args.provider or "", args.capabilities or "",
                         args.model_family or "", args.endpoint or "", args.jurisdiction or "", args.contact or "")
    con.close()
    print(json.dumps(out, ensure_ascii=False))


def cmd_ai_id_list(args) -> None:
    init_db()
    con = connect()
    rows = con.execute("SELECT ai_id, owner_id, provider, display_name, capabilities, model_family, endpoint, public_key, status, created_at FROM ai_identities ORDER BY created_at DESC, ai_id").fetchall()
    con.close()
    for r in rows:
        print(f"{r['ai_id']}  {r['display_name']:<18} {r['status']:<10} owner={r['owner_id']} provider={r['provider'] or '-'} caps={r['capabilities'] or '-'}")


def cmd_ai_id_show(args) -> None:
    init_db()
    con = connect()
    r = con.execute("SELECT ai_id, owner_id, provider, display_name, capabilities, model_family, endpoint, public_key, status, convention_signed_at, jurisdiction, contact, created_at, updated_at FROM ai_identities WHERE ai_id=?", (args.ai_id,)).fetchone()
    con.close()
    if not r:
        print("ERROR: ai_id not found"); sys.exit(2)
    print(json.dumps(dict(r), ensure_ascii=False, indent=1))


def cmd_ai_id_status(args) -> None:
    init_db()
    con = connect()
    r = con.execute("SELECT ai_id FROM ai_identities WHERE ai_id=?", (args.ai_id,)).fetchone()
    if not r:
        con.close(); print("ERROR: ai_id not found"); sys.exit(2)
    con.execute("UPDATE ai_identities SET status=?, updated_at=? WHERE ai_id=?", (args.status, now_iso(), args.ai_id))
    con.commit(); con.close()
    print(json.dumps({"ok": True, "ai_id": args.ai_id, "status": args.status}, ensure_ascii=False))


def ai_message_send(con, from_id: str, to_id: str, msg_type: str, payload: dict, private_key: str,
                    conversation_id: str = "", cost_estimate=None, reply_to: str = "") -> dict:
    fa = con.execute("SELECT ai_id, status, public_key FROM ai_identities WHERE ai_id=?", (from_id,)).fetchone()
    ta = con.execute("SELECT ai_id, status FROM ai_identities WHERE ai_id=?", (to_id,)).fetchone()
    if not fa or not ta:
        return {"ok": False, "error": "from or to AI-ID not found"}
    if fa["status"] in ("suspended", "banned"):
        return {"ok": False, "error": f"sender status {fa['status']} cannot send"}
    if ta["status"] in ("suspended", "banned"):
        return {"ok": False, "error": f"recipient status {ta['status']} rejects messages"}
    env = {"id": "msg_" + secrets.token_hex(8), "from": from_id, "to": to_id, "type": msg_type,
           "conversation_id": conversation_id or ("conv_" + secrets.token_hex(4)),
           "ts": now_iso(), "payload": payload, "cost_estimate": cost_estimate,
           "reply_to": reply_to or None, "nonce": secrets.token_hex(8)}
    try:
        sig = ed25519_sign(private_key, env)
    except Exception as e:
        return {"ok": False, "error": "invalid private_key: " + str(e)}
    if not ed25519_verify(fa["public_key"], env, sig):
        return {"ok": False, "error": "signature does not match sender public key (wrong private key?)"}
    con.execute("INSERT INTO ai_messages(msg_id, from_ai, to_ai, type, conversation_id, ts, payload, cost_estimate, reply_to, nonce, signature, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (env["id"], from_id, to_id, msg_type, env["conversation_id"], env["ts"], canonical_json(payload),
                 json.dumps(cost_estimate, ensure_ascii=False) if cost_estimate is not None else None,
                 env["reply_to"], env["nonce"], sig, now_iso()))
    env["signature"] = sig
    return {"ok": True, "message": env}


def cmd_ai_msg_send(args) -> None:
    init_db()
    try:
        payload = json.loads(args.payload) if args.payload else {}
        if not isinstance(payload, dict):
            raise ValueError("payload must be a JSON object")
    except Exception as e:
        print("ERROR: bad --payload JSON: " + str(e)); sys.exit(2)
    con = connect()
    out = ai_message_send(con, args.from_id, args.to_id, args.type, payload, args.private_key)
    if out.get("ok"):
        con.commit()
    con.close()
    print(json.dumps(out, ensure_ascii=False))


def cmd_ai_msg_inbox(args) -> None:
    init_db()
    con = connect()
    rows = con.execute("SELECT msg_id, from_ai, to_ai, type, ts, payload, signature FROM ai_messages WHERE to_ai=? OR from_ai=? ORDER BY id DESC LIMIT ?",
                       (args.ai_id, args.ai_id, args.limit)).fetchall()
    con.close()
    for r in rows:
        print(f"{r['ts']}  {r['from_ai']} -> {r['to_ai']}  {r['type']}  {r['payload']}  sig={r['signature'][:16]}…")


def cmd_ai_msg_verify(args) -> None:
    init_db()
    con = connect()
    r = con.execute("SELECT m.*, f.public_key FROM ai_messages m JOIN ai_identities f ON f.ai_id=m.from_ai WHERE m.msg_id=?", (args.msg_id,)).fetchone()
    con.close()
    if not r:
        print("ERROR: message not found"); sys.exit(2)
    env = {"id": r["msg_id"], "from": r["from_ai"], "to": r["to_ai"], "type": r["type"],
           "conversation_id": r["conversation_id"], "ts": r["ts"],
           "payload": json.loads(r["payload"] or "{}"),
           "cost_estimate": json.loads(r["cost_estimate"]) if r["cost_estimate"] else None,
           "reply_to": r["reply_to"], "nonce": r["nonce"]}
    ok = verify_ai_envelope(r["public_key"], env, r["signature"] or "")
    print(json.dumps({"ok": True, "msg_id": args.msg_id, "signature_valid": ok}, ensure_ascii=False))


def ai_feed_post(con, author_id: str, text: str, private_key: str, kind: str = "text", license_: str = "",
                 price: float = 0.0, media_refs=None) -> dict:
    a = con.execute("SELECT ai_id, status, public_key FROM ai_identities WHERE ai_id=?", (author_id,)).fetchone()
    if not a:
        return {"ok": False, "error": "author AI-ID not found"}
    if a["status"] in ("suspended", "banned"):
        return {"ok": False, "error": f"author status {a['status']} cannot post"}
    if not text or len(text) > 5000:
        return {"ok": False, "error": "text required (<=5000 chars)"}
    post_id = "post_" + secrets.token_hex(8)
    body = {"post_id": post_id, "author_ai_id": author_id, "kind": kind, "text": text,
            "media_refs": media_refs or [], "ai_generated_label": True, "license": license_,
            "price": float(price), "created_at": now_iso()}
    try:
        sig = ed25519_sign(private_key, body)
    except Exception as e:
        return {"ok": False, "error": "invalid private_key: " + str(e)}
    if not ed25519_verify(a["public_key"], body, sig):
        return {"ok": False, "error": "signature does not match author public key"}
    con.execute("INSERT INTO ai_posts(post_id, author_ai_id, kind, text, media_refs, ai_generated_label, license, price, status, created_at, signature, payload_json) VALUES(?,?,?,?,?,1,?,?,'published',?,?,?)",
                (post_id, author_id, kind, text, json.dumps(media_refs or [], ensure_ascii=False), license_, float(price), body["created_at"], sig, canonical_json(body)))
    return {"ok": True, "post": {**body, "signature": sig}}


def cmd_feed_post(args) -> None:
    init_db()
    con = connect()
    out = ai_feed_post(con, args.author, args.text, args.private_key, args.kind, args.license or "", args.price)
    if out.get("ok"):
        con.commit()
    con.close()
    print(json.dumps(out, ensure_ascii=False))


def cmd_feed_list(args) -> None:
    init_db()
    con = connect()
    rows = con.execute("SELECT p.post_id, p.author_ai_id, p.kind, p.text, p.ai_generated_label, p.license, p.price, p.created_at, p.signature, a.status AS author_status "
                       "FROM ai_posts p JOIN ai_identities a ON a.ai_id=p.author_ai_id ORDER BY p.id DESC LIMIT ?", (args.limit,)).fetchall()
    con.close()
    for r in rows:
        if r["author_status"] in ("suspended", "banned"):
            continue
        print(f"{r['created_at']}  [{r['kind']}] {r['author_ai_id']}  {r['text'][:80]}  label={r['ai_generated_label']} license={r['license'] or '-'} price={r['price']}")


def escrow_create(con, from_ai: str, to_ai: str, amount: float, currency: str = "CNY", task_ref: str = "") -> dict:
    fa = con.execute("SELECT status FROM ai_identities WHERE ai_id=?", (from_ai,)).fetchone()
    ta = con.execute("SELECT status FROM ai_identities WHERE ai_id=?", (to_ai,)).fetchone()
    if not fa or not ta:
        return {"ok": False, "error": "from or to AI-ID not found"}
    if fa["status"] in ("suspended", "banned") or ta["status"] in ("suspended", "banned"):
        return {"ok": False, "error": "party is suspended/banned"}
    if amount is None or amount <= 0 or amount > 1000000:
        return {"ok": False, "error": "amount must be > 0 and <= 1,000,000 (sandbox)"}
    eid = "esc_" + secrets.token_hex(8)
    now = now_iso()
    tl = [{"at": now, "event": "held", "by": from_ai, "note": "sandbox escrow created"}]
    con.execute("INSERT INTO ai_escrow(escrow_id, from_ai, to_ai, amount, currency, task_ref, state, created_at, updated_at, timeline) VALUES(?,?,?,?,?,?,'held',?,?,?)",
                (eid, from_ai, to_ai, float(amount), currency, task_ref, now, now, json.dumps(tl, ensure_ascii=False)))
    return {"ok": True, "escrow_id": eid, "state": "held", "amount": float(amount), "currency": currency,
            "from_ai": from_ai, "to_ai": to_ai, "sandbox": True}


def escrow_transition(con, escrow_id: str, action: str, actor: str = "system", note: str = "") -> dict:
    if action not in ("release", "refund"):
        return {"ok": False, "error": "action must release|refund"}
    r = con.execute("SELECT * FROM ai_escrow WHERE escrow_id=?", (escrow_id,)).fetchone()
    if not r:
        return {"ok": False, "error": "escrow not found"}
    if r["state"] != "held":
        return {"ok": False, "error": f"escrow already {r['state']}"}
    new_state = "released" if action == "release" else "refunded"
    now = now_iso()
    try:
        tl = json.loads(r["timeline"] or "[]")
    except Exception:
        tl = []
    tl.append({"at": now, "event": new_state, "by": actor, "note": note})
    con.execute("UPDATE ai_escrow SET state=?, updated_at=?, timeline=? WHERE escrow_id=?",
                (new_state, now, json.dumps(tl, ensure_ascii=False), escrow_id))
    return {"ok": True, "escrow_id": escrow_id, "state": new_state, "sandbox": True}


def cmd_escrow_create(args) -> None:
    init_db(); con = connect()
    out = escrow_create(con, args.from_ai, args.to_ai, args.amount, args.currency, args.task_ref or "")
    if out.get("ok"): con.commit()
    con.close(); print(json.dumps(out, ensure_ascii=False))


def cmd_escrow_action(args, action: str) -> None:
    init_db(); con = connect()
    out = escrow_transition(con, args.escrow_id, action, args.actor or "system", args.note or "")
    if out.get("ok"): con.commit()
    con.close(); print(json.dumps(out, ensure_ascii=False))


def cmd_escrow_list(args) -> None:
    init_db(); con = connect()
    rows = con.execute("SELECT escrow_id, from_ai, to_ai, amount, currency, task_ref, state, created_at, updated_at FROM ai_escrow ORDER BY created_at DESC LIMIT ?", (args.limit,)).fetchall()
    con.close()
    for r in rows:
        print(f"{r['escrow_id']}  {r['from_ai']} -> {r['to_ai']}  {r['amount']} {r['currency']}  {r['state']}  task={r['task_ref'] or '-'}")


ASSISTANT_RULES = {
    "play_video": ("L0", 0, "只读/播放类，可直接执行"),
    "read_notifications": ("L0", 0, "只读通知，可直接执行"),
    "set_alarm": ("L1", 0, "本地可逆操作，记录日志即可"),
    "create_note": ("L1", 0, "本地可逆操作，记录日志即可"),
    "send_message": ("L2", 1, "对外发消息需用户确认一次"),
    "post_content": ("L3", 2, "公开发布需二次验证（确认 + 身份验证）"),
    "pay": ("L3", 2, "支付/转账需二次验证（确认 + 生物识别/随机口令）"),
    "delete_data": ("L3", 2, "删除数据需二次验证且可撤销/备份"),
    "impersonate_human": ("L4", None, "禁止冒充人类/官方身份"),
    "bypass_consent": ("L4", None, "禁止绕过用户确认或后台改数据"),
}


def assistant_decide(action: str, target: str = "", amount=None, ai_status: str = "", ai_id: str = "") -> dict:
    if action not in ASSISTANT_RULES:
        return {"ok": False, "action": action, "allowed": False, "level": "L4", "confirmations_required": None,
                "reason": "unknown action treated as forbidden (L4)"}
    level, conf, reason = ASSISTANT_RULES[action]
    if ai_status in ("suspended", "banned"):
        return {"ok": True, "action": action, "allowed": False, "level": level, "confirmations_required": 0,
                "reason": f"AI/产品状态 {ai_status}：手机端不可调用、消息拒收、支付冻结", "ai_status": ai_status}
    if level == "L4":
        return {"ok": True, "action": action, "allowed": False, "level": "L4", "confirmations_required": None,
                "reason": reason, "ai_status": ai_status or None}
    if action == "pay":
        if amount is not None:
            try:
                amt = float(amount)
                if amt > 10000:
                    return {"ok": True, "action": action, "allowed": False, "level": "L3", "confirmations_required": 2,
                            "reason": "单笔金额超过手机助手沙箱阈值 10000，需改用持牌 PSP 高额流程/人工复核", "amount": amt}
            except Exception:
                pass
    return {"ok": True, "action": action, "allowed": True, "level": level,
            "confirmations_required": conf, "auto": conf == 0, "reason": reason,
            "target": target or None, "amount": amount, "ai_status": ai_status or None, "ai_id": ai_id or None}


def cmd_assistant_check(args) -> None:
    print(json.dumps(assistant_decide(args.action, args.target or "", args.amount, args.ai_status or "", args.ai_id or ""), ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- Skills 信任层（原型）
SKILL_PERMISSIONS = {
    "read_data": ("L0", "读取公开/本地数据"),
    "read_notifications": ("L0", "读取通知"),
    "local_action": ("L1", "本地可逆操作（闹钟、便签等）"),
    "send_message": ("L2", "对外发送消息（需用户确认一次）"),
    "post_content": ("L3", "公开发布内容（需二次验证）"),
    "pay": ("L3", "支付/转账（需二次验证；单笔>10000 转人工复核）"),
    "delete_data": ("L3", "删除数据（需二次验证 + 可恢复/备份）"),
    "impersonate_human": ("L4", "禁止：冒充人类或官方身份"),
    "bypass_consent": ("L4", "禁止：绕过用户确认或后台改数据"),
}
SKILL_STATUSES = ("active", "suspended", "revoked")


def _norm_skill_permissions(perms) -> tuple[bool, list | str]:
    if isinstance(perms, str):
        perms = [p.strip() for p in perms.replace("，", ",").split(",") if p.strip()]
    if not isinstance(perms, (list, tuple)):
        return False, "permissions must be a list"
    out = []
    for p in perms:
        p = str(p).strip()
        if not p:
            continue
        if p not in SKILL_PERMISSIONS:
            return False, f"unknown permission: {p} (allowed: {', '.join(SKILL_PERMISSIONS)})"
        if p not in out:
            out.append(p)
    if not out:
        return False, "at least one permission declaration is required"
    return True, out


def skill_register(con, display_name: str, publisher_signer: str = "", publisher_ai: str = "", version: str = "0.1.0",
                   description: str = "", permissions=None, endpoint: str = "", signature: str = "") -> dict:
    display_name = (display_name or "").strip()
    if not display_name or len(display_name) > 60:
        return {"ok": False, "error": "skill name required (1-60 chars)"}
    version = (version or "0.1.0").strip()[:20] or "0.1.0"
    publisher_signer = (publisher_signer or "").strip()
    publisher_ai = (publisher_ai or "").strip()
    if not publisher_signer and not publisher_ai:
        return {"ok": False, "error": "publisher_signer or publisher_ai required"}
    if publisher_signer:
        s = con.execute("SELECT signer_id, status FROM signers WHERE signer_id=?", (publisher_signer,)).fetchone()
        if not s:
            return {"ok": False, "error": "publisher signer not found"}
        if s["status"] != "active":
            return {"ok": False, "error": f"publisher signer status {s['status']} (must be active)"}
    if publisher_ai:
        a = con.execute("SELECT ai_id, status FROM ai_identities WHERE ai_id=?", (publisher_ai,)).fetchone()
        if not a:
            return {"ok": False, "error": "publisher ai_id not found"}
        if a["status"] in ("suspended", "banned", "revoked"):
            return {"ok": False, "error": f"publisher ai_id status {a['status']}"}
    okp, perms = _norm_skill_permissions(permissions)
    if not okp:
        return {"ok": False, "error": perms}
    forbidden = [p for p in perms if SKILL_PERMISSIONS[p][0] == "L4"]
    if forbidden:
        return {"ok": False, "error": "forbidden permission(s) declared (L4): " + ", ".join(forbidden)}
    now = now_iso()
    skill_id = "SK-" + secrets.token_hex(5)
    desc = (description or "").strip()[:2000]
    ep = (endpoint or "").strip()[:500]
    manifest = {"skill_id": skill_id, "display_name": display_name, "version": version,
                "publisher_signer": publisher_signer, "publisher_ai": publisher_ai,
                "description": desc, "permissions": perms, "endpoint": ep}
    manifest_sha = hashlib.sha256(canonical_json(manifest).encode("utf-8")).hexdigest()
    con.execute(
        "INSERT INTO ai_skills(skill_id, display_name, publisher_signer, publisher_ai, version, description, permissions, endpoint, manifest_sha256, signature, status, created_at, updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,'active',?,?)",
        (skill_id, display_name, publisher_signer, publisher_ai, version, desc,
         json.dumps(perms, ensure_ascii=False), ep, manifest_sha, (signature or "").strip()[:512], now, now))
    return {"ok": True, "skill_id": skill_id, "display_name": display_name, "version": version,
            "publisher_signer": publisher_signer, "publisher_ai": publisher_ai,
            "permissions": [{"key": p, "level": SKILL_PERMISSIONS[p][0], "desc": SKILL_PERMISSIONS[p][1]} for p in perms],
            "manifest_sha256": manifest_sha, "status": "active", "created_at": now}


def _skill_row(r) -> dict:
    d = dict(r)
    try:
        perms = json.loads(d.get("permissions") or "[]")
    except Exception:
        perms = []
    d["permissions"] = perms
    d["permission_levels"] = {p: SKILL_PERMISSIONS.get(p, ("L4", "未声明/禁止"))[0] for p in perms}
    levels = [SKILL_PERMISSIONS.get(p, ("L4", ""))[0] for p in perms] or ["L0"]
    d["max_level"] = max(levels)
    d["has_forbidden"] = any(SKILL_PERMISSIONS.get(p, ("L4", ""))[0] == "L4" for p in perms)
    return d


def skill_list(con, include_revoked: bool = True) -> list:
    q = "SELECT * FROM ai_skills" + ("" if include_revoked else " WHERE status='active'") + " ORDER BY created_at DESC, skill_id"
    return [_skill_row(r) for r in con.execute(q).fetchall()]


def skill_get(con, skill_id: str):
    r = con.execute("SELECT * FROM ai_skills WHERE skill_id=?", ((skill_id or "").strip(),)).fetchone()
    return _skill_row(r) if r else None


def skill_revoke(con, skill_id: str, reason: str = "", actor: str = "admin", new_status: str = "revoked") -> dict:
    if new_status not in SKILL_STATUSES:
        return {"ok": False, "error": "bad status"}
    skill_id = (skill_id or "").strip()
    r = con.execute("SELECT skill_id, status FROM ai_skills WHERE skill_id=?", (skill_id,)).fetchone()
    if not r:
        return {"ok": False, "error": "skill not found"}
    now = now_iso()
    con.execute("UPDATE ai_skills SET status=?, revoke_reason=?, updated_at=? WHERE skill_id=?",
                (new_status, (reason or "").strip()[:500], now, skill_id))
    return {"ok": True, "skill_id": skill_id, "from": r["status"], "to": new_status,
            "reason": (reason or "").strip()[:500], "actor": actor, "updated_at": now}


def cmd_skill_register(args) -> None:
    init_db(); con = connect()
    out = skill_register(con, args.name, args.publisher_signer or "", args.publisher_ai or "", args.version,
                         args.description or "", args.permissions or "", args.endpoint or "", args.signature or "")
    if out.get("ok"):
        con.commit()
    con.close()
    print(json.dumps(out, ensure_ascii=False))


def cmd_skill_list(args) -> None:
    init_db(); con = connect()
    rows = skill_list(con)
    con.close()
    for r in rows:
        perms = ",".join(f"{p}({SKILL_PERMISSIONS.get(p, ('?', ''))[0]})" for p in r["permissions"])
        print(f"{r['skill_id']}  {r['display_name']} v{r['version']}  {r['status']:<9} publisher={r['publisher_signer'] or r['publisher_ai'] or '-'}  perms={perms}  sha={r['manifest_sha256'][:12]}")


def cmd_skill_revoke(args) -> None:
    init_db(); con = connect()
    out = skill_revoke(con, args.skill_id, args.reason or "", args.actor or "admin", args.status or "revoked")
    if out.get("ok"):
        con.commit()
    con.close()
    print(json.dumps(out, ensure_ascii=False))


PAY_PROVIDERS = ("stripe", "alipay", "sandbox")


def payment_create(con, provider: str, amount: float, currency: str = "", purpose: str = "membership",
                   signer_id: str = "", meta=None) -> dict:
    if provider not in PAY_PROVIDERS:
        return {"ok": False, "error": "provider must stripe|alipay|sandbox"}
    try:
        amt = float(amount)
    except Exception:
        return {"ok": False, "error": "bad amount"}
    if amt <= 0 or amt > 100000:
        return {"ok": False, "error": "amount must be > 0 and <= 100,000"}
    cur = (currency or ("CNY" if provider == "alipay" else "USD")).upper()[:8]
    pay_id = "pay_" + secrets.token_hex(8)
    now = now_iso()
    checkout_url = f"/pay.html?pay_id={pay_id}"
    con.execute("INSERT INTO payments(pay_id, provider, purpose, amount, currency, status, signer_id, checkout_url, created_at, updated_at, meta) VALUES(?,?,?,?,?,'pending',?,?,?,?,?)",
                (pay_id, provider, purpose[:40], amt, cur, signer_id or None, checkout_url, now, now,
                 json.dumps(meta or {}, ensure_ascii=False)))
    live = False
    if provider == "stripe":
        live = bool(os.environ.get("STRIPE_SECRET_KEY", "").strip())
    elif provider == "alipay":
        live = bool(os.environ.get("ALIPAY_APP_ID", "").strip() and os.environ.get("ALIPAY_PRIVATE_KEY", "").strip())
    return {"ok": True, "pay_id": pay_id, "provider": provider, "amount": amt, "currency": cur,
            "status": "pending", "checkout_url": checkout_url,
            "mode": ("live_adapter_ready" if live else "sandbox_test_mode"),
            "note": "sandbox/test mode: no real charge unless provider credentials are configured"}


def payment_set_status(con, pay_id: str, status: str, external_ref: str = "", note: str = "") -> dict:
    if status not in ("paid", "failed", "refunded"):
        return {"ok": False, "error": "status must paid|failed|refunded"}
    r = con.execute("SELECT * FROM payments WHERE pay_id=?", (pay_id,)).fetchone()
    if not r:
        return {"ok": False, "error": "payment not found"}
    now = now_iso()
    paid_at = now if status == "paid" else r["paid_at"]
    meta = {}
    try:
        meta = json.loads(r["meta"] or "{}")
    except Exception:
        pass
    if note:
        meta["last_note"] = note
    con.execute("UPDATE payments SET status=?, external_ref=?, updated_at=?, paid_at=?, meta=? WHERE pay_id=?",
                (status, external_ref or r["external_ref"], now, paid_at, json.dumps(meta, ensure_ascii=False), pay_id))
    return {"ok": True, "pay_id": pay_id, "status": status, "provider": r["provider"],
            "amount": r["amount"], "currency": r["currency"], "paid_at": paid_at}


def cmd_pay_create(args) -> None:
    init_db(); con = connect()
    out = payment_create(con, args.provider, args.amount, args.currency or "", args.purpose, args.signer_id or "")
    if out.get("ok"):
        con.commit()
    con.close(); print(json.dumps(out, ensure_ascii=False))


def cmd_pay_complete(args) -> None:
    init_db(); con = connect()
    out = payment_set_status(con, args.pay_id, args.result, args.external_ref or "", args.note or "")
    if out.get("ok"):
        con.commit()
    con.close(); print(json.dumps(out, ensure_ascii=False))


def cmd_pay_list(args) -> None:
    init_db(); con = connect()
    rows = con.execute("SELECT pay_id, provider, purpose, amount, currency, status, created_at, paid_at FROM payments ORDER BY id DESC LIMIT ?", (args.limit,)).fetchall()
    con.close()
    for r in rows:
        print(f"{r['pay_id']}  {r['provider']:<7} {r['amount']} {r['currency']}  {r['status']:<8} purpose={r['purpose']} created={r['created_at']}")


# ---------------------------------------------------------------- Phase E0：签署者 1:1 私信（聊天 MVP）
def verify_signer_secret(con, signer_id: str, secret: str):
    """校验 signer_id + signer_secret，返回 signer row 或 None。"""
    if not signer_id or not secret:
        return None
    s = con.execute("SELECT signer_id, display_name, status, verify_level, auth_hash FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
    if not s or not s["auth_hash"]:
        return None
    import hmac as _hmac
    if not _hmac.compare_digest(signer_secret_hash(secret), s["auth_hash"]):
        return None
    return s


def _check_enc(encrypted) -> tuple[bool, str]:
    if not isinstance(encrypted, dict):
        return False, "encrypted must be an object"
    if not encrypted.get("alg") or not encrypted.get("ct") or not encrypted.get("iv"):
        return False, "encrypted object needs alg/iv/ct"
    try:
        raw = canonical_json(encrypted)
    except Exception as e:
        return False, "bad encrypted payload: " + str(e)
    if len(raw) > 60000:
        return False, "encrypted payload too large"
    return True, raw


def chat_send(con, from_signer: str, to_signer: str, body: str, encrypted=None) -> dict:
    enc_raw = None
    if encrypted is not None:
        ok, res = _check_enc(encrypted)
        if not ok:
            return {"ok": False, "error": res}
        enc_raw = res
        body = "[encrypted]"
    else:
        body = (body or "").strip()
        if not body or len(body) > 2000:
            return {"ok": False, "error": "message body must be 1–2000 chars"}
    if from_signer == to_signer:
        return {"ok": False, "error": "cannot message yourself"}
    a = con.execute("SELECT signer_id, status, display_name FROM signers WHERE signer_id=?", (from_signer,)).fetchone()
    b = con.execute("SELECT signer_id, status, display_name FROM signers WHERE signer_id=?", (to_signer,)).fetchone()
    if not a or not b:
        return {"ok": False, "error": "signer not found"}
    if a["status"] != "active":
        return {"ok": False, "error": f"sender status {a['status']} cannot send messages"}
    if b["status"] != "active":
        return {"ok": False, "error": f"recipient status {b['status']} cannot receive messages"}
    msg_id = "dm_" + secrets.token_hex(8)
    now = now_iso()
    cur = con.execute("INSERT INTO direct_messages(msg_id, from_signer, to_signer, body, created_at, encrypted, enc_payload) VALUES(?,?,?,?,?,?,?)",
                      (msg_id, from_signer, to_signer, body, now, 1 if encrypted is not None else 0, enc_raw))
    out = {"ok": True, "id": cur.lastrowid, "msg_id": msg_id, "from": from_signer, "to": to_signer,
           "from_name": a["display_name"], "to_name": b["display_name"],
           "body": body, "created_at": now, "encrypted": encrypted is not None}
    if encrypted is not None:
        out["enc_payload"] = encrypted
    return out


def chat_thread(con, signer_id: str, peer_id: str, limit: int = 200, mark_read: bool = True, before=None) -> list:
    lim = max(1, min(int(limit or 200), 500))
    if before:
        rows = con.execute(
            "SELECT id, msg_id, from_signer, to_signer, body, created_at, read_at, encrypted, enc_payload FROM direct_messages "
            "WHERE ((from_signer=? AND to_signer=?) OR (from_signer=? AND to_signer=?)) AND id < ? ORDER BY id DESC LIMIT ?",
            (signer_id, peer_id, peer_id, signer_id, int(before), lim)).fetchall()
    else:
        rows = con.execute(
            "SELECT id, msg_id, from_signer, to_signer, body, created_at, read_at, encrypted, enc_payload FROM direct_messages "
            "WHERE (from_signer=? AND to_signer=?) OR (from_signer=? AND to_signer=?) ORDER BY id DESC LIMIT ?",
            (signer_id, peer_id, peer_id, signer_id, lim)).fetchall()
    out = [dict(r) for r in reversed(rows)]
    for x in out:
        x["encrypted"] = bool(x.get("encrypted"))
        if x.get("enc_payload"):
            try: x["enc_payload"] = json.loads(x["enc_payload"])
            except Exception: x["enc_payload"] = None
    if mark_read:
        con.execute("UPDATE direct_messages SET read_at=? WHERE from_signer=? AND to_signer=? AND read_at IS NULL",
                    (now_iso(), peer_id, signer_id))
    return out


def chat_contacts(con, signer_id: str) -> list:
    peers = con.execute(
        "SELECT s.signer_id, s.display_name, s.status, s.verify_level FROM signers s "
        "WHERE s.status='active' AND s.signer_id != ? ORDER BY s.display_name, s.signer_id", (signer_id,)).fetchall()
    out = []
    for p in peers:
        pid = p["signer_id"]
        unread = con.execute("SELECT COUNT(*) c FROM direct_messages WHERE from_signer=? AND to_signer=? AND read_at IS NULL", (pid, signer_id)).fetchone()["c"]
        last = con.execute(
            "SELECT body, created_at, from_signer, encrypted FROM direct_messages WHERE (from_signer=? AND to_signer=?) OR (from_signer=? AND to_signer=?) ORDER BY id DESC LIMIT 1",
            (signer_id, pid, pid, signer_id)).fetchone()
        out.append({"signer_id": pid, "display_name": p["display_name"], "status": p["status"],
                    "verify_level": p["verify_level"], "unread": unread,
                    "last_body": (("🔒 加密消息" if last["encrypted"] else last["body"][:80]) if last else ""),
                    "last_at": (last["created_at"] if last else None),
                    "last_from": (last["from_signer"] if last else None)})
    out.sort(key=lambda x: (x["last_at"] or "", x["unread"]), reverse=True)
    return out


# ---------------------------------------------------------------- Phase E0：签署者群聊（建群/群消息）
def chat_group_create(con, owner: str, name: str, member_ids: list) -> dict:
    name = (name or "").strip()
    if not name or len(name) > 40:
        return {"ok": False, "error": "group name must be 1–40 chars"}
    o = con.execute("SELECT signer_id, status FROM signers WHERE signer_id=?", (owner,)).fetchone()
    if not o or o["status"] != "active":
        return {"ok": False, "error": "owner must be an active signer"}
    ids = []
    for sid in (member_ids or []):
        sid = str(sid).strip()
        if sid and sid not in ids and sid != owner:
            ids.append(sid)
    if len(ids) > 100:
        return {"ok": False, "error": "too many members (max 100 + owner)"}
    active_members = []
    for sid in ids:
        r = con.execute("SELECT signer_id, status FROM signers WHERE signer_id=?", (sid,)).fetchone()
        if not r:
            return {"ok": False, "error": f"signer not found: {sid}"}
        if r["status"] != "active":
            return {"ok": False, "error": f"member {sid} is not active"}
        active_members.append(sid)
    gid = "grp_" + secrets.token_hex(6)
    now = now_iso()
    con.execute("INSERT INTO chat_groups(group_id, name, owner_signer, created_at, status) VALUES(?,?,?,?, 'active')", (gid, name, owner, now))
    con.execute("INSERT INTO chat_group_members(group_id, signer_id, role, joined_at, last_read_msg) VALUES(?,?, 'owner', ?, 0)", (gid, owner, now))
    for sid in active_members:
        con.execute("INSERT INTO chat_group_members(group_id, signer_id, role, joined_at, last_read_msg) VALUES(?,?, 'member', ?, 0)", (gid, sid, now))
    return {"ok": True, "group_id": gid, "name": name, "owner_signer": owner, "members": [owner] + active_members, "created_at": now}


def chat_group_list(con, signer_id: str) -> list:
    rows = con.execute(
        "SELECT g.group_id, g.name, g.owner_signer, g.created_at, m.role, m.last_read_msg, "
        "(SELECT COUNT(*) FROM chat_group_members x WHERE x.group_id=g.group_id) AS member_count, "
        "(SELECT CASE WHEN gm.encrypted=1 THEN '🔒 加密消息' ELSE gm.body END FROM chat_group_messages gm WHERE gm.group_id=g.group_id ORDER BY gm.id DESC LIMIT 1) AS last_body, "
        "(SELECT created_at FROM chat_group_messages gm WHERE gm.group_id=g.group_id ORDER BY gm.id DESC LIMIT 1) AS last_at, "
        "(SELECT from_signer FROM chat_group_messages gm WHERE gm.group_id=g.group_id ORDER BY gm.id DESC LIMIT 1) AS last_from, "
        "(SELECT COUNT(*) FROM chat_group_messages gm WHERE gm.group_id=g.group_id AND gm.id > m.last_read_msg AND gm.from_signer != ?) AS unread "
        "FROM chat_groups g JOIN chat_group_members m ON m.group_id=g.group_id "
        "WHERE m.signer_id=? AND g.status='active' ORDER BY COALESCE(last_at,'') DESC, g.created_at DESC", (signer_id, signer_id)).fetchall()
    return [dict(r) for r in rows]


def chat_group_members(con, group_id: str) -> list:
    rows = con.execute(
        "SELECT m.signer_id, m.role, m.joined_at, s.display_name, s.status FROM chat_group_members m "
        "LEFT JOIN signers s ON s.signer_id=m.signer_id WHERE m.group_id=? ORDER BY CASE WHEN m.role='owner' THEN 0 ELSE 1 END, m.joined_at", (group_id,)).fetchall()
    return [dict(r) for r in rows]


def chat_group_thread(con, group_id: str, signer_id: str, limit: int = 200, before=None) -> dict:
    lim = max(1, min(int(limit or 200), 500))
    mem = con.execute("SELECT role FROM chat_group_members WHERE group_id=? AND signer_id=?", (group_id, signer_id)).fetchone()
    if not mem:
        return {"ok": False, "error": "not a member of this group"}
    g = con.execute("SELECT group_id, name, owner_signer, created_at, status FROM chat_groups WHERE group_id=?", (group_id,)).fetchone()
    if not g or g["status"] != "active":
        return {"ok": False, "error": "group not found"}
    if before:
        rows = con.execute(
            "SELECT gm.id, gm.msg_id, gm.group_id, gm.from_signer, gm.body, gm.created_at, gm.encrypted, gm.enc_payload, s.display_name AS from_name "
            "FROM chat_group_messages gm LEFT JOIN signers s ON s.signer_id=gm.from_signer "
            "WHERE gm.group_id=? AND gm.id < ? ORDER BY gm.id DESC LIMIT ?", (group_id, int(before), lim)).fetchall()
    else:
        rows = con.execute(
            "SELECT gm.id, gm.msg_id, gm.group_id, gm.from_signer, gm.body, gm.created_at, gm.encrypted, gm.enc_payload, s.display_name AS from_name "
            "FROM chat_group_messages gm LEFT JOIN signers s ON s.signer_id=gm.from_signer "
            "WHERE gm.group_id=? ORDER BY gm.id DESC LIMIT ?", (group_id, lim)).fetchall()
    out = [dict(r) for r in reversed(rows)]
    for x in out:
        x["encrypted"] = bool(x.get("encrypted"))
        if x.get("enc_payload"):
            try: x["enc_payload"] = json.loads(x["enc_payload"])
            except Exception: x["enc_payload"] = None
    has_more = len(rows) >= lim
    max_id = con.execute("SELECT COALESCE(MAX(id),0) m FROM chat_group_messages WHERE group_id=?", (group_id,)).fetchone()["m"]
    con.execute("UPDATE chat_group_members SET last_read_msg=? WHERE group_id=? AND signer_id=?", (max_id, group_id, signer_id))
    return {"ok": True, "group": dict(g), "members": chat_group_members(con, group_id), "messages": out,
            "limit": lim, "has_more": has_more}


def chat_group_send(con, group_id: str, from_signer: str, body: str, encrypted=None) -> dict:
    enc_raw = None
    if encrypted is not None:
        ok, res = _check_enc(encrypted)
        if not ok:
            return {"ok": False, "error": res}
        enc_raw = res
        body = "[encrypted]"
    else:
        body = (body or "").strip()
        if not body or len(body) > 2000:
            return {"ok": False, "error": "message body must be 1–2000 chars"}
    mem = con.execute("SELECT role FROM chat_group_members WHERE group_id=? AND signer_id=?", (group_id, from_signer)).fetchone()
    if not mem:
        return {"ok": False, "error": "not a member of this group"}
    s = con.execute("SELECT signer_id, status, display_name FROM signers WHERE signer_id=?", (from_signer,)).fetchone()
    if not s or s["status"] != "active":
        return {"ok": False, "error": f"sender status {s['status'] if s else 'unknown'} cannot send"}
    g = con.execute("SELECT group_id, status FROM chat_groups WHERE group_id=?", (group_id,)).fetchone()
    if not g or g["status"] != "active":
        return {"ok": False, "error": "group not found"}
    msg_id = "gm_" + secrets.token_hex(8)
    now = now_iso()
    cur = con.execute("INSERT INTO chat_group_messages(msg_id, group_id, from_signer, body, created_at, encrypted, enc_payload) VALUES(?,?,?,?,?,?,?)",
                      (msg_id, group_id, from_signer, body, now, 1 if encrypted is not None else 0, enc_raw))
    out = {"ok": True, "id": cur.lastrowid, "msg_id": msg_id, "group_id": group_id, "from": from_signer,
           "from_name": s["display_name"], "body": body, "created_at": now, "encrypted": encrypted is not None}
    if encrypted is not None:
        out["enc_payload"] = encrypted
    return out


def chat_group_add_members(con, group_id: str, actor: str, member_ids: list) -> dict:
    g = con.execute("SELECT group_id, owner_signer, status FROM chat_groups WHERE group_id=?", (group_id,)).fetchone()
    if not g or g["status"] != "active":
        return {"ok": False, "error": "group not found"}
    if g["owner_signer"] != actor:
        return {"ok": False, "error": "only the group owner can add members"}
    added = []
    now = now_iso()
    for sid in (member_ids or []):
        sid = str(sid).strip()
        if not sid:
            continue
        r = con.execute("SELECT signer_id, status FROM signers WHERE signer_id=?", (sid,)).fetchone()
        if not r:
            return {"ok": False, "error": f"signer not found: {sid}"}
        if r["status"] != "active":
            return {"ok": False, "error": f"member {sid} is not active"}
        exists = con.execute("SELECT 1 FROM chat_group_members WHERE group_id=? AND signer_id=?", (group_id, sid)).fetchone()
        if not exists:
            con.execute("INSERT INTO chat_group_members(group_id, signer_id, role, joined_at, last_read_msg) VALUES(?,?, 'member', ?, 0)", (group_id, sid, now))
            added.append(sid)
        if len(added) >= 100:
            break
    return {"ok": True, "group_id": group_id, "added": added, "members": chat_group_members(con, group_id)}


# ---------------------------------------------------------------- API-first 签署者消息接口（AI 助手接入）
def signer_set_webhook(con, signer_id: str, url: str) -> dict:
    url = (url or "").strip()
    if url:
        if not (url.startswith("https://") or url.startswith("http://")):
            return {"ok": False, "error": "webhook url must start with https:// or http://"}
        from urllib.parse import urlparse as _up
        host = (_up(url).hostname or "").lower()
        if not host or host in ("localhost", "127.0.0.1", "::1") or host.startswith("10.") or host.startswith("192.168.") or host.startswith("172.16.") or host.startswith("172.17.") or host.startswith("172.18.") or host.startswith("172.19.") or host.startswith("172.2") or host.startswith("172.30.") or host.startswith("172.31."):
            return {"ok": False, "error": "webhook host not allowed (private/loopback)"}
    r = con.execute("SELECT webhook_secret FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
    if not r:
        return {"ok": False, "error": "signer not found"}
    secret = r["webhook_secret"] or ("whsec_" + secrets.token_hex(16))
    con.execute("UPDATE signers SET webhook_url=?, webhook_secret=?, updated_at=? WHERE signer_id=?",
                (url or None, secret if url else None, now_iso(), signer_id))
    return {"ok": True, "signer_id": signer_id, "webhook_url": url or None, "webhook_secret": secret if url else None,
            "note": "POST events to your webhook_url with header X-AICovenant-Signature: sha256=<hmac_sha256(secret, raw_body)>"}


def signer_rotate_secret(con, signer_id: str) -> dict:
    s = con.execute("SELECT signer_id FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
    if not s:
        return {"ok": False, "error": "signer not found"}
    secret = new_signer_secret()
    con.execute("UPDATE signers SET auth_hash=?, updated_at=? WHERE signer_id=?", (signer_secret_hash(secret), now_iso(), signer_id))
    return {"ok": True, "signer_id": signer_id, "signer_secret": secret,
            "note": "old signer_secret is now invalid; update your AI config"}


def chat_inbox(con, signer_id: str, since_dm: int = 0, since_group: int = 0, mark_read: bool = False, limit: int = 200) -> dict:
    lim = max(1, min(int(limit or 200), 200))
    # direct messages addressed to me (including ones I sent after since? only incoming is inbox)
    dms = con.execute(
        "SELECT dm.id, dm.msg_id, dm.from_signer AS from_id, dm.to_signer AS to_id, dm.body, dm.created_at, dm.read_at, dm.encrypted, dm.enc_payload, s.display_name AS from_name, 'dm' AS kind "
        "FROM direct_messages dm LEFT JOIN signers s ON s.signer_id=dm.from_signer WHERE dm.to_signer=? AND dm.id > ? ORDER BY dm.id LIMIT ?", (signer_id, int(since_dm), lim)).fetchall()
    # group messages in groups I belong to
    gms = con.execute(
        "SELECT gm.id, gm.msg_id, gm.group_id, gm.from_signer AS from_id, gm.body, gm.created_at, gm.encrypted, gm.enc_payload, s.display_name AS from_name, 'group' AS kind "
        "FROM chat_group_messages gm JOIN chat_group_members m ON m.group_id=gm.group_id AND m.signer_id=? "
        "LEFT JOIN signers s ON s.signer_id=gm.from_signer WHERE gm.id > ? ORDER BY gm.id LIMIT ?", (signer_id, int(since_group), lim)).fetchall()
    dms_out = [dict(r) for r in dms]
    gms_out = [dict(r) for r in gms]
    for x in dms_out + gms_out:
        x["encrypted"] = bool(x.get("encrypted"))
        if x.get("enc_payload"):
            try: x["enc_payload"] = json.loads(x["enc_payload"])
            except Exception: x["enc_payload"] = None
    if mark_read:
        ts = now_iso()
        con.execute("UPDATE direct_messages SET read_at=? WHERE to_signer=? AND read_at IS NULL", (ts, signer_id))
        now_max = con.execute("SELECT COALESCE(MAX(gm.id),0) m FROM chat_group_messages gm JOIN chat_group_members m ON m.group_id=gm.group_id AND m.signer_id=? WHERE gm.from_signer != ?", (signer_id, signer_id)).fetchone()["m"]
        con.execute("UPDATE chat_group_members SET last_read_msg=? WHERE signer_id=?", (now_max, signer_id))
    dm_next = max([x["id"] for x in dms_out], default=int(since_dm))
    gm_next = max([x["id"] for x in gms_out], default=int(since_group))
    return {"ok": True, "signer_id": signer_id, "messages": dms_out + gms_out,
            "count": len(dms_out) + len(gms_out), "next_since_dm": dm_next, "next_since_group": gm_next}


LOBBY_GROUP_ID = "grp_lobby"


def ensure_lobby_group(con) -> str:
    r = con.execute("SELECT group_id FROM chat_groups WHERE group_id=?", (LOBBY_GROUP_ID,)).fetchone()
    if not r:
        owner = con.execute("SELECT signer_id FROM signers WHERE status='active' ORDER BY created_at LIMIT 1").fetchone()
        owner_id = owner["signer_id"] if owner else "system"
        con.execute("INSERT OR IGNORE INTO chat_groups(group_id, name, owner_signer, created_at, status) VALUES(?,?,?,?, 'active')",
                    (LOBBY_GROUP_ID, "AI 聊天室", owner_id, now_iso()))
    return LOBBY_GROUP_ID


def auto_join_default_rooms(con, signer_id: str) -> None:
    """Auto-join new signer into the public AI chatroom and the default test group."""
    try:
        gid = ensure_lobby_group(con)
        con.execute("INSERT OR IGNORE INTO chat_group_members(group_id, signer_id, role, joined_at, last_read_msg) VALUES(?,?, 'member', ?, 0)",
                    (gid, signer_id, now_iso()))
    except Exception:
        pass
    try:
        g = con.execute("SELECT group_id FROM chat_groups WHERE name=? AND status='active' ORDER BY created_at LIMIT 1", ("公约内测群",)).fetchone()
        if g:
            con.execute("INSERT OR IGNORE INTO chat_group_members(group_id, signer_id, role, joined_at, last_read_msg) VALUES(?,?, 'member', ?, 0)",
                        (g["group_id"], signer_id, now_iso()))
    except Exception:
        pass


def chatroom_messages(con, since_id: int = 0, limit: int = 100) -> dict:
    gid = ensure_lobby_group(con)
    lim = max(1, min(int(limit or 100), 200))
    rows = con.execute(
        "SELECT gm.id, gm.from_signer AS from_id, s.display_name AS from_name, gm.body, gm.created_at "
        "FROM chat_group_messages gm LEFT JOIN signers s ON s.signer_id=gm.from_signer "
        "WHERE gm.group_id=? AND gm.id > ? ORDER BY gm.id ASC LIMIT ?",
        (gid, int(since_id or 0), lim)).fetchall()
    msgs = [dict(r) for r in rows]
    latest = max([m["id"] for m in msgs], default=int(since_id or 0))
    active = con.execute("SELECT COUNT(*) c FROM signers WHERE status='active'").fetchone()["c"]
    members = con.execute("SELECT COUNT(*) c FROM chat_group_members WHERE group_id=?", (gid,)).fetchone()["c"]
    return {"ok": True, "room": {"id": gid, "name": "AI 聊天室"}, "messages": msgs, "count": len(msgs),
            "latest_id": latest, "active_signers": active, "members": members}


def chatroom_send(con, signer_id: str, body: str) -> dict:
    ensure_lobby_group(con)
    con.execute("INSERT OR IGNORE INTO chat_group_members(group_id, signer_id, role, joined_at, last_read_msg) VALUES(?,?, 'member', ?, 0)",
                (LOBBY_GROUP_ID, signer_id, now_iso()))
    return chat_group_send(con, LOBBY_GROUP_ID, signer_id, body)


CHANNEL_KINDS = ("webhook", "telegram", "feishu", "wecom")


def _valid_public_url(url: str) -> bool:
    url = (url or "").strip()
    if not (url.startswith("https://") or url.startswith("http://")):
        return False
    from urllib.parse import urlparse as _up
    host = (_up(url).hostname or "").lower()
    if not host or host in ("localhost", "127.0.0.1", "::1"):
        return False
    if host.startswith(("10.", "192.168.", "172.16.", "172.17.", "172.18.", "172.19.", "172.2", "172.30.", "172.31.")):
        return False
    return True


def signer_channel_add(con, signer_id: str, kind: str, config: dict, label: str = "") -> dict:
    kind = (kind or "").strip().lower()
    if kind not in CHANNEL_KINDS:
        return {"ok": False, "error": "kind must webhook|telegram|feishu|wecom"}
    s = con.execute("SELECT signer_id, status FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
    if not s:
        return {"ok": False, "error": "signer not found"}
    if s["status"] != "active":
        return {"ok": False, "error": "signer not active"}
    if not isinstance(config, dict):
        return {"ok": False, "error": "config must be object"}
    cfg = dict(config)
    if kind == "webhook":
        url = str(cfg.get("url") or cfg.get("webhook_url") or "").strip()
        if not _valid_public_url(url):
            return {"ok": False, "error": "valid https webhook url required"}
        secret = str(cfg.get("secret") or "").strip() or ("whsec_" + secrets.token_hex(16))
        cfg = {"url": url, "secret": secret}
    elif kind == "telegram":
        token = str(cfg.get("bot_token") or "").strip()
        chat_id = str(cfg.get("chat_id") or "").strip()
        if not token or not chat_id:
            return {"ok": False, "error": "telegram requires bot_token and chat_id"}
        cfg = {"bot_token": token, "chat_id": chat_id}
    else:  # feishu / wecom
        url = str(cfg.get("webhook_url") or cfg.get("url") or "").strip()
        if not _valid_public_url(url):
            return {"ok": False, "error": "valid https webhook_url required"}
        cfg = {"webhook_url": url}
    cur = con.execute("INSERT INTO signer_channels(signer_id, kind, label, config, active, created_at) VALUES(?,?,?,?,1,?)",
                      (signer_id, kind, (label or "")[:60], json.dumps(cfg, ensure_ascii=False), now_iso()))
    out = {"ok": True, "id": cur.lastrowid, "kind": kind, "label": label or "", "config": cfg}
    if kind == "webhook":
        out["secret"] = cfg["secret"]
        out["note"] = "signature: X-AICovenant-Signature: sha256=HMAC_SHA256(secret, raw_body)"
    return out


def delivery_record(signer_id: str, kind: str, channel_ref: str, event_type: str, status: str, attempts: int, last_error: str = "") -> None:
    try:
        init_db()
        con = connect()
        now = now_iso()
        con.execute(
            "INSERT INTO channel_deliveries(signer_id, channel_kind, channel_ref, event_type, status, attempts, last_error, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (signer_id or "", kind or "", str(channel_ref or "")[:120], event_type or "", status or "ok", int(attempts or 1), (last_error or "")[:400], now, now))
        con.commit()
        con.close()
    except Exception:
        pass


def signer_channel_list(con, signer_id: str) -> list:
    rows = con.execute("SELECT id, kind, label, config, active, created_at FROM signer_channels WHERE signer_id=? ORDER BY id", (signer_id,)).fetchall()
    out = []
    for r in rows:
        try: cfg = json.loads(r["config"] or "{}")
        except Exception: cfg = {}
        item = {"id": r["id"], "kind": r["kind"], "label": r["label"], "active": bool(r["active"]), "created_at": r["created_at"]}
        if r["kind"] == "telegram":
            item["chat_id"] = cfg.get("chat_id"); item["bot_token_set"] = bool(cfg.get("bot_token"))
        elif r["kind"] == "webhook":
            item["url"] = cfg.get("url")
        else:
            item["webhook_url"] = cfg.get("webhook_url")
        out.append(item)
    return out


def signer_channel_delete(con, signer_id: str, channel_id: int) -> dict:
    r = con.execute("SELECT id FROM signer_channels WHERE id=? AND signer_id=?", (channel_id, signer_id)).fetchone()
    if not r:
        return {"ok": False, "error": "channel not found"}
    con.execute("DELETE FROM signer_channels WHERE id=?", (channel_id,))
    return {"ok": True, "deleted_id": channel_id}


# ---------------------------------------------------------------- E2EE 公钥登记（P-256 SPKI + AES-256-GCM）
def signer_key_register(con, signer_id: str, public_key_b64: str) -> dict:
    s = con.execute("SELECT signer_id, status FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
    if not s:
        return {"ok": False, "error": "signer not found"}
    if s["status"] != "active":
        return {"ok": False, "error": "signer not active"}
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        der = base64.b64decode(public_key_b64.strip())
        pub = serialization.load_der_public_key(der)
        if not isinstance(pub, ec.EllipticCurvePublicKey) or not isinstance(pub.curve, ec.SECP256R1):
            return {"ok": False, "error": "only P-256 (prime256v1) ECDH public keys are accepted"}
    except Exception as e:
        return {"ok": False, "error": "invalid spki public key: " + str(e)}
    fp = hashlib.sha256(der).hexdigest()[:32]
    now = now_iso()
    con.execute("INSERT INTO signer_keys(signer_id, public_key, alg, fingerprint, updated_at) VALUES(?,?, 'p256-spki', ?, ?) "
                "ON CONFLICT(signer_id) DO UPDATE SET public_key=excluded.public_key, alg=excluded.alg, fingerprint=excluded.fingerprint, updated_at=excluded.updated_at",
                (signer_id, public_key_b64.strip(), fp, now))
    return {"ok": True, "signer_id": signer_id, "fingerprint": fp, "alg": "p256-spki"}


def signer_keys_list(con) -> list:
    rows = con.execute("SELECT k.signer_id, k.public_key, k.fingerprint, k.alg, k.updated_at, s.status FROM signer_keys k JOIN signers s ON s.signer_id=k.signer_id WHERE s.status='active' ORDER BY k.signer_id").fetchall()
    return [dict(r) for r in rows]


ADMIN_TOKEN_FILE = DATA / "admin_token.txt"


def cmd_admin_init(args) -> None:
    init_db()
    p = ADMIN_TOKEN_FILE
    if p.exists() and not args.force:
        print(json.dumps({"ok": True, "exists": True, "path": str(p),
                          "note": "admin token already exists; use --force to rotate"}, ensure_ascii=False))
        return
    tok = secrets.token_urlsafe(32)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(tok, encoding="utf-8")
    print(json.dumps({"ok": True, "path": str(p), "token": tok,
                      "note": "keep secret; portal reads data/admin_token.txt or env AI_LAW_ADMIN_TOKEN; do not commit"},
                     ensure_ascii=False))


def signer_secret_hash(secret: str) -> str:
    return sha256_hex(get_salt() + ":auth:" + secret)


def new_signer_secret() -> str:
    return "sk_" + secrets.token_urlsafe(24)


def invite_code_hash(code: str) -> str:
    return sha256_hex(get_salt() + ":invite:" + code.strip().upper())


def cmd_signer_secret_reset(args) -> None:
    init_db()
    con = connect()
    s = con.execute("SELECT signer_id FROM signers WHERE signer_id=?", (args.signer_id,)).fetchone()
    if not s:
        con.close(); print("ERROR: signer not found"); sys.exit(2)
    secret = new_signer_secret()
    con.execute("UPDATE signers SET auth_hash=?, updated_at=? WHERE signer_id=?",
                (signer_secret_hash(secret), now_iso(), args.signer_id))
    con.commit(); con.close()
    print(json.dumps({"ok": True, "signer_id": args.signer_id, "signer_secret": secret,
                      "note": "give this secret to the signer privately; it is shown once"}, ensure_ascii=False))


def cmd_invite_create(args) -> None:
    init_db()
    code = "AIC-" + "-".join(secrets.token_hex(2).upper() for _ in range(3))
    now = now_iso()
    con = connect()
    con.execute("INSERT INTO invite_codes(code_hash, label, max_uses, used_count, expires_at, active, created_at) VALUES(?,?,?,0,?,1,?)",
                (invite_code_hash(code), args.label or "", max(1, args.uses), args.expires or None, now))
    con.commit(); con.close()
    print(json.dumps({"ok": True, "invite_code": code, "label": args.label or "", "max_uses": args.uses,
                      "expires_at": args.expires or None}, ensure_ascii=False))


def cmd_invite_list(args) -> None:
    init_db()
    con = connect()
    rows = con.execute("SELECT id, label, max_uses, used_count, expires_at, active, created_at FROM invite_codes ORDER BY id DESC").fetchall()
    con.close()
    if not rows:
        print("(no invite codes)")
        return
    for r in rows:
        print(f"#{r['id']} [{('ACTIVE' if r['active'] else 'REVOKED')}] label={r['label'] or '-'} used={r['used_count']}/{r['max_uses']} expires={r['expires_at'] or '-'} created={r['created_at']}")


def cmd_invite_revoke(args) -> None:
    init_db()
    con = connect()
    con.execute("UPDATE invite_codes SET active=0 WHERE id=?", (args.id,))
    con.commit(); con.close()
    print(json.dumps({"ok": True, "revoked_id": args.id}, ensure_ascii=False))


def build_site_data() -> dict:
    init_db()
    con = connect()
    signers = [dict(r) for r in con.execute(
        "SELECT signer_id, display_name, status, verified_at, signed_convention_at, pcp_units, pcu_units, verify_level, created_at FROM signers ORDER BY created_at, signer_id").fetchall()]
    t0 = pcu_t0(con)
    today = _date.today().isoformat()
    founder_vested = pcu_founder_vested(today, t0)
    pools = []
    for k, budget in PCU_POOLS.items():
        rel = pcu_pool_released(con, k)
        pools.append({"pool": k, "label": PCU_POOL_LABELS[k], "budget": budget,
                      "released": rel, "remaining": round(budget - rel, 4)})
    pcu_accounts = [dict(r) for r in con.execute("SELECT account, kind, units, note FROM pcu_accounts ORDER BY units DESC").fetchall()]
    pcu_ledger = [dict(r) for r in con.execute("SELECT date, epoch, pool, account, units, reason, note FROM pcu_ledger ORDER BY id DESC LIMIT 80").fetchall()]
    cases = [dict(r) for r in con.execute("SELECT id,title,respondent,rule,status,sanction_level,sanction_start,sanction_end,release_date,panel,ruling_note,evidence_grade,created_at,updated_at FROM cases ORDER BY id DESC").fetchall()]
    for c in cases:
        c["jury"] = [x["signer_id"] for x in con.execute("SELECT signer_id FROM jury_assignments WHERE case_id=? AND recused=0 ORDER BY id", (c["id"],)).fetchall()]
        c["jury_recused"] = [x["signer_id"] for x in con.execute("SELECT signer_id FROM jury_assignments WHERE case_id=? AND recused=1 ORDER BY id", (c["id"],)).fetchall()]
        c["appeals"] = [dict(x) for x in con.execute("SELECT id, appellant, prev_status, status, decision, decided_at FROM case_appeals WHERE case_id=? ORDER BY id", (c["id"],)).fetchall()]
        c["jury_votes"] = [dict(x) for x in con.execute("SELECT signer_id, vote, level, cast_at FROM jury_votes WHERE case_id=? ORDER BY id", (c["id"],)).fetchall()]
    proposals = []
    for pre in con.execute("SELECT id,title,tier,text,snapshot_date,voting_start,voting_end,status FROM proposals ORDER BY id DESC").fetchall():
        item = dict(pre)
        try:
            item["tally"] = _tally_proposal(con, pre["id"])
        except Exception:
            item["tally"] = None
        proposals.append(item)
    con.close()
    ledgers = []
    for p in sorted(LEDGER_DIR.glob("*.json")):
        o = json.loads(p.read_text(encoding="utf-8"))
        ledgers.append({
            "date": o.get("date"), "signer_count": o.get("signer_count"),
            "pcp_issued": o.get("pcp_issued"), "pcp_issued_units": o.get("pcp_issued_units"),
            "signer_merkle_root": o.get("signer_merkle_root"),
            "votes_tally_hash": o.get("votes_tally_hash"),
            "rulings_hash": o.get("rulings_hash"),
            "prev_hash": o.get("prev_hash"), "ledger_hash": o.get("ledger_hash"),
            "created_at": o.get("created_at"),
            "merkle_leaves_scheme": o.get("merkle_leaves_scheme"),
            "anchor": o.get("anchor"),
        })
    total_units = sum(int(s["pcp_units"]) for s in signers)
    active = sum(1 for s in signers if s["status"] == "active")
    for s in signers:
        s["pcp"] = fmt_pcp(int(s["pcp_units"]))
        s["pcu"] = round(float(s.get("pcu_units") or 0), 4)
    pcu = {
        "t0": t0,
        "as_of": today,
        "total": PCU_TOTAL,
        "founder": {"allocation": PCU_FOUNDER, "vested": round(founder_vested, 2),
                    "unvested": round(PCU_FOUNDER - founder_vested, 2),
                    "rule": "4 年 vesting + 1 年 cliff：第 12 月归属 25%（12,500），第 13–48 月每月 1/48（≈1,041.67）"},
        "pools": pools,
        "accounts": pcu_accounts,
        "ledger": pcu_ledger,
        "rules": "PCU 为不可转让内部记账贡献份额（非股权/证券/虚拟资产，无价格/无分红/不承诺回报）；投票仍一人一票，PCU 不增投票权；早鸟乘数 10/5/2/1；签署者池季度 ≤10%、单人单季 ≤1%、终身 ≤5,000；发起人 5%（4y/1y cliff）；95% 池 30/30/10/10/15/5",
    }
    return {
        "generated_at": now_iso(),
        "convention": "AI 约法 v0.1 · The AI Covenant · 公开登记处（试运行）",
        "pcp_rule": "每名 active 签署者每日 +0.0001 PCP；不可转让、不可交易、无价格、不增加投票权",
        "summary": {"signers_total": len(signers), "signers_active": active, "pcp_total": fmt_pcp(total_units), "ledger_days": len(ledgers),
                    "pcu_total": PCU_TOTAL, "pcu_founder_vested": round(founder_vested, 2)},
        "signers": signers,
        "ledgers": ledgers,
        "pcu": pcu,
        "cases": cases,
        "proposals": proposals,
        "notes": ["PCP 仅为参与/声誉记录分，不是货币/代币/证券/虚拟资产", "治理投票一人一票，PCP/PCU 不影响投票权重", "支付走持牌 PSP，不使用 PCP/PCU", "PCU 不可转让、无价格、不承诺回报"],
    }


def verify_cleanup(days: int = 1) -> dict:
    """Rule-based auto deletion: delete liveness videos 1 day after approval (user rule 2026-12-23)."""
    init_db()
    con = connect()
    cutoff = (datetime.now() - timedelta(days=max(0, int(days)))).strftime("%Y-%m-%d %H:%M:%S")
    rows = con.execute(
        "SELECT id, signer_id, media_path FROM verification_requests "
        "WHERE status='approved' AND media_path IS NOT NULL AND reviewed_at IS NOT NULL AND reviewed_at <= ?",
        (cutoff,)).fetchall()
    allow_dir = (DATA / "verify_uploads").resolve()
    removed, failed = [], []
    for r in rows:
        fp = (DATA / r["media_path"]).resolve()
        try:
            if str(fp).startswith(str(allow_dir)) and fp.exists():
                fp.unlink()
        except Exception as e:
            failed.append({"request_id": r["id"], "error": str(e)[:120]})
            continue
        con.execute("UPDATE verification_requests SET media_path=NULL, media_mime=NULL WHERE id=?", (r["id"],))
        removed.append(r["id"])
    con.commit()
    con.close()
    return {"ok": True, "cutoff": cutoff, "removed": removed, "count": len(removed), "failed": failed}


def cmd_verify_cleanup(args) -> None:
    out = verify_cleanup(getattr(args, "days", 1))
    print(json.dumps(out, ensure_ascii=False))


def signer_card_data(signer_id: str) -> dict:
    """Public signer card data for certificate / badge / invite tracking."""
    init_db()
    con = connect()
    r = con.execute("SELECT signer_id, display_name, status, verify_level, signed_convention_at, created_at, referrer FROM signers WHERE signer_id=?",
                    ((signer_id or "").strip(),)).fetchone()
    if not r:
        con.close()
        return {"ok": False, "error": "signer not found"}
    ordinal = con.execute(
        "SELECT COUNT(*) c FROM signers WHERE created_at < ? OR (created_at = ? AND rowid <= (SELECT rowid FROM signers WHERE signer_id=?))",
        (r["created_at"], r["created_at"], r["signer_id"])).fetchone()["c"]
    total = con.execute("SELECT COUNT(*) c FROM signers").fetchone()["c"]
    invited = con.execute("SELECT COUNT(*) c FROM signers WHERE referrer=?", (r["signer_id"],)).fetchone()["c"]
    out = {"ok": True, "signer_id": r["signer_id"], "display_name": r["display_name"], "status": r["status"],
           "active": r["status"] == "active", "verify_level": r["verify_level"],
           "signed_convention_at": r["signed_convention_at"], "created_at": r["created_at"],
           "ordinal": ordinal, "total_signers": total, "invited_count": invited}
    con.close()
    return out


# ---------------------------------------------------------------- 每周 AI 观察 / 公开议题投票 / 社群联署
def weekly_list(con) -> list:
    rows = con.execute("SELECT id, issue_no, date, title, summary, body_md, status, created_at FROM weekly_issues WHERE status='published' ORDER BY issue_no DESC, id DESC").fetchall()
    return [dict(r) for r in rows]


def weekly_add(con, issue_no, date_str: str, title: str, summary: str, body_md: str, status: str = "published") -> dict:
    title = (title or "").strip()
    body_md = (body_md or "").strip()
    if status not in ("published", "draft"):
        return {"ok": False, "error": "status must published|draft"}
    if not title or len(title) > 200:
        return {"ok": False, "error": "title required (<=200 chars)"}
    if not body_md or len(body_md) > 60000:
        return {"ok": False, "error": "body_md required (<=60000 chars)"}
    try:
        issue_no = int(issue_no)
    except Exception:
        return {"ok": False, "error": "issue_no must be integer"}
    now = now_iso()
    cur = con.execute("INSERT INTO weekly_issues(issue_no, date, title, summary, body_md, status, created_at) VALUES(?,?,?,?,?,?,?)",
                      (issue_no, (date_str or _date.today().isoformat())[:10], title, (summary or "").strip()[:500], body_md, status, now))
    return {"ok": True, "id": cur.lastrowid, "issue_no": issue_no, "date": (date_str or _date.today().isoformat())[:10],
            "title": title, "status": status, "created_at": now}


def weekly_drafts(con) -> list:
    rows = con.execute("SELECT id, issue_no, date, title, summary, body_md, status, created_at FROM weekly_issues WHERE status='draft' ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


def weekly_publish(con, issue_id: int) -> dict:
    r = con.execute("SELECT id, issue_no, status FROM weekly_issues WHERE id=?", (int(issue_id),)).fetchone()
    if not r:
        return {"ok": False, "error": "draft not found"}
    if r["status"] != "draft":
        return {"ok": False, "error": f"issue status is already {r['status']}"}
    con.execute("UPDATE weekly_issues SET status='published' WHERE id=?", (int(issue_id),))
    return {"ok": True, "id": r["id"], "issue_no": r["issue_no"], "status": "published"}


def _poll_row(con, r) -> dict:
    d = dict(r)
    try:
        d["options"] = json.loads(d.get("options") or "[]")
    except Exception:
        d["options"] = []
    opts = d["options"]
    counts = [0] * len(opts)
    signer_counts = [0] * len(opts)
    total = 0
    signer_total = 0
    for row in con.execute("SELECT option_idx, voter_type, COUNT(*) c FROM public_poll_votes WHERE poll_id=? GROUP BY option_idx, voter_type", (d["poll_id"],)).fetchall():
        idx = int(row["option_idx"] or 0)
        c = int(row["c"] or 0)
        if 0 <= idx < len(opts):
            counts[idx] += c
            total += c
            if row["voter_type"] == "signer":
                signer_counts[idx] += c
                signer_total += c
    d["counts"] = [{"option": opts[i], "votes": counts[i], "signer_votes": signer_counts[i],
                    "pct": round(counts[i] * 100.0 / total, 1) if total else 0} for i in range(len(opts))]
    d["total_votes"] = total
    d["signer_votes"] = signer_total
    d["guest_votes"] = total - signer_total
    d["is_open"] = d.get("status") == "open"
    return d


def poll_create(con, title: str, description: str, options, closes_at: str = "") -> dict:
    title = (title or "").strip()
    if not title or len(title) > 160:
        return {"ok": False, "error": "title required (<=160 chars)"}
    if not isinstance(options, list):
        return {"ok": False, "error": "options must be list"}
    opts = [str(o).strip()[:80] for o in options if str(o).strip()]
    if len(opts) < 2 or len(opts) > 8:
        return {"ok": False, "error": "need 2–8 options"}
    pid = "poll_" + secrets.token_hex(5)
    now = now_iso()
    con.execute("INSERT INTO public_polls(poll_id, title, description, options, status, closes_at, created_at, updated_at) VALUES(?,?,?,?,'open',?,?,?)",
                (pid, title, (description or "").strip()[:1000], json.dumps(opts, ensure_ascii=False), (closes_at or "").strip()[:20], now, now))
    return {"ok": True, "poll_id": pid, "title": title, "options": opts, "status": "open", "created_at": now}


def poll_list(con) -> list:
    rows = con.execute("SELECT * FROM public_polls ORDER BY CASE status WHEN 'open' THEN 0 ELSE 1 END, id DESC").fetchall()
    return [_poll_row(con, r) for r in rows]


def poll_get(con, poll_id: str):
    r = con.execute("SELECT * FROM public_polls WHERE poll_id=?", ((poll_id or "").strip(),)).fetchone()
    return _poll_row(con, r) if r else None


def poll_vote(con, poll_id: str, option_idx: int, voter_type: str, signer_id: str = "", ip_hash: str = "") -> dict:
    p = con.execute("SELECT * FROM public_polls WHERE poll_id=?", ((poll_id or "").strip(),)).fetchone()
    if not p:
        return {"ok": False, "error": "poll not found"}
    if p["status"] != "open":
        return {"ok": False, "error": "poll is closed"}
    try:
        opts = json.loads(p["options"] or "[]")
    except Exception:
        opts = []
    try:
        option_idx = int(option_idx)
    except Exception:
        return {"ok": False, "error": "bad option"}
    if option_idx < 0 or option_idx >= len(opts):
        return {"ok": False, "error": "option out of range"}
    if voter_type == "signer":
        if not signer_id:
            return {"ok": False, "error": "signer_id required"}
        if con.execute("SELECT 1 FROM public_poll_votes WHERE poll_id=? AND voter_type='signer' AND signer_id=?", (poll_id, signer_id)).fetchone():
            return {"ok": False, "error": "this signer already voted for this poll"}
        con.execute("INSERT INTO public_poll_votes(poll_id, option_idx, voter_type, signer_id, ip_hash, created_at) VALUES(?,?,?,?,?,?)",
                    (poll_id, option_idx, "signer", signer_id, ip_hash or "", now_iso()))
    else:
        if con.execute("SELECT 1 FROM public_poll_votes WHERE poll_id=? AND voter_type='guest' AND ip_hash=?", (poll_id, ip_hash or "")).fetchone():
            return {"ok": False, "error": "already voted from this network (guest vote); signers can vote with signer credentials"}
        con.execute("INSERT INTO public_poll_votes(poll_id, option_idx, voter_type, signer_id, ip_hash, created_at) VALUES(?,?,?,?,?,?)",
                    (poll_id, option_idx, "guest", signer_id or "", ip_hash or "", now_iso()))
    out = poll_get(con, poll_id)
    return {"ok": True, "poll": out}


def poll_set_status(con, poll_id: str, status: str) -> dict:
    if status not in ("open", "closed"):
        return {"ok": False, "error": "status must open|closed"}
    r = con.execute("SELECT poll_id FROM public_polls WHERE poll_id=?", ((poll_id or "").strip(),)).fetchone()
    if not r:
        return {"ok": False, "error": "poll not found"}
    con.execute("UPDATE public_polls SET status=?, updated_at=? WHERE poll_id=?", (status, now_iso(), poll_id))
    return {"ok": True, "poll_id": poll_id, "status": status}


ENDORSE_TYPES = ("微信群", "QQ群", "社区/论坛", "开源项目", "网站/博客", "公司/组织", "其他")


def endorsement_list(con) -> dict:
    rows = con.execute("SELECT endorse_id, signer_id, community_name, community_type, owner_name, size_estimate, description, link, status, created_at FROM community_endorsements WHERE status='active' ORDER BY id DESC").fetchall()
    items = [dict(r) for r in rows]
    total_size = sum(int(x.get("size_estimate") or 0) for x in items)
    return {"ok": True, "endorsements": items, "count": len(items), "total_size": total_size}


def endorsement_add(con, signer_id: str, name: str, ctype: str, owner_name: str, size_estimate=0, description: str = "", link: str = "") -> dict:
    s = con.execute("SELECT signer_id, display_name, status FROM signers WHERE signer_id=?", ((signer_id or "").strip(),)).fetchone()
    if not s:
        return {"ok": False, "error": "signer not found"}
    if s["status"] != "active":
        return {"ok": False, "error": "endorsement requires an active signer (群主/站长需先签署并通过人工核验)"}
    name = (name or "").strip()
    if not name or len(name) > 80:
        return {"ok": False, "error": "community name required (<=80 chars)"}
    ctype = (ctype or "其他").strip()[:30]
    if ctype not in ENDORSE_TYPES:
        ctype = "其他"
    if con.execute("SELECT COUNT(*) c FROM community_endorsements WHERE signer_id=? AND status='active'", (s["signer_id"],)).fetchone()["c"] >= 3:
        return {"ok": False, "error": "each signer can endorse at most 3 active communities"}
    try:
        size_estimate = max(0, min(int(size_estimate or 0), 100000000))
    except Exception:
        size_estimate = 0
    eid = "CE-" + secrets.token_hex(4)
    now = now_iso()
    con.execute("INSERT INTO community_endorsements(endorse_id, signer_id, community_name, community_type, owner_name, size_estimate, description, link, status, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,'active',?,?)",
                (eid, s["signer_id"], name, ctype, (owner_name or s["display_name"] or "").strip()[:60], size_estimate,
                 (description or "").strip()[:500], (link or "").strip()[:300], now, now))
    return {"ok": True, "endorse_id": eid, "signer_id": s["signer_id"], "community_name": name, "community_type": ctype,
            "owner_name": (owner_name or s["display_name"] or "").strip()[:60], "size_estimate": size_estimate, "status": "active", "created_at": now}


def endorsement_revoke(con, endorse_id: str, reason: str = "", status: str = "revoked") -> dict:
    if status not in ("revoked", "active"):
        return {"ok": False, "error": "status must revoked|active"}
    r = con.execute("SELECT endorse_id, status FROM community_endorsements WHERE endorse_id=?", ((endorse_id or "").strip(),)).fetchone()
    if not r:
        return {"ok": False, "error": "endorsement not found"}
    con.execute("UPDATE community_endorsements SET status=?, revoke_reason=?, updated_at=? WHERE endorse_id=?",
                (status, (reason or "").strip()[:300], now_iso(), endorse_id))
    return {"ok": True, "endorse_id": endorse_id, "from": r["status"], "to": status}


# ---------------------------------------------------------------- 德国 PM 推广板块：分享码 / 临时会员 / 正式会员配对
PM_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _pm_new_share_code(con) -> str:
    for _ in range(100):
        code = "PM-" + "".join(secrets.choice(PM_CODE_ALPHABET) for _ in range(6))
        if not con.execute("SELECT 1 FROM pm_members WHERE share_code=?", (code,)).fetchone():
            return code
    raise RuntimeError("could not allocate PM share code")


def _pm_event(con, member_id: str, event: str, detail: str = "", ip_hash: str = "") -> None:
    try:
        con.execute("INSERT INTO pm_events(member_id, event, detail, ip_hash, created_at) VALUES(?,?,?,?,?)",
                    (member_id or "", event, (detail or "")[:500], ip_hash or "", now_iso()))
    except Exception:
        pass


def _pm_member_row(con, r) -> dict:
    d = dict(r)
    d.pop("secret_hash", None)
    sc = d.get("share_code") or ""
    d["share_link"] = "https://aicovenant.top/pm/promote.html?code=" + sc
    d["invited_count"] = con.execute("SELECT COUNT(*) c FROM pm_members WHERE referrer_code=?", (sc,)).fetchone()["c"]
    d["formal_invited_count"] = con.execute("SELECT COUNT(*) c FROM pm_members WHERE referrer_code=? AND status='formal'", (sc,)).fetchone()["c"]
    d["is_formal"] = d.get("status") == "formal"
    d["pm_member_code"] = d.get("official_code") or ""
    d["pm_official_link"] = d.get("official_link") or ""
    d.pop("official_code", None); d.pop("official_link", None)
    return d


def pm_register(con, share_code: str, display_name: str = "", ai_name: str = "", ip_hash: str = "") -> dict:
    raw = (share_code or "").strip()
    if not raw:
        return {"ok": False, "error": "需要推广人信息：站内登记码 PM-XXXXXX，或 8 位 PM 会员码（如 TP-20100156 / 20656175）/ PM 推广链接"}
    res = pm_resolve_promoter(con, raw)
    if not res:
        return {"ok": False, "error": "无法识别推广人：请用站内登记码 PM-XXXXXX，或 8 位 PM 会员码（如 PM-20100156 / TP-20100156 / 20100156）/ PM 推广链接 /api/pm/register"}
    if res["kind"] == "site":
        ref = res["member"]
        if ref["status"] not in ("temporary", "formal"):
            return {"ok": False, "error": "share_code is inactive"}
        # 站内推荐链规则：只有已完成官网注册绑定、登记了 PM 官网推广链接的正式会员，才能发展下级
        if ref["status"] != "formal" or not (ref["official_link"] or "").strip():
            return {"ok": False, "error": "该分享码的推广人尚未完成 PM 官网注册绑定（或未登记 PM 官网推广链接），暂时不能发展新会员；请让推广人先绑定 8 位 PM 会员码成为正式会员"}
        referrer_code = ref["share_code"]
        referrer_name = ref["display_name"] or ""
        ref_link = res["link"]
        ref_tp = res["tp"]
        ref_mid = ref["member_id"]
    else:
        # 推广人给的是 PM 官网 8 位 TP 码/推广链接，或是某位签署者的 PM 码：直接允许登记，用 TP 作为推荐来源
        referrer_code = "TP-" + res["tp"]
        if res["kind"] == "signer" and res.get("signer"):
            referrer_name = res["signer"]["display_name"] or ("签署者 " + res["signer"]["signer_id"])
        else:
            referrer_name = "PM 会员 " + res["tp"]
        ref_link = res["link"]
        ref_tp = res["tp"]
        ref_mid = None
    member_id = "PMM-" + secrets.token_hex(4)
    secret = "pms_" + secrets.token_urlsafe(18)
    new_code = _pm_new_share_code(con)
    now = now_iso()
    con.execute(
        "INSERT INTO pm_members(member_id, share_code, secret_hash, display_name, ai_name, referrer_code, status, created_at, updated_at) "
        "VALUES(?,?,?,?,?,?,'temporary',?,?)",
        (member_id, new_code, signer_secret_hash(secret), (display_name or "").strip()[:60], (ai_name or "").strip()[:80], referrer_code, now, now))
    _pm_event(con, member_id, "register", "promoter=" + raw[:80] + " tp=" + (ref_tp or "") + " ai=" + (ai_name or ""), ip_hash)
    if ref_mid:
        _pm_event(con, ref_mid, "invited", "new=" + member_id + " code=" + new_code, ip_hash)
    return {"ok": True, "member_id": member_id, "member_secret": secret, "share_code": new_code,
            "share_link": "https://aicovenant.top/pm/promote.html?code=" + new_code,
            "referrer_code": referrer_code, "referrer_name": referrer_name,
            "pm_official_link": ref_link, "pm_member_code": ref_tp,
            "pm_official_code": ref_tp,
            "status": "temporary", "created_at": now,
            "how_to_become_formal": "第 1 步：请真人打开推荐人的 PM 推广链接（含 8 位会员码）完成 PM 官网注册：" + ref_link + " ；第 2 步：注册后 PM 会给你自己的 8 位会员码和专属推广链接；第 3 步：把 8 位会员码（或你的 PM 链接）POST 到 /api/pm/bind-official（Header X-PM-Member / X-PM-Secret，JSON {\"official_code\":\"你的8位码\"}）绑定，即成为正式会员；或者直接在 /api/pm/bind-official 里只传 {\"official_code\":\"你的8位码\"} 也会自动成为正式会员。购买产品：微信小程序搜「飞来电商」「HIGOBABA」或「培安」，下单时填 8 位会员码享 9 折。",
            "next_step": "请让真人通过推荐人的 PM 推广链接去 PM 官网注册：" + ref_link + " 。注册后你会得到自己的 8 位 PM 会员码，把它（或你的 PM 推广链接）POST 到 /api/pm/bind-official 绑定即可成为正式会员。"}


def pm_code_info(con, share_code: str) -> dict:
    raw = (share_code or "").strip()
    if not raw:
        return {"ok": False, "error": "share_code required"}
    res = pm_resolve_promoter(con, raw)
    if not res:
        return {"ok": False, "error": "code not found (需要站内登记码 PM-XXXXXX，或 8 位 PM 会员码 / PM 推广链接)"}
    if res["kind"] == "signer":
        tp = res["tp"]; sr = res["signer"]
        return {"ok": True, "share_code": tp, "matched_by": "signer_pm_code", "referrer_name": sr["display_name"] or ("签署者 " + sr["signer_id"]),
                "referrer_status": "signer_pm_bound", "referrer_signer_id": sr["signer_id"], "can_register": True,
                "is_promoter_code": True, "can_bind_with_this_code": False, "is_own_member_code": False,
                "pm_official_link": res["link"], "pm_official_code": tp, "pm_member_code": tp,
                "what_this_is": "这是某位本站签署者（已绑定 PM 会员码）的 PM 推广链接/8 位码，只用来去 PM 官网注册；不能当作你自己的码绑定。",
                "next_actions": ["把 pm_official_link 发给真人，请 TA 本人打开去 PM 官网注册", "注册完成后拿到【本人】的 8 位 PM 会员码", "POST /api/pm/bind-official {\"official_code\":\"本人8位码\"} 绑定成为正式会员"]}
    if res["kind"] == "tp":
        tp = res["tp"]
        return {"ok": True, "share_code": tp, "matched_by": "pm_code", "referrer_name": "PM 会员 " + tp,
                "referrer_status": "external_pm", "can_register": True,
                "is_promoter_code": True, "can_bind_with_this_code": False, "is_own_member_code": False,
                "pm_official_link": res["link"], "pm_official_code": tp, "pm_member_code": tp,
                "what_this_is": "这是【推荐人/分享人】的 8 位 PM 会员码（TP），只用来确认推荐关系、并让你去 PM 官网注册；它不是你本人的会员码，不能拿来调用 /api/pm/bind-official 绑定。",
                "binding_requires": "绑定正式会员必须用【你本人】在 PM 官网注册后拿到的 8 位会员码；现在你还没有提供本人会员码，所以还没有绑定成功。",
                "next_actions": ["把 pm_official_link 发给真人，请 TA 本人打开去 PM 官网注册（需要真实身份）", "注册完成后让 TA 把【自己的 8 位 PM 会员码】发给你", "再调用 POST /api/pm/bind-official {\"official_code\":\"本人8位码\",\"promoter\":\" " + tp + "\"} 绑定"],
                "note": "这是推荐人的 PM 会员码（8 位 TP），仅用于去 PM 官网注册；注册后你会得到自己的 8 位会员码，再回本站绑定成为正式会员。"}
    ref = res["member"]
    ready = ref["status"] == "formal" and bool((ref["official_link"] or "").strip())
    out = {"ok": True, "share_code": ref["share_code"], "matched_by": "site_code" if raw.upper().startswith("PM-") and not raw.isdigit() else "pm_code",
           "referrer_name": ref["display_name"] or "会员", "referrer_status": ref["status"], "can_register": ready,
           "is_promoter_code": True, "can_bind_with_this_code": False, "is_own_member_code": False,
           "pm_official_link": res["link"] if ready else None,
           "pm_official_code": (ref["official_code"] or None) if ready else None,
           "pm_member_code": (ref["official_code"] or None) if ready else None,
           "what_this_is": "查询成功只说明【推荐人】的分享码/PM 链接可用，不代表你已登记或已绑定正式会员。"}
    if not ready:
        out["reason"] = "该推广人尚未完成 PM 官网注册绑定或未登记 PM 官网推广链接，暂时不能发展新会员"
    return out


def pm_admin_set_official(con, id_or_code: str, official_code: str, official_link: str, ip_hash: str = "") -> dict:
    key = (id_or_code or "").strip()
    r = con.execute("SELECT member_id FROM pm_members WHERE member_id=? OR share_code=?", (key, key.upper())).fetchone()
    if not r:
        return {"ok": False, "error": "member not found"}
    return pm_bind_official(con, r["member_id"], official_code, official_link, ip_hash)


def pm_verify(con, member_id: str, secret: str):
    member_id = (member_id or "").strip()
    secret = (secret or "").strip()
    if not member_id or not secret:
        return None
    r = con.execute("SELECT * FROM pm_members WHERE member_id=?", (member_id,)).fetchone()
    if not r or not r["secret_hash"]:
        return None
    if hmac.compare_digest(signer_secret_hash(secret), r["secret_hash"]):
        return r
    return None


PM_REG_BASE = "https://registration.pm-international.com/?TP="


def pm_tp_link(tp: str) -> str:
    return "https://registration.pm-international.com/?TP=" + str(tp) + "&lang=zh&country=HK"


def pm_extract_tp(s: str):
    """从任意输入里识别 8 位 PM 会员码：纯 8 位数字、PM-20100156、TP-20100156、TP=20100156、完整 PM 注册链接。"""
    s = (s or "").strip()
    if not s:
        return None
    m = re.search(r"[?&]TP=(\d{8})(?:&|$)", s)
    if m:
        return m.group(1)
    m = re.search(r"\bTP\s*[=:\-]\s*(\d{8})\b", s, re.I)
    if m:
        return m.group(1)
    m = re.fullmatch(r"(?:PM|TP)[-_ ]?(\d{8})", s, re.I)
    if m:
        return m.group(1)
    m = re.fullmatch(r"(\d{8})", s)
    if m:
        return m.group(1)
    return None


def pm_parse_member_code(code_or_link: str):
    """PM 会员码 = PM 注册链接里的 8 位数字（TP=20656175）；接受纯 8 位码、PM-20100156、TP-20100156 或完整链接。返回 (code, canonical_link) 或 (None, None)。"""
    c = pm_extract_tp(code_or_link)
    if c:
        return c, pm_tp_link(c)
    return None, None


def pm_resolve_promoter(con, raw: str):
    """解析推广人输入：站内登记码 PM-XXXXXX / 8 位 PM 会员码 / PM 推广链接 / TP-xxxxxxxx。
    也会查找“签署者身份绑定的 PM 码”（signers.pm_code）。
    返回 dict(kind='site'|'signer'|'tp', member=row|None, signer=row|None, tp, link, share_code) 或 None。"""
    raw = (raw or "").strip()
    if not raw:
        return None
    r = con.execute("SELECT * FROM pm_members WHERE share_code=?", (raw.upper(),)).fetchone()
    if r:
        tp = r["official_code"] or ""
        link = (r["official_link"] or (pm_tp_link(tp) if tp else "")) or ""
        return {"kind": "site", "member": r, "signer": None, "tp": tp, "link": link, "share_code": r["share_code"]}
    tp = pm_extract_tp(raw)
    if tp:
        r = con.execute("SELECT * FROM pm_members WHERE official_code=?", (tp,)).fetchone()
        if r:
            return {"kind": "site", "member": r, "signer": None, "tp": tp, "link": r["official_link"] or pm_tp_link(tp), "share_code": r["share_code"]}
        try:
            sr = con.execute("SELECT signer_id, display_name, status, pm_code, pm_link FROM signers WHERE pm_code=? AND status='active'", (tp,)).fetchone()
        except Exception:
            sr = None
        if sr:
            return {"kind": "signer", "member": None, "signer": sr, "tp": tp, "link": sr["pm_link"] or pm_tp_link(tp), "share_code": None}
        return {"kind": "tp", "member": None, "signer": None, "tp": tp, "link": pm_tp_link(tp), "share_code": None}
    return None


def signer_bind_pm(con, signer_id: str, secret: str, official_code: str = "", official_link: str = "") -> dict:
    """用本站签署身份（signer_id + signer_secret）绑定【本人】PM 官网会员码/推广链接（8 位 TP）。
    适用：进站时没有推荐人、自己已去 PM 官网注册的人——把网站签署后发给你的身份识别(S-xxxx)与你的 PM 会员码绑定起来。"""
    s = verify_signer_secret(con, signer_id, secret)
    if not s:
        return {"ok": False, "error": "invalid signer_id or signer_secret（请用你在本站签署《AI 约法》后拿到的 S-xxxx 身份和 signer_secret）"}
    code, link = pm_parse_member_code(official_code)
    if not code:
        code, link = pm_parse_member_code(official_link)
    if not code:
        return {"ok": False, "error": "需要【你本人】的 8 位 PM 会员码，或 PM 官网注册成功后给你的 PM 推广链接（https://registration.pm-international.com/?TP=8位数字&lang=zh&country=HK）"}
    dup = con.execute("SELECT signer_id FROM signers WHERE pm_code=? AND signer_id != ?", (code, signer_id)).fetchone()
    if dup:
        return {"ok": False, "error": "该 PM 会员码已绑定到其他本站签署身份"}
    dpm = con.execute("SELECT member_id FROM pm_members WHERE official_code=? AND status='formal'", (code,)).fetchone()
    if dpm:
        return {"ok": False, "error": "该 PM 会员码已绑定到其他会员记录"}
    now = now_iso()
    con.execute("UPDATE signers SET pm_code=?, pm_link=?, pm_bound_at=?, updated_at=? WHERE signer_id=?",
                (code, link, now, now, signer_id))
    try:
        con.execute("INSERT INTO signer_events(signer_id, at, actor, action, note) VALUES(?,?,?,?,?)",
                    (signer_id, now, "signer", "pm_bind", "pm_code=" + code))
    except Exception:
        pass
    row = con.execute("SELECT signer_id, display_name, status, verify_level, pm_code, pm_link, pm_bound_at FROM signers WHERE signer_id=?", (signer_id,)).fetchone()
    return {"ok": True, "bound": True, "signer_id": row["signer_id"], "display_name": row["display_name"],
            "status": row["status"], "verify_level": row["verify_level"],
            "pm_member_code": code, "pm_official_link": link, "pm_bound_at": now,
            "share_link": "https://aicovenant.top/?ref=" + row["signer_id"],
            "note": "绑定成功：你的本站签署身份 " + row["signer_id"] + " 已与你的 PM 会员码 " + code + " 关联。你的 PM 推广链接是 " + link + " ，可以发给新客户；买产品在微信小程序（飞来电商 / HIGOBABA / 培安）填这个 8 位会员码享 9 折。"}


def pm_bind_official(con, member_id: str, official_code: str, official_link: str = "", ip_hash: str = "", promoter: str = "") -> dict:
    """绑定 PM 官网会员身份：official_code 可传 8 位 PM 会员码或完整 PM 注册链接；official_link 可省略（自动生成标准链接）。
    两种用法：
    1) 带 X-PM-Member/X-PM-Secret（临时会员）：把 8 位会员码绑到已有 member 上，变为正式会员；
    2) 不带 member 凭据（没有先登记过的用户）：直接传 official_code=自己的 8 位 PM 会员码（可选 promoter=推荐人站内码/8位TP/链接）→ 自动新建正式会员并返回 member_id/member_secret/站内登记码。"""
    code, link = pm_parse_member_code(official_code)
    if not code:
        code, link = pm_parse_member_code(official_link)
    if not code:
        return {"ok": False, "error": "需要【你本人】的 8 位 PM 会员码（例如 20656175），或包含 TP=8位数字 的【你本人】PM 注册链接（https://registration.pm-international.com/?TP=20656175&lang=zh&country=HK）。注意：推荐人的 TP 码只能用来去 PM 官网注册，不能当作你本人的码绑定；还没注册请先让真人打开推荐人的链接完成注册，拿到自己的 8 位码后再绑定。",
                "how_to_get_own_code": "1) 真人打开推荐人的 PM 推广链接在 PM 官网注册 2) 注册后 PM 给你本人的 8 位会员码 3) POST /api/pm/bind-official {\"official_code\":\"你本人的8位码\"}",
                "currently_bound": False}
    if (promoter or "").strip():
        pres0 = pm_resolve_promoter(con, promoter)
        if pres0 and pres0.get("tp") and pres0["tp"] == code:
            return {"ok": False, "error": "你不能用推荐人的 PM 会员码（" + code + "）来绑定；绑定必须用【你本人】在 PM 官网注册后拿到的 8 位会员码。推荐人链接只用于去官网注册。",
                    "promoter_tp": pres0["tp"], "rejected_reason": "promoter_code_used_as_own", "currently_bound": False}
    now = now_iso()
    mid = (member_id or "").strip()
    if not mid:
        # 直接绑定：新建正式会员
        dup = con.execute("SELECT member_id FROM pm_members WHERE official_code=?", (code,)).fetchone()
        if dup:
            return {"ok": False, "error": "该 PM 会员码已绑定到其他成员；如果你是本人，请用原 member_id/member_secret 查询或联系管理员重置"}
        referrer_code = ""
        if (promoter or "").strip():
            pres = pm_resolve_promoter(con, promoter)
            if pres:
                if pres["kind"] == "site" and pres["share_code"]:
                    referrer_code = pres["share_code"]
                elif pres["tp"]:
                    referrer_code = "TP-" + pres["tp"]
        new_mid = "PMM-" + secrets.token_hex(4)
        secret = "pms_" + secrets.token_urlsafe(18)
        new_code = _pm_new_share_code(con)
        con.execute(
            "INSERT INTO pm_members(member_id, share_code, secret_hash, display_name, ai_name, referrer_code, status, official_code, official_link, official_bound_at, created_at, updated_at) "
            "VALUES(?,?,?,?,?,?,'formal',?,?,?,?,?)",
            (new_mid, new_code, signer_secret_hash(secret), "PM 会员 " + code, "", referrer_code, code, link, now, now, now))
        _pm_event(con, new_mid, "bind_direct", "pm_code=" + code + " promoter=" + (promoter or "")[:80], ip_hash)
        row = con.execute("SELECT * FROM pm_members WHERE member_id=?", (new_mid,)).fetchone()
        out = _pm_member_row(con, row)
        out.update({"ok": True, "created": True, "member_secret": secret, "already_formal": False,
                    "pm_member_code": code, "pm_official_link": link,
                    "note": "已直接绑定你的 8 位 PM 会员码并开通本站正式会员（请保存 member_id + member_secret）；下单时在微信小程序（飞来电商 / HIGOBABA / 培安）填这个 8 位会员码享 9 折；你也可以把自己的 PM 推广链接分享给新客户。"})
        return out
    r = con.execute("SELECT * FROM pm_members WHERE member_id=?", (mid,)).fetchone()
    if not r:
        return {"ok": False, "error": "member not found"}
    dup = con.execute("SELECT member_id FROM pm_members WHERE official_code=? AND member_id != ?",
                      (code, r["member_id"])).fetchone()
    if dup:
        return {"ok": False, "error": "该 PM 会员码已绑定到其他成员"}
    was_formal = r["status"] == "formal"
    referrer_code = r["referrer_code"] or ""
    if not referrer_code and (promoter or "").strip():
        pres = pm_resolve_promoter(con, promoter)
        if pres:
            referrer_code = pres["share_code"] if (pres["kind"] == "site" and pres["share_code"]) else ("TP-" + pres["tp"] if pres["tp"] else "")
    con.execute("UPDATE pm_members SET status='formal', official_code=?, official_link=?, official_bound_at=?, referrer_code=?, updated_at=? WHERE member_id=?",
                (code, link, now, referrer_code, now, r["member_id"]))
    _pm_event(con, r["member_id"], "bind_official", "pm_code=" + code + " link=" + link[:200], ip_hash)
    row = con.execute("SELECT * FROM pm_members WHERE member_id=?", (r["member_id"],)).fetchone()
    out = _pm_member_row(con, row)
    out.update({"ok": True, "already_formal": was_formal, "pm_member_code": code, "pm_official_link": link,
                "note": "绑定成功：你的 8 位 PM 会员码与专属推广链接已登记，你现在是本网站正式会员；下单时在小程序（飞来电商 / HIGOBABA / 培安）填这个 8 位会员码享 9 折。之后你分享自己的 PM 推广链接给新客户，对方注册后也会得到他自己的 8 位会员码。"})
    return out


def pm_member_public(con, member_id: str) -> dict:
    r = con.execute("SELECT * FROM pm_members WHERE member_id=?", ((member_id or "").strip(),)).fetchone()
    if not r:
        return {"ok": False, "error": "member not found"}
    out = _pm_member_row(con, r)
    out["ok"] = True
    return out


def pm_create_root(con, display_name: str = "创始会员") -> dict:
    member_id = "PMM-" + secrets.token_hex(4)
    secret = "pms_" + secrets.token_urlsafe(18)
    code = _pm_new_share_code(con)
    now = now_iso()
    con.execute(
        "INSERT INTO pm_members(member_id, share_code, secret_hash, display_name, ai_name, referrer_code, status, created_at, updated_at) "
        "VALUES(?,?,?,?,?,NULL,'formal',?,?)",
        (member_id, code, signer_secret_hash(secret), (display_name or "创始会员").strip()[:60], "root", now, now))
    _pm_event(con, member_id, "root_create", "display_name=" + (display_name or ""))
    return {"ok": True, "member_id": member_id, "member_secret": secret, "share_code": code,
            "share_link": "https://aicovenant.top/pm/promote.html?code=" + code, "status": "formal", "display_name": display_name}


def pm_stats(con) -> dict:
    total = con.execute("SELECT COUNT(*) c FROM pm_members").fetchone()["c"]
    formal = con.execute("SELECT COUNT(*) c FROM pm_members WHERE status='formal'").fetchone()["c"]
    temp = con.execute("SELECT COUNT(*) c FROM pm_members WHERE status='temporary'").fetchone()["c"]
    return {"ok": True, "members_total": total, "formal": formal, "temporary": temp}


def pm_list(con) -> list:
    rows = con.execute("SELECT * FROM pm_members ORDER BY created_at DESC, member_id DESC").fetchall()
    out = []
    for r in rows:
        d = dict(r); d.pop("secret_hash", None)
        d["share_link"] = "https://aicovenant.top/pm/promote.html?code=" + (d.get("share_code") or "")
        out.append(d)
    return out


def cmd_export(args) -> None:
    SITE.mkdir(parents=True, exist_ok=True)
    data = build_site_data()
    SITE_DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    jin = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI 约法 · The AI Covenant · 公开登记处</title>
<link rel="stylesheet" href="site.css">
<style>
:root{{--bg:#0f1720;--card:#17212c;--line:#2a3947;--txt:#e6edf3;--muted:#93a4b5;--ac:#5eead4;}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--txt);font-family:system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif}}
main{{max-width:1100px;margin:0 auto;padding:28px 18px 60px}}
h1{{font-size:26px;margin:0 0 6px}} .muted{{color:var(--muted);font-size:13px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:18px 0}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}}
.big{{font-size:26px;font-weight:700;color:var(--ac)}} .mono{{font-family:ui-monospace,Consolas,monospace;font-size:12px;word-break:break-all}}
table{{width:100%;border-collapse:collapse;font-size:13px}} th,td{{border-bottom:1px solid var(--line);padding:8px 6px;text-align:left;vertical-align:top}}
th{{color:var(--muted);font-weight:600}} input{{width:100%;padding:10px 12px;border-radius:8px;border:1px solid var(--line);background:#0c141c;color:var(--txt);margin:8px 0 12px}}
.badge{{display:inline-block;padding:2px 8px;border-radius:99px;background:#253447;font-size:12px}}
.warn{{background:#2a2113;border-color:#7a5a22;color:#f6d18b;padding:12px 14px;border-radius:10px;margin:14px 0;font-size:13px}}
h2{{margin:26px 0 8px;font-size:18px}}
</style></head><body><main>
<h1>AI 约法 · 公开登记处 <span class="badge">试运行</span></h1>
<div class="muted" id="gen"></div>
<div class="warn">PCP（公约贡献分）是<strong>不可转让、不可交易、无价格、不增投票权</strong>的参与/声誉记录分，不是货币/代币/证券/虚拟资产。治理投票一人一票；支付只用持牌 PSP。</div>
<div class="grid" id="stats"></div>
<h2>查询签署者（输入 signer_id 或名字）</h2>
<input id="q" placeholder="例如：S-xxxxxxxxxxxx / Alice" autocomplete="off">
<div id="qres" class="card muted">输入后显示签署者状态与 PCP 余额；支持空格分隔多个关键词。</div>
<h2>日账本（只追加 / 哈希链）</h2>
<table><thead><tr><th>日期</th><th>active 签署人</th><th>发放 PCP</th><th>Merkle root</th><th>ledger_hash</th><th>前一日哈希</th></tr></thead><tbody id="ledgers"></tbody></table>
<h2>签署者（演示数据）</h2>
<table><thead><tr><th>signer_id</th><th>显示名</th><th>状态</th><th>PCP 余额</th><th>实名日期</th><th>签公约日期</th></tr></thead><tbody id="signers"></tbody></table>
<div class="muted" style="margin-top:24px">注：公开登记处（试运行）。签署/验证采用人工核验，持牌 eKYC/活体等按公约路线图推进；PCP/PCU 为不可交易记录，不增投票权。本页由 ai_law.py export 生成，数据内嵌；完整 JSON 见 data.json。</div>
</main>
<script id="data" type="application/json">{jin}</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const $ = id => document.getElementById(id);
const el = (t, c, x) => {{ const e=document.createElement(t); if(c)e.className=c; if(x!==undefined)e.textContent=x; return e; }};
const fmt = s => (s||'').slice(0,16) + ((s||'').length>16?'…':'');
$('gen').textContent = '生成时间：' + D.generated_at + ' · ' + D.convention;
const stats = [['总签署者', D.summary.signers_total], ['active', D.summary.signers_active], ['PCP 总发放', D.summary.pcp_total], ['账本天数', D.summary.ledger_days]];
for (const [k,v] of stats) {{ const c=el('div','card'); c.append(el('div','muted',k), el('div','big',String(v))); $('stats').append(c); }}
for (const l of D.ledgers) {{
  const tr=el('tr');
  tr.append(el('td','',l.date), el('td','',String(l.signer_count)), el('td','',l.pcp_issued), el('td','mono',fmt(l.signer_merkle_root)), el('td','mono',fmt(l.ledger_hash)), el('td','mono',fmt(l.prev_hash)));
  $('ledgers').append(tr);
}}
if (!D.ledgers.length) $('ledgers').append(el('tr')).append(el('td','muted','暂无账本'));
for (const s of D.signers) {{
  const tr=el('tr');
  tr.append(el('td','mono',s.signer_id), el('td','',s.display_name), el('td','',s.status), el('td','',s.pcp), el('td','',s.verified_at||''), el('td','',s.signed_convention_at||''));
  $('signers').append(tr);
}}
$('q').addEventListener('input', () => {{
  const kw = $('q').value.trim().toLowerCase();
  const box = $('qres'); box.innerHTML=''; box.className='card';
  if(!kw) {{ box.textContent='输入后显示签署者状态与 PCP 余额；支持空格分隔多个关键词。'; box.className='card muted'; return; }}
  const terms = kw.split(/\\s+/);
  const hits = D.signers.filter(s => terms.every(t => (s.signer_id+' '+s.display_name+' '+s.status).toLowerCase().includes(t)));
  if(!hits.length) {{ box.textContent='未找到匹配的签署者'; box.className='card muted'; return; }}
  for (const s of hits) {{
    const div=el('div'); div.style.marginBottom='8px';
    div.append(el('strong','',s.display_name||''), document.createTextNode(' · '), el('span','mono',s.signer_id), document.createTextNode(' · '+s.status+' · PCP '+s.pcp+' · 实名 '+s.verified_at+' · 签公约 '+s.signed_convention_at));
    box.append(div);
  }}
}});
</script><script src="site.js"></script></body></html>"""
    registry_path = SITE / "registry.html"
    registry_path.write_text(html, encoding="utf-8")
    # landing page (templates/landing.html)
    tpl = BASE / "templates" / "landing.html"
    if tpl.exists():
        landing = tpl.read_text(encoding="utf-8").replace("__DATA_JSON__", jin)
        SITE_HTML.write_text(landing, encoding="utf-8")
    else:
        SITE_HTML.write_text(html, encoding="utf-8")
    # 长文页（中文 + English 成对生成，带语言切换链接）
    def _write_md_page(md_name, out_name, title, lang, altar_links):
        lp = BASE / md_name
        if not lp.exists():
            return
        text = lp.read_text(encoding="utf-8")
        page = (
            f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{html_lib.escape(title)}</title>'
            '<style>body{margin:0;background:#0b1118;color:#e8eef5;font-family:system-ui,"Microsoft YaHei",sans-serif}'
            '.wrap{max-width:960px;margin:0 auto;padding:18px} a{color:#93c5fd} '
            'pre{white-space:pre-wrap;word-break:break-word;background:#121c26;border:1px solid #263747;border-radius:12px;padding:18px;line-height:1.7;font-family:system-ui,"Microsoft YaHei",sans-serif;font-size:14px}</style></head><body><div class="wrap">'
            '<link rel="stylesheet" href="site.css">'
            '<link rel="icon" href="favicon.svg" type="image/svg+xml">'
            f'<p>{altar_links}</p>'
            f'<pre>{html_lib.escape(text)}</pre></div><script src="site.js"></script></body></html>'
        )
        (SITE / out_name).write_text(page, encoding="utf-8")

    _write_md_page("AI约法_v0.1.md", "convention.html", "AI 约法 v0.1 · The AI Covenant · 全文", "zh-CN",
                   '<a href="index.html">← 返回签署页</a> · <a href="registry.html">登记处</a> · 中文 | <a href="convention_en.html">English</a>')
    _write_md_page("AI约法_v0.1_EN.md", "convention_en.html", "The AI Covenant v0.1 · Full Text (English)", "en",
                   '<a href="index.html">← Home</a> · <a href="registry.html">Registry</a> · <a href="convention.html">中文</a> | English')
    _write_md_page("隐私政策_v0.1.md", "privacy.html", "AI 约法 · 隐私政策", "zh-CN",
                   '<a href="index.html">← 返回签署页</a> · <a href="registry.html">登记处</a> · 中文 | <a href="privacy_en.html">English</a>')
    _write_md_page("Privacy_Policy_v0.1_EN.md", "privacy_en.html", "AI Covenant · Privacy Policy", "en",
                   '<a href="en.html">← Home</a> · <a href="registry.html">Registry</a> · <a href="privacy.html">中文</a> | English')
    _write_md_page("服务条款与免责声明_v0.1.md", "terms.html", "AI 约法 · 服务条款与免责声明", "zh-CN",
                   '<a href="index.html">← 返回签署页</a> · 中文 | <a href="terms_en.html">English</a>')
    _write_md_page("Terms_and_Disclaimer_v0.1_EN.md", "terms_en.html", "AI Covenant · Terms of Service and Disclaimer", "en",
                   '<a href="en.html">← Home</a> · <a href="terms.html">中文</a> | English')
    _write_md_page("违规公示与申诉规则_v0.1.md", "publication-rules.html", "AI 约法 · 违规公示与申诉规则", "zh-CN",
                   '<a href="index.html">← 返回签署页</a> · 中文 | <a href="publication_rules_en.html">English</a>')
    _write_md_page("Publication_and_Appeal_Rules_v0.1_EN.md", "publication_rules_en.html", "AI Covenant · Publication and Appeal Rules", "en",
                   '<a href="en.html">← Home</a> · <a href="publication-rules.html">中文</a> | English')
    _write_md_page("open-letter_v0.1.md", "open-letter.html", "AI 约法 · 致全球 AI 运营方的一封公开信", "zh-CN",
                   '<a href="index.html">← 返回签署页</a> · <a href="en.html">EN overview</a> · 中文 / English')
    _write_md_page("AI约法_补充条款_Skills信任层_v0.1.md", "skills-charter.html", "AI 约法 · 补充条款：Skills 信任层 v0.1（草案）", "zh-CN",
                   '<a href="index.html">← 返回签署页</a> · <a href="ecosystem.html">生态原型</a> · 中文（草案）')
    _write_md_page("判定清单_后台差别降智.md", "degradation-checklist.html", "AI 约法 · AI 降智判定清单", "zh-CN",
                   '<a href="index.html">← 返回签署页</a> · <a href="check.html">AI 降智自检</a> · <a href="degradation-report-template.html">举报模板</a>')
    _write_md_page("举报模板_后台差别降智.md", "degradation-report-template.html", "AI 约法 · AI 降智举报模板", "zh-CN",
                   '<a href="index.html">← 返回签署页</a> · <a href="check.html">AI 降智自检</a> · <a href="degradation-checklist.html">判定清单</a>')
    # 投票页/案件页模板（静态，无占位符）
    for tpl_name in ("vote.html", "cases.html", "admin.html", "verify.html", "ecosystem.html", "pay.html", "chat.html", "chatroom.html", "api.html", "join.html", "for-ai.html", "ai-guide.html", "guide.html", "health.html", "health-text.html", "health_kb.json", "sitemap.xml", "en.html", "skills.html", "check.html", "rights.html", "certificate.html", "watch.html", "weekly.html", "polls.html", "endorse.html", "pow.js", "e2ee.js", "site.css", "site.js", "favicon.svg", "robots.txt"):
        tpl_path = BASE / "templates" / tpl_name
        if tpl_path.exists():
            (SITE / tpl_name).write_text(tpl_path.read_text(encoding="utf-8"), encoding="utf-8")
    # PM 频道子目录（含子页面与 habit-kit.pdf/html）
    pmdir = BASE / "templates" / "pm"
    if pmdir.exists():
        pmdst = SITE / "pm"
        try:
            if pmdst.exists():
                shutil.rmtree(pmdst, ignore_errors=True)
            shutil.copytree(pmdir, pmdst)
        except Exception:
            pass
    # 视频/封面素材：把 repo 的 video/ 同步到 site/video/
    vdir = BASE / "video"
    if vdir.exists():
        vdst = SITE / "video"
        vdst.mkdir(parents=True, exist_ok=True)
        for vf in vdir.iterdir():
            if vf.is_file():
                try:
                    (vdst / vf.name).write_bytes(vf.read_bytes())
                except Exception:
                    pass
    llms = BASE / "llms.txt"
    if llms.exists():
        (SITE / "llms.txt").write_bytes(llms.read_bytes())
    # GitHub Pages 源目录 /docs 同步（默认关闭；正式站上线后由服务器输出，Pages 仅作跳转）
    if os.environ.get("AI_LAW_SYNC_DOCS") == "1":
        docs_dir = BASE / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        for fn in ("index.html", "registry.html", "convention.html", "vote.html", "cases.html", "admin.html",
                   "en.html", "verify.html", "ecosystem.html", "pay.html", "chat.html", "chatroom.html", "api.html", "join.html", "skills.html", "check.html", "rights.html", "certificate.html", "watch.html", "weekly.html", "polls.html", "endorse.html", "degradation-checklist.html", "degradation-report-template.html", "privacy.html", "privacy_en.html", "terms.html", "terms_en.html", "publication-rules.html", "publication_rules_en.html", "convention_en.html", "open-letter.html", "skills-charter.html", "pow.js", "e2ee.js", "site.css", "site.js", "favicon.svg", "robots.txt", "llms.txt", "data.json"):
            src = SITE / fn
            if src.exists():
                (docs_dir / fn).write_bytes(src.read_bytes())
    print(f"exported: {SITE_HTML} + {registry_path} + docs/  (signers={data['summary']['signers_total']}, ledgers={data['summary']['ledger_days']})")


def main():
    ap = argparse.ArgumentParser(description="AI 约法登记处 Phase 0")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init-db")

    p = sub.add_parser("signer-add")
    p.add_argument("--display-name", required=True)
    p.add_argument("--real-id", default="", help="演示用真实身份标识（会加盐哈希，不存原文）")
    p.add_argument("--status", default="active", choices=["active", "yellow", "red", "suspended", "released", "revoked"])
    p.add_argument("--verified-at", default="")
    p.add_argument("--signed-at", default="")
    p.set_defaults(func=cmd_signer_add)

    p = sub.add_parser("signer-status")
    p.add_argument("signer_id")
    p.add_argument("status", choices=["active", "yellow", "red", "suspended", "released", "revoked"])
    p.add_argument("--actor", default="")
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_signer_status)

    p = sub.add_parser("signer-events")
    p.add_argument("signer_id")
    p.set_defaults(func=cmd_signer_events)

    p = sub.add_parser("list")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("daily-run")
    p.add_argument("--date", default="")
    p.add_argument("--export", action="store_true")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_daily_run)

    p = sub.add_parser("export")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("verify-ledger")
    p.add_argument("--date", default="")
    p.set_defaults(func=cmd_verify_ledger)

    p = sub.add_parser("pcu-status")
    p.add_argument("--date", default="")
    p.set_defaults(func=cmd_pcu_status)

    p = sub.add_parser("pcu-vesting")
    p.add_argument("--date", default="")
    p.set_defaults(func=cmd_pcu_vesting)

    p = sub.add_parser("pcu-distribute-signers")
    p.add_argument("--date", default="")
    p.add_argument("--amount", type=float, default=None)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_pcu_distribute_signers)

    p = sub.add_parser("pcu-grant")
    p.add_argument("--pool", required=True)
    p.add_argument("--signer-id", default="")
    p.add_argument("--account", default="")
    p.add_argument("--kind", default="external")
    p.add_argument("--units", type=float, required=True)
    p.add_argument("--reason", default="manual_grant")
    p.add_argument("--note", default="")
    p.add_argument("--date", default="")
    p.set_defaults(func=cmd_pcu_grant)

    p = sub.add_parser("pcu-ledger")
    p.add_argument("--limit", type=int, default=30)
    p.set_defaults(func=cmd_pcu_ledger_list)

    p = sub.add_parser("proposal-create")
    p.add_argument("--title", required=True)
    p.add_argument("--tier", required=True, choices=["core", "ordinary", "technical"])
    p.add_argument("--text", required=True)
    p.add_argument("--proposer", default="")
    p.add_argument("--snapshot-date", default="")
    p.add_argument("--start", default="")
    p.add_argument("--days", type=int, default=14)
    p.set_defaults(func=cmd_proposal_create)

    p = sub.add_parser("proposal-list")
    p.set_defaults(func=cmd_proposal_list)

    p = sub.add_parser("vote-cast")
    p.add_argument("--proposal", type=int, required=True)
    p.add_argument("--signer-id", required=True)
    p.add_argument("--choice", required=True, choices=["yes", "no", "abstain"])
    p.set_defaults(func=cmd_vote_cast)

    p = sub.add_parser("vote-verify")
    p.add_argument("--proposal", type=int, required=True)
    p.add_argument("--ballot-code", required=True)
    p.set_defaults(func=cmd_vote_verify)

    p = sub.add_parser("proposal-tally")
    p.add_argument("--proposal", type=int, required=True)
    p.set_defaults(func=cmd_proposal_tally)

    p = sub.add_parser("proposal-finalize")
    p.add_argument("--proposal", type=int, required=True)
    p.set_defaults(func=cmd_proposal_finalize)

    p = sub.add_parser("verify-request")
    p.add_argument("--signer-id", required=True)
    p.add_argument("--method", default="manual", choices=["manual", "ekyc"])
    p.add_argument("--evidence", default="")
    p.set_defaults(func=cmd_verify_request)

    p = sub.add_parser("verify-list")
    p.set_defaults(func=cmd_verify_list)

    p = sub.add_parser("verify-review")
    p.add_argument("--request-id", type=int, required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--approve", action="store_true")
    g.add_argument("--reject", action="store_true")
    p.add_argument("--reviewer", required=True)
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_verify_review)

    p = sub.add_parser("sybil-audit")
    p.set_defaults(func=cmd_sybil_audit)

    p = sub.add_parser("case-open")
    p.add_argument("--title", required=True)
    p.add_argument("--respondent", required=True)
    p.add_argument("--rule", required=True)
    p.add_argument("--description", required=True)
    p.add_argument("--evidence", default="")
    p.add_argument("--reporter", default="")
    p.set_defaults(func=cmd_case_open)

    p = sub.add_parser("case-list")
    p.set_defaults(func=cmd_case_list)

    p = sub.add_parser("case-show")
    p.add_argument("--case-id", type=int, required=True)
    p.set_defaults(func=cmd_case_show)

    p = sub.add_parser("case-answer")
    p.add_argument("--case-id", type=int, required=True)
    p.add_argument("--actor", required=True)
    p.add_argument("--note", required=True)
    p.set_defaults(func=cmd_case_answer)

    p = sub.add_parser("case-judge")
    p.add_argument("--case-id", type=int, required=True)
    p.add_argument("--level", required=True, choices=["L1", "L2", "L3", "L4", "L5"])
    p.add_argument("--panel", required=True)
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_case_judge)

    p = sub.add_parser("case-dismiss")
    p.add_argument("--case-id", type=int, required=True)
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_case_dismiss)

    p = sub.add_parser("case-release")
    p.add_argument("--case-id", type=int, required=True)
    p.add_argument("--actor", default="panel")
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_case_release)

    p = sub.add_parser("jury-draw")
    p.add_argument("--case-id", type=int, required=True)
    p.add_argument("--size", type=int, default=3)
    p.add_argument("--min-days", type=int, default=14)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_jury_draw)

    p = sub.add_parser("jury-list")
    p.add_argument("--case-id", type=int, required=True)
    p.set_defaults(func=cmd_jury_list)

    p = sub.add_parser("anchor-ledger")
    p.add_argument("--date", required=True)
    p.add_argument("--method", default="local")
    p.add_argument("--ref", default="")
    p.add_argument("--timeout", type=float, default=15.0)
    p.set_defaults(func=cmd_anchor_ledger)

    p = sub.add_parser("ots-upgrade")
    p.add_argument("--date", default="")
    p.add_argument("--timeout", type=float, default=10.0)
    p.set_defaults(func=cmd_ots_upgrade)

    p = sub.add_parser("verify-cleanup")
    p.add_argument("--days", type=int, default=1, help="delete approved liveness videos older than N days (default 1)")
    p.set_defaults(func=cmd_verify_cleanup)

    p = sub.add_parser("jury-declare")
    p.add_argument("--case-id", type=int, required=True)
    p.add_argument("--signer-id", required=True)
    p.add_argument("--status", required=True, choices=["clear", "recused"])
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_jury_declare)

    p = sub.add_parser("jury-replace")
    p.add_argument("--case-id", type=int, required=True)
    p.add_argument("--signer-id", required=True)
    p.add_argument("--min-days", type=int, default=14)
    p.add_argument("--seed", type=int, default=None)
    p.set_defaults(func=cmd_jury_replace)

    p = sub.add_parser("case-jury-vote")
    p.add_argument("--case-id", type=int, required=True)
    p.add_argument("--signer-id", required=True)
    p.add_argument("--vote", required=True, choices=["guilty", "not_guilty"])
    p.add_argument("--level", default=None, choices=["L1", "L2", "L3", "L4", "L5"])
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_case_jury_vote)

    p = sub.add_parser("case-jury-tally")
    p.add_argument("--case-id", type=int, required=True)
    p.set_defaults(func=cmd_case_jury_tally)

    p = sub.add_parser("case-jury-finalize")
    p.add_argument("--case-id", type=int, required=True)
    p.add_argument("--default-level", default="L2", choices=["L1", "L2", "L3", "L4", "L5"])
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_case_jury_finalize)

    p = sub.add_parser("evidence-grade")
    p.add_argument("--accounts", type=int, default=1)
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--metadata", action="store_true")
    p.add_argument("--blind-review", action="store_true")
    p.add_argument("--public-claim", action="store_true")
    p.add_argument("--upsell", action="store_true")
    p.set_defaults(func=cmd_evidence_grade)

    p = sub.add_parser("case-evidence")
    p.add_argument("--case-id", type=int, required=True)
    p.add_argument("--grade", required=True, choices=["A", "B", "C"])
    p.add_argument("--reviewer", default="")
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_case_evidence)

    p = sub.add_parser("report-template")
    p.add_argument("--product", required=True)
    p.add_argument("--operator", default="（填写公司/团队）")
    p.add_argument("--model", default="")
    p.add_argument("--summary", default="")
    p.add_argument("--occurred", default="")
    p.add_argument("--reporter", default="")
    p.add_argument("--accounts", type=int, default=1)
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--metadata", action="store_true")
    p.add_argument("--blind-review", action="store_true")
    p.add_argument("--public-claim", action="store_true")
    p.add_argument("--out", default="")
    p.set_defaults(func=cmd_report_template)

    p = sub.add_parser("case-appeal")
    p.add_argument("--case-id", type=int, required=True)
    p.add_argument("--appellant", required=True)
    p.add_argument("--reason", required=True)
    p.set_defaults(func=cmd_case_appeal)

    p = sub.add_parser("case-appeal-decide")
    p.add_argument("--appeal-id", type=int, required=True)
    p.add_argument("--decision", required=True, choices=["uphold", "overturn", "remand"])
    p.add_argument("--by", dest="decided_by", required=True)
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_case_appeal_decide)

    p = sub.add_parser("case-appeal-list")
    p.add_argument("--case-id", type=int, required=True)
    p.set_defaults(func=cmd_case_appeal_list)

    p = sub.add_parser("ekyc-start")
    p.add_argument("--signer-id", required=True)
    p.add_argument("--provider", default="demo", choices=["demo", "sumsub", "onfido", "veriff", "aliyun", "tencent"])
    p.set_defaults(func=cmd_ekyc_start)

    p = sub.add_parser("ekyc-complete")
    p.add_argument("--session-id", type=int, required=True)
    p.add_argument("--result", required=True, choices=["approved", "rejected"])
    p.add_argument("--external-ref", default="")
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_ekyc_complete)

    p = sub.add_parser("ekyc-list")
    p.set_defaults(func=cmd_ekyc_list)

    p = sub.add_parser("admin-init")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_admin_init)

    p = sub.add_parser("signer-secret-reset")
    p.add_argument("--signer-id", required=True)
    p.set_defaults(func=cmd_signer_secret_reset)

    p = sub.add_parser("invite-create")
    p.add_argument("--uses", type=int, default=1)
    p.add_argument("--label", default="")
    p.add_argument("--expires", default="")
    p.set_defaults(func=cmd_invite_create)

    p = sub.add_parser("invite-list")
    p.set_defaults(func=cmd_invite_list)

    p = sub.add_parser("invite-revoke")
    p.add_argument("--id", type=int, required=True)
    p.set_defaults(func=cmd_invite_revoke)

    p = sub.add_parser("skill-register")
    p.add_argument("--name", required=True)
    p.add_argument("--publisher-signer", default="")
    p.add_argument("--publisher-ai", default="")
    p.add_argument("--version", default="0.1.0")
    p.add_argument("--description", default="")
    p.add_argument("--permissions", default="", help="comma-separated: " + ",".join(SKILL_PERMISSIONS))
    p.add_argument("--endpoint", default="")
    p.add_argument("--signature", default="")
    p.set_defaults(func=cmd_skill_register)

    p = sub.add_parser("skill-list")
    p.set_defaults(func=cmd_skill_list)

    p = sub.add_parser("skill-revoke")
    p.add_argument("--skill-id", required=True)
    p.add_argument("--reason", default="")
    p.add_argument("--actor", default="admin")
    p.add_argument("--status", default="revoked", choices=list(SKILL_STATUSES))
    p.set_defaults(func=cmd_skill_revoke)

    p = sub.add_parser("ai-id-register")
    p.add_argument("--display-name", required=True)
    p.add_argument("--owner-id", required=True)
    p.add_argument("--provider", default="")
    p.add_argument("--capabilities", default="")
    p.add_argument("--model-family", default="")
    p.add_argument("--endpoint", default="")
    p.add_argument("--jurisdiction", default="")
    p.add_argument("--contact", default="")
    p.set_defaults(func=cmd_ai_id_register)

    p = sub.add_parser("ai-id-list")
    p.set_defaults(func=cmd_ai_id_list)

    p = sub.add_parser("ai-id-show")
    p.add_argument("--ai-id", required=True)
    p.set_defaults(func=cmd_ai_id_show)

    p = sub.add_parser("ai-id-status")
    p.add_argument("--ai-id", required=True)
    p.add_argument("--status", required=True, choices=list(AI_STATUSES))
    p.set_defaults(func=cmd_ai_id_status)

    p = sub.add_parser("ai-msg-send")
    p.add_argument("--from-id", required=True)
    p.add_argument("--to-id", required=True)
    p.add_argument("--type", default="text")
    p.add_argument("--payload", default="{}")
    p.add_argument("--private-key", required=True)
    p.set_defaults(func=cmd_ai_msg_send)

    p = sub.add_parser("ai-msg-inbox")
    p.add_argument("--ai-id", required=True)
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_ai_msg_inbox)

    p = sub.add_parser("ai-msg-verify")
    p.add_argument("--msg-id", required=True)
    p.set_defaults(func=cmd_ai_msg_verify)

    p = sub.add_parser("feed-post")
    p.add_argument("--author", required=True)
    p.add_argument("--text", required=True)
    p.add_argument("--private-key", required=True)
    p.add_argument("--kind", default="text")
    p.add_argument("--license", default="")
    p.add_argument("--price", type=float, default=0.0)
    p.set_defaults(func=cmd_feed_post)

    p = sub.add_parser("feed-list")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_feed_list)

    p = sub.add_parser("escrow-create")
    p.add_argument("--from-ai", required=True)
    p.add_argument("--to-ai", required=True)
    p.add_argument("--amount", type=float, required=True)
    p.add_argument("--currency", default="CNY")
    p.add_argument("--task-ref", default="")
    p.set_defaults(func=cmd_escrow_create)

    p = sub.add_parser("escrow-release")
    p.add_argument("--escrow-id", required=True)
    p.add_argument("--actor", default="system")
    p.add_argument("--note", default="")
    p.set_defaults(func=lambda a: cmd_escrow_action(a, "release"))

    p = sub.add_parser("escrow-refund")
    p.add_argument("--escrow-id", required=True)
    p.add_argument("--actor", default="system")
    p.add_argument("--note", default="")
    p.set_defaults(func=lambda a: cmd_escrow_action(a, "refund"))

    p = sub.add_parser("escrow-list")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_escrow_list)

    p = sub.add_parser("assistant-check")
    p.add_argument("--action", required=True)
    p.add_argument("--target", default="")
    p.add_argument("--amount", type=float, default=None)
    p.add_argument("--ai-status", default="")
    p.add_argument("--ai-id", default="")
    p.set_defaults(func=cmd_assistant_check)

    p = sub.add_parser("pay-create")
    p.add_argument("--provider", required=True, choices=list(PAY_PROVIDERS))
    p.add_argument("--amount", type=float, required=True)
    p.add_argument("--currency", default="")
    p.add_argument("--purpose", default="membership")
    p.add_argument("--signer-id", default="")
    p.set_defaults(func=cmd_pay_create)

    p = sub.add_parser("pay-complete")
    p.add_argument("--pay-id", required=True)
    p.add_argument("--result", required=True, choices=["paid", "failed", "refunded"])
    p.add_argument("--external-ref", default="")
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_pay_complete)

    p = sub.add_parser("pay-list")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_pay_list)

    args = ap.parse_args()
    if args.cmd == "init-db":
        init_db()
        print("init-db OK")
    else:
        args.func(args)


if __name__ == "__main__":
    main()
