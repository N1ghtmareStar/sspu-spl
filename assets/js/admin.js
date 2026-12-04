/* ============================================================
   SSPU SP.League — local recorder
   ============================================================ */
(function () {
  'use strict';
  const SPL = window.SPL;
  const e = SPL.esc;
  const icon = SPL.icon;
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));

  const state = { dayId: null, table: null, tab: 'record', message: '', dirty: false, token: '', publishing: false };
  let data = null;

  const PUBLISH = {
    owner: 'N1ghtmareStar',
    repo: 'sspu-spl',
    branch: 'main',
    pages: ['index.html', 'schedule.html', 'standings.html', 'data.html', 'teams.html', 'team.html', 'handbook.html', 'archive.html', 'archive-team.html', 'records.html', 'admin.html']
  };

  const stageLabel = s => SPL.stageName(s);
  const halfCount = entry => entry.stage === 'regular'
    ? (entry.halves || SPL.meta.halvesPerDay || 2)
    : (entry.halves || (entry.stage === 'semifinal' ? (SPL.meta.semifinalHalves || 16) : (SPL.meta.finalHalves || 12)));
  const resultKey = (dayId, table) => `${dayId}-t${table}`;

  // 点数允许直接输 5 位；只输 3 位时自动补两个 0（如 417 -> 41700）。
  function normalizeScore(raw) {
    let v = String(raw == null ? '' : raw).trim().replace(/[^\d-]/g, '');
    if (!v) return '';
    const negative = v.startsWith('-');
    v = v.replace(/-/g, '');
    if (/^\d{3}$/.test(v)) v += '00';
    return (negative ? '-' : '') + v;
  }

  function firstIncomplete() {
    for (const entry of SPL.schedule) {
      for (const tb of entry.tables || []) {
        const r = SPL.resultFor(entry.id, tb.no);
        if (!r || (r.halves || []).length < halfCount(entry)) return { dayId: entry.id, table: tb.no };
      }
    }
    return { dayId: SPL.schedule[0] ? SPL.schedule[0].id : null, table: 1 };
  }

  function currentEntry() {
    return SPL.schedule.find(x => x.id === state.dayId) || SPL.schedule[0];
  }
  function currentTable() {
    const entry = currentEntry();
    if (!entry) return null;
    return (entry.tables || []).find(t => Number(t.no) === Number(state.table)) || (entry.tables || [])[0];
  }

  function saveDraft(silent) {
    data = SPL.cleanData();
    SPL.draft.write(data);
    if (!silent) { state.message = '已保存到浏览器本地草稿。可在右侧直接发布到线上，或导出备份。'; state.dirty = false; }
    render();
  }

  function setMessage(msg, bad) {
    state.message = msg;
    state.bad = !!bad;
  }

  /* ---------- direct publish ---------- */
  function toBase64(text) {
    const bytes = new TextEncoder().encode(text);
    let bin = '';
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) {
      bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return btoa(bin);
  }

  function cleanToken(raw) {
    return String(raw == null ? '' : raw)
      .trim()
      .replace(/^Bearer\s+/i, '')
      .replace(/["']/g, '')
      .replace(/\s+/g, '');
  }

  async function ghApi(path, token, options) {    const res = await fetch(`https://api.github.com/repos/${PUBLISH.owner}/${PUBLISH.repo}${path}`, {
      cache: 'no-store',
      ...options,
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'Content-Type': 'application/json',
        ...(options && options.headers ? options.headers : {})
      }
    });
    let body = null;
    try { body = await res.json(); } catch (err) { body = null; }
    if (!res.ok) {
      const msg = body && body.message ? body.message : `GitHub API HTTP ${res.status}`;
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return body;
  }

  async function createBlob(text, token) {
    const blob = await ghApi('/git/blobs', token, {
      method: 'POST',
      body: JSON.stringify({ content: toBase64(text), encoding: 'base64' })
    });
    return blob.sha;
  }

  async function publishData(explicitToken) {
    if (state.publishing) return;
    const input = document.getElementById('gh-token');
    const token = cleanToken(explicitToken) || cleanToken(input && input.value) || cleanToken(state.token);
    if (!token) {
      setMessage('发布需要 GitHub Token：请先在右侧「发布到线上」填写，或重新登录后再试。', true);
      render();
      return;
    }
    state.token = token;
    state.publishing = true;
    state.bad = false;
    state.commitUrl = '';
    state.message = '正在读取页面并提交到 GitHub…';
    render();

    try {
      const version = 'p' + Date.now().toString(36);
      const pages = await Promise.all(PUBLISH.pages.map(async path => {
        const res = await fetch(path + '?publish=' + Date.now(), { cache: 'no-store' });
        if (!res.ok) throw new Error(`读取 ${path} 失败（HTTP ${res.status}）`);
        return [path, (await res.text()).replace(/data\/league\.js\?v=[^"']+/g, `data/league.js?v=${version}`)];
      }));

      const ref = await ghApi(`/git/ref/heads/${PUBLISH.branch}`, token);
      const head = ref.object.sha;
      const headCommit = await ghApi(`/git/commits/${head}`, token);

      const entries = [];
      entries.push(['data/league.js', await createBlob(SPL.exportData(SPL.cleanData()), token)]);
      for (const [path, html] of pages) entries.push([path, await createBlob(html, token)]);

      const tree = await ghApi('/git/trees', token, {
        method: 'POST',
        body: JSON.stringify({
          base_tree: headCommit.tree.sha,
          tree: entries.map(([path, sha]) => ({ path, mode: '100644', type: 'blob', sha }))
        })
      });
      const commit = await ghApi('/git/commits', token, {
        method: 'POST',
        body: JSON.stringify({
          message: 'Update league data from recorder',
          tree: tree.sha,
          parents: [head]
        })
      });
      await ghApi(`/git/refs/heads/${PUBLISH.branch}`, token, {
        method: 'PATCH',
        body: JSON.stringify({ sha: commit.sha, force: false })
      });

      state.publishing = false;
      state.dirty = false;
      state.commitUrl = `https://github.com/${PUBLISH.owner}/${PUBLISH.repo}/commit/${commit.sha}`;
      setMessage('已发布到 GitHub：数据与页面缓存版本已更新。GitHub Pages 通常 1 分钟内完成部署。');
      render();
    } catch (err) {
      state.publishing = false;
      let hint = '';
      if (err.status === 401) {
        state.token = '';
        hint = '（Token 本身无效、已过期或复制不完整；请重新生成并粘贴完整的 Token）';
      } else if (err.status === 403) {
        hint = '（Token 没有该仓库的 Contents 读写权限）';
      } else if (err.status === 404) {
        hint = '（仓库不存在，或 Token 没有该仓库权限）';
      }
      setMessage('发布失败：' + err.message + hint, true);
      render();
    }
  }


  /* ---------- record panel ---------- */
  function halfBox(entry, tb, teams, hi, existing) {
    const rows = teams.map((id, k) => {
      const t = SPL.teamMap[id];
      const seat = existing && existing.seats ? (existing.seats.find(s => s.teamId === id) || existing.seats[k]) : null;
      return `<div class="entry-row" data-team="${e(id)}" data-seat="${k}">
        <span class="seed">${String(k + 1).padStart(2, '0')}</span>
        <span class="team-pick" style="--tc:${e(t.color)}"><img src="${e(t.logo)}" alt=""/><span>${e(t.name)}</span></span>
        <select data-player aria-label="${e(t.name)} 出场选手">
          <option value="">选择选手</option>
          ${t.players.map(p => `<option value="${e(p.id)}" ${seat && seat.playerId === p.id ? 'selected' : ''}>${e(p.name)}${p.role === 'captain' ? ' · C' : ''}</option>`).join('')}
        </select>
        <input class="score" data-score type="text" inputmode="numeric" autocomplete="off" maxlength="7" placeholder="5位 / 3位点数" title="可输入5位点数；只输入3位时自动补两个0" value="${seat && Number.isFinite(Number(seat.score)) ? Number(seat.score) : ''}" aria-label="${e(t.name)} 点数"/>
        <span class="pt-preview dim" data-pt>—</span>
      </div>`;
    }).join('');
    return `<div class="half-box" data-half="${hi}">
      <div class="half-box-head"><span>HALF ${hi + 1} / 第 ${hi + 1} 半庄</span><span class="sum" data-sum>合计 0 / 100,000</span></div>
      ${rows}
      <div style="padding:8px 10px;display:flex;gap:8px;align-items:center;border-top:1px solid var(--line-soft)">
        <button class="btn btn-sm btn-ghost" data-fill="${hi}" type="button">均分 25,000</button>
        <span class="dim" style="font-size:9px">合计须为 100,000；三位数自动补两个 0；同分平分马点。</span>
      </div>
    </div>`;
  }

  function renderRecord(entry, tb) {
    const teams = SPL.tableTeamIds(entry, tb);
    if (teams.length !== 4) {
      return `<div class="admin-panel"><div class="admin-panel-head"><h2>${e(entry.label)} · TABLE ${tb.no}</h2><span class="chip draft">阵容待定</span></div><div class="admin-panel-body">
        <div class="empty-row">该桌的四支队伍尚未确定。请先完成上一阶段赛果，或导入已确定对阵的数据。</div>
      </div></div>`;
    }
    const existing = SPL.resultFor(entry.id, tb.no);
    const halves = Array.from({ length: halfCount(entry) }, (_, i) => {
      const h = existing && existing.halves ? existing.halves[i] : null;
      return halfBox(entry, tb, teams, i, h);
    }).join('');
    const done = existing && (existing.halves || []).length >= halfCount(entry);
    return `<div class="admin-panel">
      <div class="admin-panel-head">
        <h2>${e(entry.label)} · TABLE ${String(tb.no).padStart(2, '0')}</h2>
        <span class="chip ${done ? 'done' : 'draft'}">${done ? '已录入' : '未完成'}</span>
      </div>
      <div class="admin-panel-body">
        <div class="admin-fields" style="margin-bottom:12px">
          <div class="field"><label>比赛日</label><select id="day-select">${SPL.schedule.map(d => `<option value="${e(d.id)}" ${d.id === entry.id ? 'selected' : ''}>${e(d.label)} · ${e(d.date)} ${e(d.time)}${d.stage !== 'regular' ? ' · ' + e(stageLabel(d.stage)) : ''}</option>`).join('')}</select></div>
          <div class="field"><label>桌号</label><select id="table-select">${(entry.tables || []).map(t => `<option value="${t.no}" ${Number(t.no) === Number(tb.no) ? 'selected' : ''}>TABLE ${t.no}</option>`).join('')}</select></div>
        </div>
        <div class="dim" style="font-size:10px;margin-bottom:4px">${e(entry.date)} ${e(entry.time)} · ${e(entry.slot || '')} · ${e(SPL.meta.venue)} · ${halfCount(entry)} 个半庄</div>
        <div id="halves">${halves}</div>
        <div class="admin-actions">
          <button class="btn btn-primary" id="save-publish" type="button" ${state.publishing ? 'disabled' : ''}>${icon('upload')}${state.publishing ? '发布中…' : '保存并发布'}</button>
          <button class="btn btn-ghost" id="save-result" type="button">${icon('check')}仅保存本地</button>
          <button class="btn btn-ghost" id="next-table" type="button">下一桌 ${icon('arrow')}</button>
          <span class="spacer"></span>
          <span class="save-state" id="save-state">${state.dirty ? '有未保存修改' : '尚未修改'}</span>
        </div>
        <p class="dim" style="font-size:9px;margin-top:10px;line-height:1.8">「保存并发布」会直接提交 <code style="color:var(--gold)">data/league.js</code> 到 GitHub，并同步更新页面缓存版本；只需首次在右侧填写 Token。</p>
      </div>
    </div>`;
  }

  /* ---------- progress / side ---------- */
  function progressHtml() {
    const rows = [];
    SPL.schedule.forEach(entry => {
      (entry.tables || []).forEach(tb => {
        const r = SPL.resultFor(entry.id, tb.no);
        const done = r && (r.halves || []).length >= halfCount(entry);
        rows.push(`<div class="progress-row ${done ? 'done' : ''}"><i class="dot"></i><span>${e(entry.label.replace('比赛日', 'D'))} · T${tb.no}</span><b>${done ? 'OK' : '—'}</b></div>`);
      });
    });
    return rows.join('');
  }

  function sideHtml() {
    const done = SPL.schedule.reduce((a, entry) => a + (entry.tables || []).filter(tb => {
      const r = SPL.resultFor(entry.id, tb.no);
      return r && (r.halves || []).length >= halfCount(entry);
    }).length, 0);
    const total = SPL.schedule.reduce((a, entry) => a + (entry.tables || []).length, 0);
    return `<aside class="admin-side">
      <div class="side-panel">
        <h3>PROGRESS / 录入进度</h3>
        <div style="display:flex;align-items:baseline;gap:6px;margin-bottom:10px"><span class="num" style="font-size:34px;color:var(--gold)">${done}</span><span class="dim" style="font-size:10px">/ ${total} 桌</span></div>
        <div class="progress-list">${progressHtml()}</div>
      </div>
      <div class="side-panel">
        <h3>PUBLISH / 发布到线上</h3>
        <div class="publish-box">
          <div class="tiny dim">仓库：${e(PUBLISH.owner + '/' + PUBLISH.repo)} · ${e(PUBLISH.branch)}</div>
          <input id="gh-token" type="password" autocomplete="off" spellcheck="false" placeholder="${state.token ? '已设置，可重新输入替换' : 'GitHub Token（仅当前页面）'}"/>
          <button class="btn btn-sm btn-primary" id="publish-site" type="button" ${state.publishing ? 'disabled' : ''}>${icon('upload')}${state.publishing ? '发布中…' : '发布到 GitHub'}</button>
          <div class="tiny dim" style="line-height:1.75">Token 需要该仓库的 <b>Contents: Read and write</b> 权限。只保存在当前页面内存，刷新即失效；提交后 Pages 约 1 分钟自动部署。</div>
          ${state.commitUrl ? `<a class="publish-commit" href="${e(state.commitUrl)}" target="_blank" rel="noopener">查看本次提交 →</a>` : ''}
        </div>
      </div>
      <div class="side-panel">
        <h3>EXPORT / 导出</h3>
        <div class="export-btns">
          <button class="btn btn-sm btn-primary" id="export-league" type="button">${icon('download')}导出 league.js</button>
          <button class="btn btn-sm btn-ghost" id="export-json" type="button">${icon('download')}导出 JSON</button>
          <button class="btn btn-sm btn-ghost" id="preview-site" type="button">${icon('eye')}预览前台</button>
          <label class="btn btn-sm btn-ghost" style="cursor:pointer">${icon('upload')}导入数据<input class="file-input" id="import-file" type="file" accept=".js,.json,.txt"/></label>
          <button class="btn btn-sm btn-ghost" id="reset-draft" type="button" style="color:var(--red)">${icon('refresh')}清空本地草稿</button>
        </div>
      </div>
      <div class="side-panel">
        <h3>DATA / 当前数据</h3>
        <div class="tiny dim" style="line-height:2">
          <div>队伍：${SPL.teams.length} · 选手：${SPL.teams.reduce((a, t) => a + t.players.length, 0)}</div>
          <div>比赛日：${SPL.schedule.length} · 已完成：${done}</div>
          <div>赛果记录：${SPL.results.length}</div>
          <div>本地草稿：${SPL.draft.read() ? '已加载' : '无'}</div>
        </div>
      </div>
    </aside>`;
  }

  /* ---------- roster / settings ---------- */
  function renderRoster() {
    return `<div class="admin-panel"><div class="admin-panel-head"><h2>阵容与赛事设置</h2><span class="chip draft">编辑后请导出</span></div><div class="admin-panel-body">
      <div class="roster-editor">
        ${SPL.teams.map(t => `<div class="roster-team" data-team-id="${e(t.id)}" style="--tc:${e(t.color)}">
          <div class="roster-team-head"><img src="${e(t.logo)}" alt=""/><b>${e(t.id.toUpperCase())}</b><span class="dim tiny" style="margin-left:auto">${e(t.en)}</span></div>
          <div class="rf">
            <div><label>队名</label><input data-field="name" value="${e(t.name)}"/></div>
            <div><label>简称</label><input data-field="short" value="${e(t.short)}"/></div>
            <div><label>英文名</label><input data-field="en" value="${e(t.en)}"/></div>
            <div><label>主色</label><input data-field="color" value="${e(t.color)}"/></div>
          </div>
          <div class="players-edit">${t.players.map((p, i) => `<input data-player-index="${i}" value="${e(p.name)}" aria-label="${e(t.name)} 选手 ${i + 1}"/>`).join('')}</div>
        </div>`).join('')}
      </div>
      <div class="admin-fields" style="margin-top:16px">
        <div class="field"><label>赛期文案</label><input id="meta-dates" value="${e(SPL.meta.dates)}"/></div>
        <div class="field"><label>比赛场地</label><input id="meta-venue" value="${e(SPL.meta.venue)}"/></div>
        <div class="field"><label>开幕时间（ISO）</label><input id="meta-opening" value="${e(SPL.meta.opening)}"/></div>
        <div class="field"><label>决赛时间（ISO）</label><input id="meta-final" value="${e(SPL.meta.finalDate)}"/></div>
      </div>
      <div class="admin-actions"><button class="btn btn-primary" id="save-roster" type="button">${icon('check')}保存阵容与设置</button><span class="save-state" id="roster-state"></span></div>
    </div></div>`;
  }

  /* ---------- page ---------- */
  function render() {
    const entry = currentEntry();
    const tb = currentTable();
    const app = document.getElementById('app');
    const who = window.SPL_ADMIN && SPL_ADMIN.current ? SPL_ADMIN.current() : null;
    app.innerHTML = `<div class="admin-main"><div class="container wide">
      <div class="admin-head">
        <div><div class="eyebrow">SSPU SP.LEAGUE / SEASON 02</div><h1>RECORDER<span style="color:var(--gold)">.</span></h1><p>赛务组录分台。录入点数、自动计算 PT，保存后可直接发布到线上。</p></div>
        <div><div class="admin-account">${icon('users')}${who ? '已登录 · ' + e(who.name) : '管理员模式'}</div><div class="btn-row"><a class="btn btn-sm btn-ghost" href="index.html">${icon('home')}返回首页</a><a class="btn btn-sm btn-ghost" href="index.html?preview=1" target="_blank">${icon('eye')}预览前台</a><button class="btn btn-sm btn-ghost" data-admin-logout type="button">退出</button></div></div>
      </div>
      ${state.message ? `<div class="admin-warning" style="${state.bad ? 'border-color:rgba(229,72,77,.35);color:#ff9a9d;background:rgba(229,72,77,.06)' : ''}">${icon(state.bad ? 'alert' : 'info')}<span>${e(state.message)}</span></div>` : ''}
      <div class="admin-warning">${icon('alert')}<span>录入后可直接「保存并发布」到 GitHub，无需再导出文件；保存仍会先写入当前浏览器，发布失败不会丢数据。首次发布需在右侧填写一次 GitHub Token。</span></div>
      <div class="admin-tabs">
        <button class="admin-tab ${state.tab === 'record' ? 'is-active' : ''}" data-admin-tab="record">录分</button>
        <button class="admin-tab ${state.tab === 'roster' ? 'is-active' : ''}" data-admin-tab="roster">阵容与设置</button>
      </div>
      <div class="admin-grid">
        <div>${state.tab === 'roster' ? renderRoster() : (entry && tb ? renderRecord(entry, tb) : SPL.empty('没有比赛日', '请检查赛程数据。'))}</div>
        ${state.tab === 'roster' ? '<aside class="admin-side"><div class="side-panel"><h3>NOTE</h3><p class="tiny dim" style="line-height:2">修改队名、选手名后，请先保存，再导出 league.js。队徽与选手头像仍使用 assets 目录中的 SVG 文件；如需替换，按原文件名覆盖即可。</p></div></aside>' : sideHtml()}
      </div>
    </div></div>`;

    bindAdmin(entry, tb);
    updateAllPreviews();
  }

  function bindAdmin(entry, tb) {
    $$('[data-admin-tab]').forEach(btn => btn.addEventListener('click', () => { state.tab = btn.dataset.adminTab; state.message = ''; render(); }));
    const daySel = document.getElementById('day-select');
    if (daySel) daySel.addEventListener('change', () => {
      state.dayId = daySel.value;
      state.table = 1;
      state.message = '';
      render();
    });
    const tableSel = document.getElementById('table-select');
    if (tableSel) tableSel.addEventListener('change', () => { state.table = Number(tableSel.value); state.message = ''; render(); });

    $$('#halves input, #halves select').forEach(el => {
      el.addEventListener('input', () => { state.dirty = true; markDirty(); updateAllPreviews(); });
      el.addEventListener('change', () => { state.dirty = true; markDirty(); updateAllPreviews(); });
    });
    $$('[data-score]').forEach(inp => {
      const normalize = () => {
        const v = normalizeScore(inp.value);
        if (v !== inp.value) {
          inp.value = v;
          state.dirty = true;
          markDirty();
        }
        updateAllPreviews();
      };
      inp.addEventListener('blur', normalize);
      inp.addEventListener('change', normalize);
      inp.addEventListener('keydown', ev => { if (ev.key === 'Enter') { ev.preventDefault(); inp.blur(); } });
    });
    $$('[data-fill]').forEach(btn => btn.addEventListener('click', () => {
      const box = btn.closest('.half-box');
      box.querySelectorAll('[data-score]').forEach(inp => { inp.value = 25000; });
      state.dirty = true; markDirty(); updateAllPreviews();
    }));
    const save = document.getElementById('save-result');
    if (save) save.addEventListener('click', () => saveResult(entry, tb));
    const savePublish = document.getElementById('save-publish');
    if (savePublish) savePublish.addEventListener('click', () => {
      const tokenInput = document.getElementById('gh-token');
      if (tokenInput && tokenInput.value.trim()) state.token = cleanToken(tokenInput.value);
      saveResult(entry, tb, true);
    });
    const publish = document.getElementById('publish-site');
    if (publish) publish.addEventListener('click', () => {
      const tokenInput = document.getElementById('gh-token');
      if (tokenInput && tokenInput.value.trim()) state.token = cleanToken(tokenInput.value);
      if (!state.token) { setMessage('请先在右侧填写 GitHub Token。', true); render(); return; }
      if (state.dirty) saveResult(entry, tb, true);
      else publishData();
    });
    const next = document.getElementById('next-table');
    if (next) next.addEventListener('click', () => {
      const all = [];
      SPL.schedule.forEach(d => (d.tables || []).forEach(t => all.push({ dayId: d.id, table: t.no })));
      const idx = all.findIndex(x => x.dayId === state.dayId && Number(x.table) === Number(state.table));
      const nx = all[(idx + 1) % all.length];
      state.dayId = nx.dayId; state.table = nx.table; state.message = ''; render();
    });

    const exp = document.getElementById('export-league');
    if (exp) exp.addEventListener('click', () => {
      data = SPL.cleanData(); SPL.draft.write(data);
      SPL.download('league.js', SPL.exportData(data));
      setMessage('已导出 league.js。请用它替换 data/league.js。'); render();
    });
    const expJson = document.getElementById('export-json');
    if (expJson) expJson.addEventListener('click', () => {
      data = SPL.cleanData(); SPL.draft.write(data);
      SPL.download('league.json', JSON.stringify(data, null, 2), 'application/json;charset=utf-8');
      setMessage('已导出 league.json。'); render();
    });
    const preview = document.getElementById('preview-site');
    if (preview) preview.addEventListener('click', () => { saveDraft(true); window.open('index.html?preview=1', '_blank'); });
    const reset = document.getElementById('reset-draft');
    if (reset) reset.addEventListener('click', () => {
      if (!confirm('确定清空本地草稿？此操作不可撤销，但已导出的 league.js 不会受影响。')) return;
      SPL.draft.clear(); location.reload();
    });
    const imp = document.getElementById('import-file');
    if (imp) imp.addEventListener('change', () => {
      const f = imp.files && imp.files[0];
      if (!f) return;
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const obj = SPL.parseData(reader.result);
          data = SPL.adopt(obj);
          SPL.draft.write(SPL.cleanData());
          setMessage('已导入 ' + f.name + '，并写入本地草稿。');
          render();
        } catch (err) { setMessage('导入失败：' + err.message, true); render(); }
      };
      reader.readAsText(f, 'utf-8');
    });

    const saveRoster = document.getElementById('save-roster');
    if (saveRoster) saveRoster.addEventListener('click', saveRosterAndMeta);
  }

  function markDirty() {
    const el = document.getElementById('save-state');
    if (el) { el.textContent = '有未保存修改'; el.className = 'save-state bad'; }
  }

  function readHalf(box) {
    return {
      seats: $$('.entry-row', box).map(row => {
        const raw = row.querySelector('[data-score]').value;
        const clean = normalizeScore(raw);
        return {
          teamId: row.dataset.team,
          playerId: row.querySelector('[data-player]').value,
          score: clean === '' ? null : Number(clean)
        };
      })
    };
  }

  function updateAllPreviews() {
    $$('.half-box').forEach(box => {
      const half = readHalf(box);
      const pts = SPL.halfPts(half);
      const rows = $$('.entry-row', box);
      rows.forEach(row => {
        const cell = row.querySelector('[data-pt]');
        if (!cell) return;
        const hit = pts.find(x => x.seat.teamId === row.dataset.team);
        if (hit) {
          cell.textContent = SPL.fmtPt(hit.pt);
          cell.className = 'pt-preview ' + SPL.ptClass(hit.pt);
        } else { cell.textContent = '—'; cell.className = 'pt-preview dim'; }
      });
      const sum = half.seats.reduce((a, s) => a + (Number.isFinite(s.score) ? s.score : 0), 0);
      const sumEl = box.querySelector('[data-sum]');
      if (sumEl) {
        sumEl.textContent = `合计 ${sum.toLocaleString('zh-CN')} / 100,000`;
        sumEl.className = 'sum ' + (sum === 100000 ? 'ok' : 'bad');
      }
    });
  }

  function saveResult(entry, tb, publishAfter) {
    const teams = SPL.tableTeamIds(entry, tb);
    if (teams.length !== 4) { setMessage('该桌阵容尚未确定，无法保存。', true); render(); return; }
    $$('[data-score]').forEach(inp => { inp.value = normalizeScore(inp.value); });
    const boxes = $$('.half-box');
    const halves = [];
    for (const box of boxes) {
      const half = readHalf(box);
      if (half.seats.some(s => !s.playerId)) { setMessage('每个座位都必须选择出场选手。', true); render(); return; }
      if (half.seats.some(s => !Number.isFinite(s.score))) { setMessage('请填写每个座位的有效点数。', true); render(); return; }
      const sum = half.seats.reduce((a, s) => a + s.score, 0);
      if (sum !== 100000) { setMessage(`第 ${Number(box.dataset.half) + 1} 半庄点数合计为 ${sum.toLocaleString('zh-CN')}，必须为 100,000。`, true); render(); return; }
      halves.push(half);
    }
    const r = { id: resultKey(entry.id, tb.no), dayId: entry.id, stage: entry.stage, table: Number(tb.no), halves };
    const list = SPL.results.filter(x => !(x.dayId === entry.id && Number(x.table) === Number(tb.no)));
    list.push(r);
    SPL.results = list;
    data = SPL.cleanData();
    SPL.draft.write(data);
    state.dirty = false;
    setMessage(publishAfter
      ? `已保存 ${entry.label} · TABLE ${tb.no}，正在发布到 GitHub…`
      : `已保存 ${entry.label} · TABLE ${tb.no}，共 ${halves.length} 个半庄。`);
    render();
    if (publishAfter) publishData();
  }

  function saveRosterAndMeta() {
    const edits = [];
    $$('.roster-team').forEach(box => {
      const id = box.dataset.teamId;
      const t = SPL.teamMap[id];
      if (!t) return;
      $$('[data-field]', box).forEach(inp => { t[inp.dataset.field] = inp.value.trim(); });
      $$('[data-player-index]', box).forEach(inp => {
        const i = Number(inp.dataset.playerIndex);
        if (t.players[i]) t.players[i].name = inp.value.trim();
      });
      edits.push(t);
    });
    const dates = document.getElementById('meta-dates');
    const venue = document.getElementById('meta-venue');
    const opening = document.getElementById('meta-opening');
    const finalDate = document.getElementById('meta-final');
    if (dates) SPL.meta.dates = dates.value.trim();
    if (venue) SPL.meta.venue = venue.value.trim();
    if (opening) SPL.meta.opening = opening.value.trim();
    if (finalDate) SPL.meta.finalDate = finalDate.value.trim();
    data = SPL.cleanData();
    SPL.draft.write(data);
    state.message = '阵容与赛事设置已保存到本地草稿。可直接发布到线上。';
    render();
  }

  function init() {
    const saved = SPL.draft.read();
    if (saved && saved.teams) {
      try { data = SPL.adopt(saved); } catch (err) { data = SPL.adopt(SPL.cleanData()); }
    } else {
      data = SPL.adopt(SPL.cleanData());
    }
    const first = firstIncomplete();
    state.dayId = first.dayId;
    state.table = first.table;
    render();
    window.addEventListener('beforeunload', ev => {
      if (state.dirty) { ev.preventDefault(); ev.returnValue = ''; }
    });
  }

  SPL.pages.admin = init;
})();
