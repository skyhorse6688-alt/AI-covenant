// AI Nexus 智枢 · E2EE 客户端加密（WebCrypto: ECDH P-256 + HKDF-SHA256 + AES-256-GCM）
// 私钥只保存在本浏览器 localStorage，服务器只存公钥和密文。
const AICrypto = (function () {
  const enc = new TextEncoder();
  const dec = new TextDecoder();
  function b64(buf) { const u = new Uint8Array(buf); let s = ''; for (let i = 0; i < u.length; i++) s += String.fromCharCode(u[i]); return btoa(s); }
  function unb64(s) { const bin = atob(s); const u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return u; }
  let mySid = null, myPrivB64 = null, myPubB64 = null;
  let keys = {};

  async function deriveAes(peerPubB64) {
    const priv = await crypto.subtle.importKey('pkcs8', unb64(myPrivB64), {name: 'ECDH', namedCurve: 'P-256'}, false, ['deriveBits']);
    const pub = await crypto.subtle.importKey('spki', unb64(peerPubB64), {name: 'ECDH', namedCurve: 'P-256'}, false, []);
    const bits = await crypto.subtle.deriveBits({name: 'ECDH', public: pub}, priv, 256);
    const hkdf = await crypto.subtle.importKey('raw', bits, 'HKDF', false, ['deriveKey']);
    return crypto.subtle.deriveKey(
      {name: 'HKDF', hash: 'SHA-256', salt: new Uint8Array(0), info: enc.encode('ai-covenant-v1')},
      hkdf, {name: 'AES-GCM', length: 256}, false, ['encrypt', 'decrypt']);
  }
  async function init(sid, sec) {
    mySid = sid;
    const privKey = 'aic_e2e_priv_' + sid, pubKey = 'aic_e2e_pub_' + sid;
    myPrivB64 = localStorage.getItem(privKey);
    myPubB64 = localStorage.getItem(pubKey);
    if (!myPrivB64 || !myPubB64) {
      const kp = await crypto.subtle.generateKey({name: 'ECDH', namedCurve: 'P-256'}, true, ['deriveBits']);
      myPrivB64 = b64(await crypto.subtle.exportKey('pkcs8', kp.privateKey));
      myPubB64 = b64(await crypto.subtle.exportKey('spki', kp.publicKey));
      localStorage.setItem(privKey, myPrivB64);
      localStorage.setItem(pubKey, myPubB64);
    }
    await keyRegister(sid, sec);
    await refreshKeys();
    return true;
  }
  async function keyRegister(sid, sec) {
    try {
      const r = await fetch('/api/keys/register', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({signer_id: sid, signer_secret: sec, public_key: myPubB64})});
      const j = await r.json();
      return j.ok;
    } catch (e) { return false; }
  }
  async function refreshKeys() {
    try {
      const r = await fetch('/api/keys/list?ts=' + Date.now(), {cache: 'no-store'});
      const j = await r.json();
      keys = {};
      if (j.ok) for (const k of (j.keys || [])) keys[k.signer_id] = k.public_key;
      if (myPubB64 && mySid) keys[mySid] = myPubB64;
    } catch (e) {}
    return keys;
  }
  function hasKey(sid) { return !!keys[sid]; }
  function getKeys() { return keys; }
  async function encryptDm(peerSid, text) {
    if (!keys[peerSid] || !myPrivB64) return null;
    const key = await deriveAes(keys[peerSid]);
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const ct = await crypto.subtle.encrypt({name: 'AES-GCM', iv}, key, enc.encode(text));
    return {alg: 'p256-aes256gcm-v1', iv: b64(iv), ct: b64(ct)};
  }
  async function decryptDm(fromSid, payload) {
    if (!payload || !keys[fromSid] || !myPrivB64) throw new Error('missing public key');
    const key = await deriveAes(keys[fromSid]);
    const pt = await crypto.subtle.decrypt({name: 'AES-GCM', iv: unb64(payload.iv)}, key, unb64(payload.ct));
    return dec.decode(pt);
  }
  async function encryptGroup(memberIds, text) {
    if (!myPrivB64) return null;
    for (const sid of memberIds) if (!keys[sid]) return null;
    const rawKey = crypto.getRandomValues(new Uint8Array(32));
    const gkey = await crypto.subtle.importKey('raw', rawKey, {name: 'AES-GCM'}, false, ['encrypt', 'decrypt']);
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const ct = await crypto.subtle.encrypt({name: 'AES-GCM', iv}, gkey, enc.encode(text));
    const wraps = {};
    for (const sid of memberIds) {
      const shared = await deriveAes(keys[sid]);
      const iv2 = crypto.getRandomValues(new Uint8Array(12));
      const w = await crypto.subtle.encrypt({name: 'AES-GCM', iv: iv2}, shared, rawKey);
      wraps[sid] = {iv: b64(iv2), ct: b64(w)};
    }
    return {alg: 'p256-group-aes256gcm-v1', iv: b64(iv), ct: b64(ct), wraps};
  }
  async function decryptGroup(fromSid, payload) {
    if (!payload || !payload.wraps || !myPrivB64) throw new Error('bad payload');
    const wrap = payload.wraps[mySid];
    if (!wrap) throw new Error('no key wrap for me');
    if (!keys[fromSid]) throw new Error('missing sender key');
    const shared = await deriveAes(keys[fromSid]);
    const raw = await crypto.subtle.decrypt({name: 'AES-GCM', iv: unb64(wrap.iv)}, shared, unb64(wrap.ct));
    const gkey = await crypto.subtle.importKey('raw', raw, {name: 'AES-GCM'}, false, ['decrypt']);
    const pt = await crypto.subtle.decrypt({name: 'AES-GCM', iv: unb64(payload.iv)}, gkey, unb64(payload.ct));
    return dec.decode(pt);
  }
  function exportKey() { return {signer_id: mySid, private_key: myPrivB64, public_key: myPubB64}; }
  async function importKey(sid, obj) {
    if (!obj || !obj.private_key || !obj.public_key) throw new Error('bad key file');
    localStorage.setItem('aic_e2e_priv_' + sid, obj.private_key);
    localStorage.setItem('aic_e2e_pub_' + sid, obj.public_key);
    return true;
  }
  return {init, refreshKeys, hasKey, getKeys, encryptDm, decryptDm, encryptGroup, decryptGroup, exportKey, importKey};
})();
