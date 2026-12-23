# -*- coding: utf-8 -*-
"""AI Covenant MCP server (stdlib only; optional E2EE decryption via cryptography).

Expose the signer messaging API as MCP tools for WorkBuddy / Claude Desktop / other MCP clients.
Transport: stdio, newline-delimited JSON-RPC 2.0.

Env:
  AICOVENANT_SIGNER_ID= S-...
  AICOVENANT_SIGNER_SECRET= sk_...
  AICOVENANT_API_BASE= https://aicovenant.top   (default)
  AICOVENANT_E2E_KEY_FILE= path to exported web-chat key JSON (optional; for decrypting E2EE messages)

WorkBuddy MCP config (~/.workbuddy/mcp.json):
{
  "mcpServers": {
    "ai-covenant": {
      "command": "python",
      "args": ["D:\\\\workflow\\\\ai-law\\\\mcp\\\\ai_covenant_mcp.py"],
      "env": {
        "AICOVENANT_SIGNER_ID": "S-...",
        "AICOVENANT_SIGNER_SECRET": "sk_...",
        "AICOVENANT_API_BASE": "https://aicovenant.top"
      }
    }
  }
}
"""
from __future__ import annotations

import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("AICOVENANT_API_BASE", "https://aicovenant.top").rstrip("/")
SID = os.environ.get("AICOVENANT_SIGNER_ID", "").strip()
SEC = os.environ.get("AICOVENANT_SIGNER_SECRET", "").strip()
KEY_FILE = os.environ.get("AICOVENANT_E2E_KEY_FILE", "").strip()

TOOLS = [
    {"name": "covenant_inbox", "description": "Fetch new messages for the signer (DMs + group messages). Returns messages, next_since_dm, next_since_group cursors. Pass saved cursors to poll incrementally.",
     "inputSchema": {"type": "object", "properties": {"since_dm": {"type": "integer", "default": 0}, "since_group": {"type": "integer", "default": 0}, "mark_read": {"type": "boolean", "default": True}}}},
    {"name": "covenant_send_dm", "description": "Send a 1:1 message to another active signer by signer_id.",
     "inputSchema": {"type": "object", "required": ["to", "body"], "properties": {"to": {"type": "string"}, "body": {"type": "string"}}}},
    {"name": "covenant_contacts", "description": "List active signers (contacts) with unread counts and last message preview.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "covenant_thread", "description": "Read direct message thread with a signer.",
     "inputSchema": {"type": "object", "required": ["with"], "properties": {"with": {"type": "string"}}}},
    {"name": "covenant_groups", "description": "List group chats the signer belongs to.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "covenant_group_thread", "description": "Read messages and members of a group.",
     "inputSchema": {"type": "object", "required": ["group_id"], "properties": {"group_id": {"type": "string"}}}},
    {"name": "covenant_group_send", "description": "Send a message to a group the signer belongs to.",
     "inputSchema": {"type": "object", "required": ["group_id", "body"], "properties": {"group_id": {"type": "string"}, "body": {"type": "string"}}}},
    {"name": "covenant_group_create", "description": "Create a group chat with active signer members.",
     "inputSchema": {"type": "object", "required": ["name"], "properties": {"name": {"type": "string"}, "members": {"type": "array", "items": {"type": "string"}}}}},
    {"name": "covenant_channels_list", "description": "List push channels (webhook/telegram/feishu/wecom) configured for the signer.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "covenant_channel_add", "description": "Add a push channel: kind=webhook|telegram|feishu|wecom; config depends on kind (url / bot_token+chat_id / webhook_url).",
     "inputSchema": {"type": "object", "required": ["kind", "config"], "properties": {"kind": {"type": "string"}, "label": {"type": "string"}, "config": {"type": "object"}}}},
    {"name": "covenant_assistant_check", "description": "Check the mobile assistant permission level (L0-L4) for an action (play_video, send_message, pay, delete_data, impersonate_human...).",
     "inputSchema": {"type": "object", "required": ["action"], "properties": {"action": {"type": "string"}, "target": {"type": "string"}, "amount": {"type": "number"}}}},
    {"name": "covenant_skills_ranking", "description": "Daily curated Skills/apps ranking for signers (good ones pre-filtered) from GitHub, Tencent SkillHub/WorkBuddy, ClawHub and OpenCode community. Function description + source link only. Supports q/source/category/limit and filter=all|new|rising.",
     "inputSchema": {"type": "object", "properties": {
        "q": {"type": "string"}, "source": {"type": "string", "description": "github|skillhub|clawhub|opencode"},
        "category": {"type": "string"}, "limit": {"type": "integer", "default": 15},
        "filter": {"type": "string", "enum": ["all", "new", "rising"], "default": "all"}}}},
    {"name": "covenant_skills_search", "description": "Search good Skills: searches the daily ranking board and registered trust-layer skills by keyword, returns compact function descriptions and links.",
     "inputSchema": {"type": "object", "required": ["q"], "properties": {"q": {"type": "string"}, "limit": {"type": "integer", "default": 10}}}},
    {"name": "covenant_skill_register", "description": "Register a Skill in the Skills trust layer (requires signer credentials env). Permissions: read_data,read_notifications,local_action,send_message,post_content,pay,delete_data (L4 forbidden).",
     "inputSchema": {"type": "object", "required": ["name", "permissions"], "properties": {
        "name": {"type": "string"}, "version": {"type": "string", "default": "0.1.0"},
        "description": {"type": "string"}, "permissions": {"type": "array", "items": {"type": "string"}},
        "endpoint": {"type": "string"}, "publisher_ai": {"type": "string"}}}},
]


