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

  const state = { dayId: null, table: null, tab: 'record', message: '', dirty: false };
  let data = null;

  const stageLabel = s => SPL.stageName(s);
  const halfCount = entry => entry.stage === 'regular'
    ? (entry.halves || SPL.meta.halvesPerDay || 2)
    : (entry.halves || (entry.stage === 'semifinal' ? (SPL.meta.semifinalHalves || 16) : (SPL.meta.finalHalves || 12)));
  const resultKey = (dayId, table) => `${dayId}-t${table}`;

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
    if (!silent) { state.message = '已保存到浏览器本地草稿。导出 league.js 后才会更新公开站点。'; state.dirty = false; }
    render();
  }

  function setMessage(msg, bad) {
    state.message = msg;
    state.bad = !!bad;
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
        <input class="score" data-score type="number" inputmode="numeric" step="100" min="-100000" max="100000" placeholder="点数" value="${seat && Number.isFinite(Number(seat.score)) ? Number(seat.score) : ''}" aria-label="${e(t.name)} 点数"/>
        <span class="pt-preview dim" data-pt>—</span>
      </div>`;
    }).join('');
    return `<div class="half-box" data-half="${hi}">
      <div class="half-box-head"><span>HALF ${hi + 1} / 第 ${hi + 1} 半庄</span><span class="sum" data-sum>合计 0 / 100,000</span></div>
      ${rows}
      <div style="padding:8px 10px;display:flex;gap:8px;align-items:center;border-top:1px solid var(--line-soft)">
        <button class="btn btn-sm btn-ghost" data-fill="${hi}" type="button">均分 25,000</button>
        <span class="dim" style="font-size:9px">点数合计必须为 100,000；同分自动平分马点。</span>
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
          <button class="btn btn-primary" id="save-result" type="button">${icon('check')}保存本桌</button>
          <button class="btn btn-ghost" id="next-table" type="button">下一桌 ${icon('arrow')}</button>
          <span class="spacer"></span>
          <span class="save-state" id="save-state">${state.dirty ? '有未保存修改' : '尚未修改'}</span>
        </div>
        <p class="dim" style="font-size:9px;margin-top:10px;line-height:1.8">保存只写入当前浏览器的 localStorage；公开站点需要导出 <code style="color:var(--gold)">league.js</code> 并替换 <code style="color:var(--gold)">data/league.js</code>。</p>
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
        <div><div class="eyebrow">SSPU SP.LEAGUE / SEASON 02</div><h1>RECORDER<span style="color:var(--gold)">.</span></h1><p>赛务组本地录分台。录入点数、自动计算 PT、导出正式数据文件；所有修改先保存在浏览器本地。</p></div>
        <div><div class="admin-account">${icon('users')}${who ? '已登录 · ' + e(who.name) : '管理员模式'}</div><div class="btn-row"><a class="btn btn-sm btn-ghost" href="index.html">${icon('home')}返回首页</a><a class="btn btn-sm btn-ghost" href="index.html?preview=1" target="_blank">${icon('eye')}预览前台</a><button class="btn btn-sm btn-ghost" data-admin-logout type="button">退出</button></div></div>
      </div>
      ${state.message ? `<div class="admin-warning" style="${state.bad ? 'border-color:rgba(229,72,77,.35);color:#ff9a9d;background:rgba(229,72,77,.06)' : ''}">${icon(state.bad ? 'alert' : 'info')}<span>${e(state.message)}</span></div>` : ''}
      <div class="admin-warning">${icon('alert')}<span>本工具不会把成绩上传到公网；所有修改先保存在当前浏览器。完成录入后，请点击「导出 league.js」，用导出的文件替换站点 <b>data/league.js</b>，公开页面才会更新。</span></div>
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
    $$('[data-fill]').forEach(btn => btn.addEventListener('click', () => {
      const box = btn.closest('.half-box');
      box.querySelectorAll('[data-score]').forEach(inp => { inp.value = 25000; });
      state.dirty = true; markDirty(); updateAllPreviews();
    }));
    const save = document.getElementById('save-result');
    if (save) save.addEventListener('click', () => saveResult(entry, tb));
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
        return {
          teamId: row.dataset.team,
          playerId: row.querySelector('[data-player]').value,
          score: raw === '' ? null : Number(raw)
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

  function saveResult(entry, tb) {
    const teams = SPL.tableTeamIds(entry, tb);
    if (teams.length !== 4) { setMessage('该桌阵容尚未确定，无法保存。', true); render(); return; }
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
    setMessage(`已保存 ${entry.label} · TABLE ${tb.no}，共 ${halves.length} 个半庄。请记得导出 league.js。`);
    render();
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
    state.message = '阵容与赛事设置已保存到本地草稿。导出 league.js 后生效。';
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
