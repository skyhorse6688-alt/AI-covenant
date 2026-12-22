const $ = id => document.getElementById(id);
let SERVER = localStorage.getItem('ai_law_server') || 'http://127.0.0.1:8765';
let D = null;

function fmt(n) {
  if (n === undefined || n === null) return '-';
  return Number(n).toLocaleString('en-US');
}

function render() {
  if (!D) return;
  const s = D.summary || {};
  $('s-signers').textContent = (s.signers_total ?? '-') + ' / ' + (s.signers_active ?? '-');
  $('s-days').textContent = s.ledger_days ?? '-';
  $('s-pcp').textContent = s.pcp_total ?? '-';
  $('s-pcu').textContent = fmt(s.pcu_total ?? (D.pcu && D.pcu.total));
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
  renderSearch();
}

function renderSearch() {
  const box = $('qres');
  const kw = ($('q').value || '').trim().toLowerCase();
  if (!kw) {
    box.className = 'muted';
    box.textContent = '输入后显示状态 / PCP / PCU / 签署日期';
    return;
  }
  const terms = kw.split(/\s+/);
  const hits = (D.signers || []).filter(s =>
    terms.every(t => (String(s.signer_id || '') + ' ' + String(s.display_name || '') + ' ' + String(s.status || '')).toLowerCase().includes(t)));
  if (!hits.length) {
    box.className = 'muted';
    box.textContent = '未找到匹配的签署者';
    return;
  }
  box.className = '';
  box.innerHTML = '';
  for (const s of hits.slice(0, 8)) {
    const div = document.createElement('div');
    div.style.marginBottom = '6px';
    const b = document.createElement('b'); b.textContent = s.display_name || '';
    const id = document.createElement('span'); id.className = 'mono'; id.textContent = ' ' + s.signer_id;
    const meta = document.createElement('div'); meta.className = 'muted';
    meta.textContent = `状态 ${s.status}${s.verify_level ? ' · 验证 ' + s.verify_level : ''} · PCP ${s.pcp} · PCU ${s.pcu} · 签署 ${s.signed_convention_at || '-'}`;
    div.append(b, id, meta);
    box.append(div);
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
      notice = '未连上登记处（' + SERVER + '）：当前显示扩展内置的示例数据。请在 D:\\workflow\\ai-law 运行 python -X utf8 portal.py 后点刷新。';
    } catch (e2) {
      $('notice').style.display = 'block';
      $('notice').textContent = '加载失败：' + e;
      return;
    }
  }
  const n = $('notice');
  if (notice) { n.style.display = 'block'; n.textContent = notice; }
  else n.style.display = 'none';
  $('server').value = SERVER;
  render();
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
$('open-landing').addEventListener('click', () => openPath('/'));
$('open-convention').addEventListener('click', () => openPath('/convention.html'));
load();
