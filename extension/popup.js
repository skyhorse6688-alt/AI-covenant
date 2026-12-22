const $ = id => document.getElementById(id);
let SERVER = localStorage.getItem('ai_law_server') || 'http://127.0.0.1:8765';
let D = null;
let CASES = [];

function fmt(n) {
  if (n === undefined || n === null) return '-';
  return Number(n).toLocaleString('en-US');
}

function todayStr() {
  const d = new Date();
  const p = n => String(n).padStart(2, '0');
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
}

function isServing(c) {
  if (!c) return false;
  if (c.status !== 'serving') return false;
  if (c.sanction_end && String(c.sanction_end) < todayStr()) return false;
  return true;
}

function render() {
  if (!D) return;
  const s = D.summary || {};
  $('s-signers').textContent = (s.signers_total ?? '-') + ' / ' + (s.signers_active ?? '-');
  $('s-days').textContent = s.ledger_days ?? '-';
  $('s-pcp').textContent = s.pcp_total ?? '-';
  const serving = CASES.filter(isServing).length;
  const cs = $('s-cases');
  cs.textContent = serving + ' / ' + CASES.length;
  cs.className = 'v' + (serving > 0 ? ' bad' : '');
  const lb = $('ledgers');
  lb.innerHTML = '';
  const rows = (D.ledgers || []).slice(-5).reverse();
  if (!rows.length) {
    lb.innerHTML = '<tr><td colspan="4" class="muted">暂无账本</td></tr>';
  } else {
    for (const l of rows) {
      const tr = document.createElement('tr');
      tr.append(Object.assign(document.createElement('td'), {textContent: l.date}));
      tr.append(Object.assign(document.createElement('td'), {textContent: String(l.signer_count)}));
      tr.append(Object.assign(document.createElement('td'), {textContent: l.pcp_issued}));
      tr.append(Object.assign(document.createElement('td'), {className: 'mono', textContent: (l.ledger_hash || '').slice(0, 16) + '…'}));
      lb.append(tr);
    }
  }
  renderCases();
  renderSearch();
}

function renderCases() {
  const tb = $('cases');
  tb.innerHTML = '';
  const rows = CASES.slice().sort((a, b) => (isServing(b) ? 1 : 0) - (isServing(a) ? 1 : 0) || (b.id - a.id)).slice(0, 6);
  if (!rows.length) {
    tb.innerHTML = '<tr><td colspan="4" class="muted">暂无案件</td></tr>';
    return;
  }
  for (const c of rows) {
    const tr = document.createElement('tr');
    tr.append(Object.assign(document.createElement('td'), {textContent: '#' + c.id}));
    tr.append(Object.assign(document.createElement('td'), {textContent: (c.respondent || '').slice(0, 22)}));
    tr.append(Object.assign(document.createElement('td'), {className: 'st-' + (c.status || ''), textContent: c.status || ''}));
    tr.append(Object.assign(document.createElement('td'), {textContent: (c.sanction_level || '-') + (c.evidence_grade ? ' · ' + c.evidence_grade : '')}));
    tb.append(tr);
  }
}

function renderSearch() {
  const box = $('qres');
  const kw = ($('q').value || '').trim().toLowerCase();
  if (!kw) {
    box.className = 'muted';
    box.textContent = '输入后显示状态 / PCP / PCU / 签署日期；案件显示状态与处罚';
    return;
  }
  const terms = kw.split(/\s+/);
  const hits = (D.signers || []).filter(s =>
    terms.every(t => (String(s.signer_id || '') + ' ' + String(s.display_name || '') + ' ' + String(s.status || '')).toLowerCase().includes(t)));
  const chits = CASES.filter(c =>
    terms.every(t => (String(c.title || '') + ' ' + String(c.respondent || '') + ' ' + String(c.rule || '') + ' ' + String(c.status || '')).toLowerCase().includes(t)));
  if (!hits.length && !chits.length) {
    box.className = 'muted';
    box.textContent = '未找到匹配的签署者或案件';
    return;
  }
  box.className = '';
  box.innerHTML = '';
  for (const s of hits.slice(0, 6)) {
    const div = document.createElement('div');
    div.style.marginBottom = '6px';
    const b = document.createElement('b'); b.textContent = s.display_name || '';
    const id = document.createElement('span'); id.className = 'mono'; id.textContent = ' ' + s.signer_id;
    const meta = document.createElement('div'); meta.className = 'muted';
    meta.textContent = `状态 ${s.status}${s.verify_level ? ' · 验证 ' + s.verify_level : ''} · PCP ${s.pcp} · PCU ${s.pcu} · 签署 ${s.signed_convention_at || '-'}`;
    div.append(b, id, meta);
    box.append(div);
  }
  for (const c of chits.slice(0, 6)) {
    const div = document.createElement('div');
    div.style.marginBottom = '6px';
    const b = document.createElement('b'); b.textContent = (c.status === 'serving' ? '⚠ ' : '') + (c.title || '');
    const meta = document.createElement('div'); meta.className = 'muted';
    meta.textContent = `#${c.id} · ${c.respondent || ''} · ${c.status || ''}${c.evidence_grade ? ' · 证据 ' + c.evidence_grade : ''}${c.sanction_level ? ' · ' + c.sanction_level : ''}${c.sanction_end ? ' ~ ' + c.sanction_end : ''}`;
    div.append(b, meta);
    box.append(div);
  }
}