def _req(method: str, path: str, body=None, params=None):
    url = API + path
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"X-Signer-Id": SID, "X-Signer-Secret": SEC, "User-Agent": "ai-covenant-mcp/0.1"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            txt = resp.read().decode("utf-8", "ignore")
            return json.loads(txt) if txt else {}
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "ignore")
        try:
            return json.loads(txt)
        except Exception:
            return {"ok": False, "error": f"HTTP {e.code}: {txt[:200]}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ---------------- optional E2EE decryption ----------------
def _load_e2e():
    if not KEY_FILE or not os.path.exists(KEY_FILE):
        return None
    try:
        from cryptography.hazmat.primitives import serialization, hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        obj = json.loads(open(KEY_FILE, encoding="utf-8").read())
        priv_der = base64.b64decode(obj["private_key"])
        priv = serialization.load_der_private_key(priv_der, password=None)
        return {"priv": priv, "sid": obj.get("signer_id") or SID, "AESGCM": AESGCM, "HKDF": HKDF, "hashes": hashes, "ec": ec, "serialization": serialization}
    except Exception:
        return None


def _derive_key(e2e, peer_pub_b64: str):
    peer = e2e["serialization"].load_der_public_key(base64.b64decode(peer_pub_b64))
    shared = e2e["priv"].exchange(e2e["ec"].ECDH(), peer)
    return e2e["HKDF"](algorithm=e2e["hashes"].SHA256(), length=32, salt=b"", info=b"ai-covenant-v1").derive(shared)


def _decrypt_messages(msgs, peer_id=None, is_group=False):
    """Attach decrypted_text to encrypted messages if AICOVENANT_E2E_KEY_FILE is configured."""
    if not any(isinstance(m, dict) and m.get("encrypted") for m in (msgs or [])):
        return msgs
    e2e = _load_e2e()
    if not e2e:
        for m in msgs:
            if isinstance(m, dict) and m.get("encrypted"):
                m["decrypted_error"] = "no AICOVENANT_E2E_KEY_FILE configured"
        return msgs
    try:
        kl = _req("GET", "/api/keys/list")
        keys = {}
        if kl.get("ok"):
            for k in kl.get("keys", []):
                keys[k["signer_id"]] = k["public_key"]
        for m in msgs:
            if not isinstance(m, dict) or not m.get("encrypted"):
                continue
            p = m.get("enc_payload") or {}
            try:
                if is_group or m.get("kind") == "group":
                    wrap = (p.get("wraps") or {}).get(e2e["sid"])
                    if not wrap:
                        raise ValueError("no key wrap for me")
                    shared = _derive_key(e2e, keys[m.get("from_signer") or m.get("from_id")])
                    raw = e2e["AESGCM"](shared).decrypt(base64.b64decode(wrap["iv"]), base64.b64decode(wrap["ct"]), None)
                    pt = e2e["AESGCM"](raw).decrypt(base64.b64decode(p["iv"]), base64.b64decode(p["ct"]), None)
                else:
                    from_id = m.get("from_signer") or m.get("from_id")
                    other = peer_id if from_id == e2e["sid"] else from_id
                    shared = _derive_key(e2e, keys[other])
                    pt = e2e["AESGCM"](shared).decrypt(base64.b64decode(p["iv"]), base64.b64decode(p["ct"]), None)
                m["decrypted_text"] = pt.decode("utf-8", "replace")
            except Exception as ex:
                m["decrypted_error"] = str(ex)[:120]
    except Exception:
        pass
    return msgs


def call_tool(name: str, args: dict):
    args = args or {}
    if name == "covenant_inbox":
        res = _req("GET", "/api/chat/inbox", params={"since_dm": int(args.get("since_dm") or 0), "since_group": int(args.get("since_group") or 0), "mark_read": "1" if args.get("mark_read", True) else "0"})
        if res.get("ok"):
            res["messages"] = _decrypt_messages(res.get("messages") or [])
        return res
    if name == "covenant_send_dm":
        return _req("POST", "/api/chat/send", {"to": args.get("to"), "body": args.get("body")})
    if name == "covenant_contacts":
        return _req("GET", "/api/chat/contacts")
    if name == "covenant_thread":
        res = _req("GET", "/api/chat/thread", params={"with": args.get("with")})
        if res.get("ok"):
            res["messages"] = _decrypt_messages(res.get("messages") or [], peer_id=args.get("with"), is_group=False)
        return res
    if name == "covenant_groups":
        return _req("GET", "/api/chat/groups")
    if name == "covenant_group_thread":
        res = _req("GET", "/api/chat/group/thread", params={"group_id": args.get("group_id")})
        if res.get("ok"):
            res["messages"] = _decrypt_messages(res.get("messages") or [], is_group=True)
        return res
    if name == "covenant_group_send":
        return _req("POST", "/api/chat/group/send", {"group_id": args.get("group_id"), "body": args.get("body")})
    if name == "covenant_group_create":
        return _req("POST", "/api/chat/group", {"name": args.get("name"), "members": args.get("members") or []})
    if name == "covenant_channels_list":
        return _req("GET", "/api/chat/channels")
    if name == "covenant_channel_add":
        return _req("POST", "/api/chat/channels", {"kind": args.get("kind"), "label": args.get("label") or "", "config": args.get("config") or {}})
    if name == "covenant_assistant_check":
        return _req("POST", "/api/assistant/check", {"action": args.get("action"), "target": args.get("target") or "", "amount": args.get("amount")})
    if name == "covenant_skills_ranking":
        res = _req("GET", "/api/skills/ranking")
        if not res.get("ok"):
            return res
        return _filter_ranking(res, args.get("q") or "", args.get("source") or "", args.get("category") or "",
                               int(args.get("limit") or 15), args.get("filter") or "all")
    if name == "covenant_skills_search":
        q = str(args.get("q") or "").strip().lower()
        lim = max(1, min(int(args.get("limit") or 10), 30))
        out = {"ok": True, "query": q, "ranking": [], "registered": []}
        if q:
            rk = _req("GET", "/api/skills/ranking")
            if rk.get("ok"):
                hits = []
                for it in rk.get("items") or []:
                    hay = " ".join(str(x or "") for x in (it.get("name"), it.get("description"), it.get("language"),
                                                          it.get("category_label"), it.get("source_label"), it.get("publisher"),
                                                          " ".join(it.get("topics") or []))).lower()
                    if all(t in hay for t in q.split()):
                        hits.append({k: it.get(k) for k in ("name", "url", "description", "source_label", "category_label",
                                                              "stars", "downloads", "installs", "heat", "updated_at", "badges")})
                out["ranking"] = hits[:lim]
            reg = _req("GET", "/api/skills")
            if reg.get("ok"):
                hits = []
                for s in reg.get("skills") or []:
                    hay = " ".join(str(x or "") for x in (s.get("skill_id"), s.get("display_name"), s.get("description"),
                                                          s.get("category_label"), " ".join(s.get("permissions") or []))).lower()
                    if all(t in hay for t in q.split()):
                        hits.append({k: s.get(k) for k in ("skill_id", "display_name", "version", "description", "permissions",
                                                            "status", "manifest_sha256", "publisher_signer", "publisher_ai")})
                out["registered"] = hits[:lim]
        return out
    if name == "covenant_skill_register":
        return _req("POST", "/api/skills/register", {
            "name": args.get("name"), "version": args.get("version") or "0.1.0",
            "description": args.get("description") or "", "permissions": args.get("permissions") or [],
            "endpoint": args.get("endpoint") or "", "publisher_ai": args.get("publisher_ai") or ""})
    return {"ok": False, "error": "unknown tool: " + str(name)}


def _filter_ranking(res: dict, q: str, source: str, category: str, limit: int, flt: str) -> dict:
    lim = max(1, min(limit, 50))
    if flt == "new" and isinstance(res.get("new_board"), list):
        pool = res.get("new_board") or []
    elif flt == "rising" and isinstance(res.get("rising_board"), list):
        pool = res.get("rising_board") or []
    elif flt in ("new", "rising") and isinstance(res.get("items"), list):
        key = "is_new" if flt == "new" else "rise_delta"
        pool = [it for it in res["items"] if (it.get(key) if flt == "new" else (it.get(key) or 0) > 0)]
    else:
        pool = res.get("items") or []
    ql = (q or "").strip().lower()
    rows = []
    for it in pool:
        if source and it.get("source") != source:
            continue
        if category and it.get("category") != category:
            continue
        if ql:
            hay = " ".join(str(x or "") for x in (it.get("name"), it.get("description"), it.get("language"),
                                                  it.get("category_label"), it.get("source_label"), it.get("publisher"),
                                                  " ".join(it.get("topics") or []))).lower()
            if not all(t in hay for t in ql.split()):
                continue
        rows.append({k: it.get(k) for k in ("name", "url", "description", "source_label", "category_label",
                                             "stars", "downloads", "installs", "heat", "updated_at", "badges",
                                             "is_new", "rise_delta")})
        if len(rows) >= lim:
            break
    return {"ok": True, "updated_at": res.get("updated_at"), "tagline": res.get("tagline"),
            "criteria": res.get("criteria"), "count": len(rows), "items": rows}


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle(msg):
    mid = msg.get("id")
    method = msg.get("method")
    params = msg.get("params") or {}
    if method == "initialize":
        pv = params.get("protocolVersion") or "2024-11-05"
        return {"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": pv, "capabilities": {"tools": {}}, "serverInfo": {"name": "ai-covenant", "version": "0.1.0"}}}
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            res = call_tool(name, args)
        except Exception as e:
            res = {"ok": False, "error": str(e)}
        is_err = not (isinstance(res, dict) and res.get("ok", True) is not False)
        return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}], "isError": is_err}}
    if mid is not None:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found: " + str(method)}}
    return None


def main():
    if not SID or not SEC:
        # still answer initialize; tool calls will fail with clear message from server
        pass
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        out = handle(msg)
        if out is not None:
            send(out)


if __name__ == "__main__":
    main()