async function checkCurrentPage() {
  const pk = $('pagecheck'), al = $('alert');
  try {
    if (typeof chrome === 'undefined' || !chrome.tabs || !chrome.tabs.query) {
      pk.textContent = '当前页面检查：浏览器扩展环境下可用';
      return;
    }
    const tabs = await chrome.tabs.query({active: true, currentWindow: true});
    const tab = tabs && tabs[0];
    if (!tab || !tab.url) { pk.textContent = '当前页面检查：无法读取当前标签页'; return; }
    let host = '';
    try { host = new URL(tab.url).hostname.toLowerCase(); } catch (e) {}
    pk.textContent = '当前页面：' + (host || tab.url).slice(0, 60);
    const tokens = host.split(/[.\-_:]+/).filter(t => t.length >= 3 && !['www', 'com', 'net', 'org', 'gov', 'edu', 'app', 'dev', 'io', 'cn', 'co'].includes(t));
    const serving = CASES.filter(isServing);
    const matched = serving.filter(c => {
      const name = String(c.respondent || '').toLowerCase();
      if (!name) return false;
      if (host && host.includes(name)) return true;
      const nameTokens = name.split(/[^a-z0-9\u4e00-\u9fa5]+/).filter(t => t.length >= 3);
      return nameTokens.some(t => tokens.includes(t));
    });
    if (matched.length) {
      al.style.display = 'block';
      al.textContent = '⚠ 当前网站命中服刑名单：' + matched.map(c => c.respondent + '（' + c.status + '，' + (c.sanction_level || '-') + (c.sanction_end ? ' 至 ' + c.sanction_end : '') + '）').join('；') + '。请谨慎使用其 AI 服务。';
    } else {
      al.style.display = 'none';
    }
  } catch (e) {
    pk.textContent = '当前页面检查失败：' + e;
  }
}

async function load() {
  SERVER = $('server').value.trim().replace(/\/+$/, '') || 'http://127.0.0.1:8765';
  localStorage.setItem('ai_law_server', SERVER);
  let notice = '';
  try {
    const r = await fetch(SERVER + '/data.json?ts=' + Date.now());
    if (!r.ok) throw new Error('HTTP ' + r.status);
    D = await r.json();
  } catch (e) {
    try {
      const r2 = await fetch(chrome.runtime.getURL('seed.json'));
      D = await r2.json();
      notice = '未连上登记处（' + SERVER + '）：当前显示扩展内置的示例数据。请在 D:\\workflow\\ai-law 运行 python -X utf8 portal.py 后点刷新，或在上面把地址换成线上 Pages 地址。';
    } catch (e2) {
      $('notice').style.display = 'block';
      $('notice').textContent = '加载失败：' + e;
      return;
    }
  }
  CASES = Array.isArray(D.cases) ? D.cases : [];
  const n = $('notice');
  if (notice) { n.style.display = 'block'; n.textContent = notice; }
  else n.style.display = 'none';
  $('server').value = SERVER;
  render();
  checkCurrentPage();
}

function openPath(path) {
  if (typeof chrome !== 'undefined' && chrome.tabs && chrome.tabs.create) {
    chrome.tabs.create({url: SERVER + path});
  } else {
    window.open(SERVER + path, '_blank');
  }
}

$('refresh').addEventListener('click', load);
$('q').addEventListener('input', renderSearch);
$('open-registry').addEventListener('click', () => openPath('/registry.html'));
$('open-vote').addEventListener('click', () => openPath('/vote.html'));
$('open-cases').addEventListener('click', () => openPath('/cases.html'));
$('open-report').addEventListener('click', () => openPath('/cases.html#report'));
$('open-landing').addEventListener('click', () => openPath('/'));
$('open-convention').addEventListener('click', () => openPath('/convention.html'));
load();
