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

  const state = {
    dayId: null, table: null, tab: 'record', message: '', dirty: false, token: '', publishing: false,
    draftRevision: null, draftConflict: false, draftProblem: ''
  };
  let data = null;
  const recordFormDrafts = new Map();
  let rosterFormDraft = null;
  let rosterFormDirty = false;
  let renderedView = null;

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

  function importCounts(data) {
    return {
      teams: data.teams.length,
      players: data.teams.reduce((total, team) => total + team.players.length, 0),
      days: data.schedule.length,
      tables: data.schedule.reduce((total, day) => total + day.tables.length, 0),
      results: data.results.length
    };
  }

  function importDiff(beforeItems, afterItems, keyFor) {
    const before = new Map(beforeItems.map(item => [keyFor(item), item]));
    const after = new Map(afterItems.map(item => [keyFor(item), item]));
    let added = 0, removed = 0, changed = 0;
    after.forEach((item, key) => {
      if (!before.has(key)) added += 1;
      else if (JSON.stringify(before.get(key)) !== JSON.stringify(item)) changed += 1;
    });
    before.forEach((item, key) => { if (!after.has(key)) removed += 1; });
    return { added, removed, changed };
  }

  function importPreviewText(beforeData, afterData, pendingForms) {
    const before = importCounts(beforeData);
    const after = importCounts(afterData);
    const beforePlayers = beforeData.teams.reduce((all, team) =>
      all.concat(team.players.map(player => Object.assign({ teamId: team.id }, player))), []);
    const afterPlayers = afterData.teams.reduce((all, team) =>
      all.concat(team.players.map(player => Object.assign({ teamId: team.id }, player))), []);
    const beforeTables = beforeData.schedule.reduce((all, day) =>
      all.concat(day.tables.map(table => Object.assign({ dayId: day.id }, table))), []);
    const afterTables = afterData.schedule.reduce((all, day) =>
      all.concat(day.tables.map(table => Object.assign({ dayId: day.id }, table))), []);
    const diffs = {
      teams: importDiff(beforeData.teams, afterData.teams, item => item.id),
      players: importDiff(beforePlayers, afterPlayers, item => item.id),
      days: importDiff(beforeData.schedule, afterData.schedule, item => item.id),
      tables: importDiff(beforeTables, afterTables, item => `${item.dayId}::${item.no}`),
      results: importDiff(beforeData.results, afterData.results, item => `${item.dayId || item.day}::${item.table}`)
    };
    const labels = [
      ['teams', '队伍'],
      ['players', '选手'],
      ['days', '比赛日'],
      ['tables', '桌次'],
      ['results', '赛果']
    ];
    const changes = labels.map(([key, label]) => {
      const diff = diffs[key];
      return `${label} ${before[key]} → ${after[key]}（新增 ${diff.added}、移除 ${diff.removed}、变更 ${diff.changed}）`;
    }).join('\n');
    const warning = pendingForms
      ? `\n当前有 ${pendingForms} 桌未保存录分；若导入改变相应数据基底，其快照将按 C1 规则失效。`
      : '';
    return `导入预检通过。确认后将整批替换当前赛事数据，并保存为未验证来源草稿。\n\n${changes}${warning}\n\n继续导入？`;
  }

  // Keep the existing three-digit shorthand without rewriting malformed input.
  function normalizeScore(raw) {
    const rawValue = String(raw == null ? '' : raw);
    const value = rawValue.trim();
    if (!value) return { valid: false, empty: true, raw: rawValue, error: '请输入点数。' };
    if (!/^-?\d+$/.test(value)) {
      return { valid: false, raw: rawValue, error: '点数必须是整数，只能包含数字和可选的开头负号。' };
    }

    const negative = value[0] === '-';
    let digits = negative ? value.slice(1) : value;
    if (digits.length === 3) digits += '00';
    const normalized = (negative ? '-' : '') + digits;
    const score = Number(normalized);
    if (!Number.isFinite(score) || !Number.isInteger(score)) {
      return { valid: false, raw: rawValue, error: '点数必须是可表示的有限整数。' };
    }
    return { valid: true, raw: rawValue, normalized, score };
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

  function recordFormKey(dayId, table) {
    return `${dayId}::${table}`;
  }

  function recordBaseSignature(dayId, tableNo) {
    const entry = SPL.schedule.find(item => item.id === dayId);
    const table = entry && (entry.tables || []).find(item => Number(item.no) === Number(tableNo));
    if (!entry || !table) return null;
    const teamIds = SPL.tableTeamIds(entry, table);
    const rosters = teamIds.map(teamId => {
      const team = SPL.teamMap[teamId];
      return [teamId, team ? team.players.map(player => [player.id, player.teamId]) : null];
    });
    return JSON.stringify({
      dayId,
      table: Number(table.no),
      stage: entry.stage,
      halfCount: halfCount(entry),
      teamIds,
      rosters,
      result: SPL.resultFor(dayId, table.no)
    });
  }

  function reconcileRecordFormDrafts() {
    recordFormDrafts.forEach((form, key) => {
      if (!form.dirty || recordBaseSignature(form.dayId, form.table) !== form.baseSignature) {
        recordFormDrafts.delete(key);
      }
    });
  }

  function captureRenderedInputs(markChanged) {
    if (!renderedView) return;
    if (renderedView.tab === 'record') {
      const boxes = $$('.half-box');
      if (boxes.length) {
        const key = recordFormKey(renderedView.dayId, renderedView.table);
        const existing = recordFormDrafts.get(key);
        if (!markChanged && (!existing || !existing.dirty)) return;
        recordFormDrafts.set(key, {
          dayId: renderedView.dayId,
          table: renderedView.table,
          baseSignature: existing ? existing.baseSignature : recordBaseSignature(renderedView.dayId, renderedView.table),
          editRevision: markChanged ? (existing ? existing.editRevision + 1 : 1) : existing.editRevision,
          dirty: true,
          halves: boxes.map(box => $$('.entry-row', box).map(row => ({
            playerId: row.querySelector('[data-player]').value,
            score: row.querySelector('[data-score]').value
          })))
        });
      }
    } else if (renderedView.tab === 'roster') {
      const teams = {};
      $$('.roster-team').forEach(box => {
        const team = { fields: {}, players: {} };
        $$('[data-field]', box).forEach(input => { team.fields[input.dataset.field] = input.value; });
        $$('[data-player-index]', box).forEach(input => { team.players[input.dataset.playerIndex] = input.value; });
        teams[box.dataset.teamId] = team;
      });
      const meta = {};
      ['meta-dates', 'meta-venue', 'meta-opening', 'meta-final'].forEach(id => {
        const input = document.getElementById(id);
        if (input) meta[id] = input.value;
      });
      rosterFormDraft = { teams, meta };
      if (markChanged) rosterFormDirty = true;
    }
    if (markChanged) {
      state.dirty = true;
      markDirty();
    }
  }

  function hasPendingFormChanges() {
    return rosterFormDirty || Array.from(recordFormDrafts.values()).some(form => form.dirty);
  }

  function restoreRenderedInputs() {
    if (state.tab === 'record') {
      const entry = currentEntry();
      const table = currentTable();
      if (!entry || !table) return;
      const key = recordFormKey(entry.id, table.no);
      const form = recordFormDrafts.get(key);
      if (!form) return;
      if (!form.dirty || recordBaseSignature(entry.id, table.no) !== form.baseSignature) {
        recordFormDrafts.delete(key);
        return;
      }
      const boxes = $$('.half-box');
      form.halves.forEach((seats, halfIndex) => {
        const rows = boxes[halfIndex] ? $$('.entry-row', boxes[halfIndex]) : [];
        seats.forEach((seat, seatIndex) => {
          const row = rows[seatIndex];
          if (!row) return;
          const player = row.querySelector('[data-player]');
          if (Array.from(player.options).some(option => option.value === seat.playerId)) player.value = seat.playerId;
          row.querySelector('[data-score]').value = seat.score;
        });
      });
    } else if (state.tab === 'roster' && rosterFormDraft) {
      Object.keys(rosterFormDraft.teams).forEach(teamId => {
        const box = $$('.roster-team').find(item => item.dataset.teamId === teamId);
        if (!box) return;
        const team = rosterFormDraft.teams[teamId];
        $$('[data-field]', box).forEach(input => {
          if (Object.prototype.hasOwnProperty.call(team.fields, input.dataset.field)) {
            input.value = team.fields[input.dataset.field];
          }
        });
        $$('[data-player-index]', box).forEach(input => {
          if (Object.prototype.hasOwnProperty.call(team.players, input.dataset.playerIndex)) {
            input.value = team.players[input.dataset.playerIndex];
          }
        });
      });
      Object.keys(rosterFormDraft.meta).forEach(id => {
        const input = document.getElementById(id);
        if (input) input.value = rosterFormDraft.meta[id];
      });
    }
  }

  async function saveDraft(silent, deferRender, dataOverride) {
    data = dataOverride || SPL.cleanData();
    state.dirty = true;
    const result = await SPL.draft.save(data, state.draftRevision);
    if (result.status === 'saved') {
      state.draftRevision = result.record.revision;
      state.dirty = hasPendingFormChanges();
      state.draftConflict = false;
      state.draftProblem = '';
      if (!silent) setMessage(state.dirty
        ? '赛事数据已保存到本地草稿；仍有未保存的表单输入留在当前页面。'
        : '已保存到浏览器本地草稿。', false);
    } else {
      state.dirty = true;
      if (result.status === 'conflict') {
        state.draftConflict = true;
        state.draftProblem = 'conflict';
        state.draftRevision = result.current ? result.current.revision : null;
        state.dirty = hasPendingFormChanges();
        setMessage(`草稿已在其他标签页更新；本次内容已保存在冲突副本 ${result.conflictId}，主草稿未覆盖。请先比较/恢复，或导出当前内容。`, true);
      } else {
        state.draftProblem = result.status;
        if (result.raw) state.draftRaw = result.raw;
        const messages = {
          'lock-unavailable': '当前浏览器不支持跨标签安全保存；内容仍在本页内存中，请导出备份。',
          'lock-busy': '草稿正被其他标签页保存；本页内容仍保留，请稍后重试或导出备份。',
          'lock-error': '无法确认草稿锁状态；为避免覆盖，未写入共享草稿。内容仍在本页，请导出备份。',
          'corrupt': '现有草稿损坏或格式未知，未覆盖原稿。请先下载原始备份。',
          'unavailable': '无法读取浏览器草稿存储；内容仍在本页，请导出备份。',
          'storage-error': '浏览器存储写入失败；内容仍在本页，未报告为已保存，请导出备份。',
          'uncertain': '无法确认写入结果；未更新本页版本号。请先重新读取或导出备份。',
          'conflict-copy-error': '发现其他标签页的更新，但冲突副本写入失败；本页内容仍在内存中，请立即导出。',
          'conflict-copy-collision': '冲突副本 ID 多次冲突，未覆盖任何副本；本页内容仍在内存中，请导出备份。'
        };
        setMessage(messages[result.status] || '草稿未能安全保存；本页内容仍在内存中，请导出备份。', true);
      }
    }
    if (!deferRender) render();
    return result.status === 'saved';
  }

  function setMessage(msg, bad) {
    state.message = msg;
    state.bad = !!bad;
  }

  function publishBlockReason() {
    if (SPL.isDemo || SPL.dataOrigin === 'demo') return '演示数据不能发布。';
    if (SPL.isPreview) return '预览模式不能发布，请返回录分台正常页面。';
    if (SPL.dataOrigin !== 'canonical') return '数据来源不是已验证的正式数据；导入数据或来源未知的数据只能本地预览、编辑和导出。';
    if (!SPL.baseReleaseId) return '尚无经过批准的正式数据基底，发布保持关闭。';
    if (state.draftConflict) return '草稿存在跨标签页冲突；请先解决冲突后再发布。';
    if (!SPL.meta || typeof SPL.meta !== 'object' || Array.isArray(SPL.meta)) return '赛事元数据缺失或格式无效。';
    if (SPL.meta.draft !== false) return '赛事数据未明确标记为非草稿（meta.draft 必须为 false）。';
    if (SPL.meta.placeholder !== false) return '赛事数据未明确标记为非占位数据（meta.placeholder 必须为 false）。';
    if (!SPL.data || !Array.isArray(SPL.teams) || SPL.teams.length === 0 ||
        !Array.isArray(SPL.schedule) || !Array.isArray(SPL.results) || !Array.isArray(SPL.penalties)) {
      return '赛事数据结构不完整，无法安全发布。';
    }
    const teamIds = new Set();
    const playerIds = new Set();
    for (const team of SPL.teams) {
      if (!team || typeof team.id !== 'string' || !team.id.trim() ||
          !Array.isArray(team.players) || teamIds.has(team.id)) {
        return '队伍或选手数据结构无效，无法安全发布。';
      }
      teamIds.add(team.id);
      for (const player of team.players) {
        if (!player || typeof player.id !== 'string' || !player.id.trim() || playerIds.has(player.id)) {
          return '选手数据结构无效或存在重复 ID，无法安全发布。';
        }
        playerIds.add(player.id);
      }
    }
    for (const entry of SPL.schedule) {
      if (!entry || typeof entry.id !== 'string' || !entry.id.trim() || !Array.isArray(entry.tables)) {
        return '赛程数据结构无效，无法安全发布。';
      }
    }
    return '';
  }

  function rejectPublish(reason) {
    setMessage('已阻止发布：' + reason, true);
    const status = document.getElementById('admin-status');
    if (status) {
      status.setAttribute('role', 'alert');
      status.style.display = '';
      status.style.borderColor = 'rgba(229,72,77,.35)';
      status.style.color = '#ff9a9d';
      status.style.background = 'rgba(229,72,77,.06)';
      status.innerHTML = `${icon('alert')}<span>${e(state.message)}</span>`;
    }
    return false;
  }

  function canPublish() {
    const reason = publishBlockReason();
    return reason ? rejectPublish(reason) : true;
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
    if (!canPublish()) return;
    if (state.dirty) {
      setMessage('当前有未保存内容；保存成功前不能发布。', true);
      render();
      return;
    }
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
    if (teams.some(id => typeof id !== 'string' || !id.trim() || !SPL.teamMap[id])) {
      return `<div class="admin-panel"><div class="admin-panel-head"><h2>${e(entry.label)} · TABLE ${tb.no}</h2><span class="chip draft">阵容无效</span></div><div class="admin-panel-body">
        <div class="empty-row">该桌包含无效队伍 ID，暂不能录分；请先修正赛程阵容数据。</div>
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

  function conflictPanelHtml() {
    const listed = SPL.draft.listConflicts();
    if (listed.status !== 'ok') return '<p class="tiny dim">无法读取冲突副本列表。</p>';
    if (!listed.copies.length) return '<p class="tiny dim">没有冲突副本。</p>';
    return listed.copies.map(copy => `<div class="tiny" style="padding:8px 0;border-top:1px solid var(--line-soft)">
      <div>冲突副本 · ${e(copy.savedAt || '时间未知')}</div>
      <div class="btn-row" style="margin-top:6px">
        <button class="btn btn-sm btn-ghost" type="button" data-conflict-view="${e(copy.id)}">查看</button>
        <button class="btn btn-sm btn-ghost" type="button" data-conflict-export="${e(copy.id)}">导出</button>
        <button class="btn btn-sm btn-ghost" type="button" data-conflict-restore="${e(copy.id)}">恢复到编辑器</button>
        <button class="btn btn-sm btn-ghost" type="button" data-conflict-remove="${e(copy.id)}">删除副本</button>
      </div>
    </div>`).join('');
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
          <div>本地草稿：${state.draftProblem.indexOf('corrupt') >= 0 ? '损坏，原文已保留' : state.draftRevision ? '已加载' : '无 v3 草稿'}</div>
          <div>数据来源：${e(SPL.dataOrigin)}${SPL.baseReleaseId ? ' · 基底 ' + e(SPL.baseReleaseId.slice(0, 12)) : ''}</div>
        </div>
        <div class="btn-row" style="margin-top:8px">
          <button class="btn btn-sm btn-ghost" id="export-current-draft" type="button">导出当前内存数据</button>
          <button class="btn btn-sm btn-ghost" id="load-latest-draft" type="button" style="${state.draftConflict && !state.dirty ? '' : 'display:none'}">加载最新草稿</button>
        </div>
      </div>
      <div class="side-panel">
        <h3>DRAFT CONFLICTS / 冲突副本</h3>
        ${conflictPanelHtml()}
        ${state.draftRaw ? '<button class="btn btn-sm btn-ghost" id="export-corrupt-draft" type="button">下载损坏草稿原文</button>' : ''}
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
      <div class="admin-actions"><button class="btn btn-primary" id="save-roster" type="button">${icon('check')}保存阵容与设置</button><span class="save-state ${rosterFormDirty ? 'bad' : ''}" id="roster-state">${rosterFormDirty ? '有未保存修改' : ''}</span></div>
    </div></div>`;
  }

  /* ---------- page ---------- */
  function render() {
    captureRenderedInputs(false);
    const entry = currentEntry();
    const tb = currentTable();
    const app = document.getElementById('app');
    const who = window.SPL_ADMIN && SPL_ADMIN.current ? SPL_ADMIN.current() : null;
    app.innerHTML = `<div class="admin-main"><div class="container wide">
      <div class="admin-head">
        <div><div class="eyebrow">SSPU SP.LEAGUE / SEASON 02</div><h1>RECORDER<span style="color:var(--gold)">.</span></h1><p>赛务组录分台。录入点数、自动计算 PT，保存后可直接发布到线上。</p></div>
        <div><div class="admin-account">${icon('users')}${who ? '已登录 · ' + e(who.name) : '管理员模式'}</div><div class="btn-row"><a class="btn btn-sm btn-ghost" href="index.html">${icon('home')}返回首页</a><a class="btn btn-sm btn-ghost" href="index.html?preview=1" target="_blank">${icon('eye')}预览前台</a><button class="btn btn-sm btn-ghost" data-admin-logout type="button">退出</button></div></div>
      </div>
      <div id="admin-status" class="admin-warning" role="${state.bad ? 'alert' : 'status'}" style="${state.message ? (state.bad ? 'border-color:rgba(229,72,77,.35);color:#ff9a9d;background:rgba(229,72,77,.06)' : '') : 'display:none'}">${state.message ? `${icon(state.bad ? 'alert' : 'info')}<span>${e(state.message)}</span>` : ''}</div>
      <div class="admin-warning">${icon('alert')}<span>录入后可直接「保存并发布」到 GitHub，无需再导出文件；保存仍会先写入当前浏览器，发布失败不会丢数据。首次发布需在右侧填写一次 GitHub Token。</span></div>
      <dialog id="draft-conflict-dialog" style="max-width:min(900px,94vw);max-height:85vh;padding:18px;background:var(--panel);color:var(--text);border:1px solid var(--line);border-radius:12px">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:12px"><strong>冲突副本内容</strong><button class="btn btn-sm btn-ghost" type="button" data-conflict-close>关闭</button></div>
        <pre id="draft-conflict-content" style="max-height:70vh;overflow:auto;white-space:pre-wrap;word-break:break-word;font-size:11px"></pre>
      </dialog>
      <div class="admin-tabs">
        <button class="admin-tab ${state.tab === 'record' ? 'is-active' : ''}" data-admin-tab="record">录分</button>
        <button class="admin-tab ${state.tab === 'roster' ? 'is-active' : ''}" data-admin-tab="roster">阵容与设置</button>
      </div>
      <div class="admin-grid">
        <div>${state.tab === 'roster' ? renderRoster() : (entry && tb ? renderRecord(entry, tb) : SPL.empty('没有比赛日', '请检查赛程数据。'))}</div>
        ${state.tab === 'roster' ? '<aside class="admin-side"><div class="side-panel"><h3>NOTE</h3><p class="tiny dim" style="line-height:2">修改队名、选手名后，请先保存，再导出 league.js。队徽与选手头像仍使用 assets 目录中的 SVG 文件；如需替换，按原文件名覆盖即可。</p></div></aside>' : sideHtml()}
      </div>
    </div></div>`;

    renderedView = { tab: state.tab, dayId: state.dayId, table: state.table };
    restoreRenderedInputs();
    bindAdmin(entry, tb);
    updateAllPreviews();
  }

  function bindAdmin(entry, tb) {
    $$('[data-admin-tab]').forEach(btn => btn.addEventListener('click', () => {
      state.tab = btn.dataset.adminTab;
      state.message = '';
      render();
    }));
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
      el.addEventListener('input', () => { captureRenderedInputs(true); updateAllPreviews(); });
      el.addEventListener('change', () => { captureRenderedInputs(true); updateAllPreviews(); });
    });
    $$('[data-score]').forEach(inp => {
      inp.addEventListener('keydown', ev => { if (ev.key === 'Enter') { ev.preventDefault(); inp.blur(); } });
    });
    $$('[data-fill]').forEach(btn => btn.addEventListener('click', () => {
      const box = btn.closest('.half-box');
      box.querySelectorAll('[data-score]').forEach(inp => { inp.value = 25000; });
      captureRenderedInputs(true);
      updateAllPreviews();
    }));
    $$('.roster-team [data-field], .roster-team [data-player-index], #meta-dates, #meta-venue, #meta-opening, #meta-final').forEach(el => {
      el.addEventListener('input', () => captureRenderedInputs(true));
      el.addEventListener('change', () => captureRenderedInputs(true));
    });
    const save = document.getElementById('save-result');
    if (save) save.addEventListener('click', () => saveResult(entry, tb));
    const savePublish = document.getElementById('save-publish');
    if (savePublish) savePublish.addEventListener('click', () => {
      if (!canPublish()) return;
      const tokenInput = document.getElementById('gh-token');
      if (tokenInput && tokenInput.value.trim()) state.token = cleanToken(tokenInput.value);
      saveResult(entry, tb, true);
    });
    const publish = document.getElementById('publish-site');
    if (publish) publish.addEventListener('click', () => {
      if (!canPublish()) return;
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
      data = SPL.cleanData();
      SPL.download('league.js', SPL.exportData(data));
      setMessage('已导出 league.js。请用它替换 data/league.js。'); render();
    });
    const expJson = document.getElementById('export-json');
    if (expJson) expJson.addEventListener('click', () => {
      data = SPL.cleanData();
      SPL.download('league.json', JSON.stringify(data, null, 2), 'application/json;charset=utf-8');
      setMessage('已导出 league.json。'); render();
    });
    const preview = document.getElementById('preview-site');
    if (preview) preview.addEventListener('click', async () => {
      if (await saveDraft(true)) window.open('index.html?preview=1', '_blank');
    });
    const reset = document.getElementById('reset-draft');
    if (reset) reset.addEventListener('click', async () => {
      if (!confirm('确定清空当前版本的本地草稿？旧版草稿和冲突副本会保留。此操作不可撤销。')) return;
      const result = await SPL.draft.clear(state.draftRevision);
      if (result.status === 'cleared') {
        state.draftRevision = null;
        state.draftConflict = false;
        state.dirty = false;
        state.draftProblem = '';
        setMessage('当前 v3 草稿已清空；旧版草稿和冲突副本仍保留。', false);
        render();
      } else {
        state.draftConflict = result.status === 'conflict';
        setMessage(result.status === 'conflict'
          ? '草稿已被其他标签页更新，未清空。请先解决冲突。'
          : '未能安全清空草稿；原草稿仍保留。', true);
        render();
      }
    });
    const imp = document.getElementById('import-file');
    if (imp) imp.addEventListener('change', () => {
      const f = imp.files && imp.files[0];
      if (!f) return;
      const reader = new FileReader();
      reader.onload = () => {
        let prepared;
        try {
          prepared = SPL.prepareImport(SPL.parseData(reader.result));
          if (!SPL.isPreparedImport(prepared)) throw new Error('导入候选运行时数据未准备完成。');
        } catch (err) {
          setMessage('导入失败：' + err.message, true);
          render();
          return;
        }
        const currentData = SPL.cleanData();
        let pendingForms = Array.from(recordFormDrafts.values()).filter(form => form.dirty).length;
        if (rosterFormDirty) pendingForms += 1;
        if (!window.confirm(importPreviewText(currentData, prepared.data, pendingForms))) {
          setMessage('导入已取消；当前赛事数据和未保存输入保持不变。', false);
          render();
          return;
        }

        SPL.draft.saveUnverifiedImport(prepared.data, state.draftRevision).then(result => {
          if (result.status !== 'saved') {
            state.draftProblem = result.status;
            if (result.status === 'conflict' || result.status === 'uncertain' ||
                result.status === 'conflict-copy-uncertain') state.draftConflict = true;
            if (result.status === 'conflict') {
              state.draftRevision = result.current ? result.current.revision : null;
              setMessage(`导入未应用：草稿版本已变化，候选数据保存在冲突副本 ${result.conflictId}。当前赛事数据和未保存输入保持不变。`, true);
            } else if (result.status === 'uncertain') {
              state.draftConflict = true;
              setMessage('导入保存结果无法确认；候选数据未应用，草稿可能已经写入。未自动重试或覆盖草稿；当前赛事数据和未保存输入保持不变。', true);
            } else if (result.status === 'conflict-copy-uncertain') {
              setMessage('导入未应用：冲突副本保存结果无法确认，副本可能已经写入，请勿重复操作；请先检查草稿状态。', true);
            } else {
              setMessage(`导入未应用：草稿保存失败（${result.status}）。当前赛事数据和未保存输入保持不变。`, true);
            }
            render();
            return;
          }

          data = SPL.applyPreparedImport(prepared);
          state.draftRevision = result.record.revision;
          state.draftConflict = false;
          state.draftProblem = '';
          reconcileRecordFormDrafts();
          state.dirty = hasPendingFormChanges();
          setMessage(`已导入 ${f.name}，并保存为未验证来源草稿。`, false);
          render();
        }).catch(err => {
          state.draftProblem = 'import-save-error';
          setMessage(`导入未应用：草稿保存过程发生错误（${err.message}）。当前赛事数据和未保存输入保持不变。`, true);
          render();
        });
      };
      reader.onerror = () => {
        setMessage('导入失败：无法读取所选文件；当前赛事数据和未保存输入保持不变。', true);
        render();
      };
      imp.value = '';
      reader.readAsText(f, 'utf-8');
    });

    $$('[data-conflict-view]').forEach(button => button.addEventListener('click', () => {
      const result = SPL.draft.readConflict(button.dataset.conflictView);
      if (result.status !== 'valid') {
        setMessage('无法读取该冲突副本；原副本未删除。', true);
        render();
        return;
      }
      const dialog = document.getElementById('draft-conflict-dialog');
      const content = document.getElementById('draft-conflict-content');
      content.textContent = JSON.stringify(result.record, null, 2);
      dialog.showModal();
    }));
    $$('[data-conflict-close]').forEach(button => button.addEventListener('click', () => {
      const dialog = document.getElementById('draft-conflict-dialog');
      if (dialog && dialog.open) dialog.close();
    }));
    $$('[data-conflict-export]').forEach(button => button.addEventListener('click', () => {
      const result = SPL.draft.readConflict(button.dataset.conflictExport);
      if (result.status === 'valid') SPL.download(`league-conflict-${button.dataset.conflictExport}.json`, JSON.stringify(result.record, null, 2), 'application/json;charset=utf-8');
      else { setMessage('无法导出该冲突副本；原副本未删除。', true); render(); }
    }));
    $$('[data-conflict-restore]').forEach(button => button.addEventListener('click', () => {
      const result = SPL.draft.readConflict(button.dataset.conflictRestore);
      if (result.status !== 'valid') { setMessage('无法恢复该冲突副本；原副本未删除。', true); render(); return; }
      const current = SPL.draft.readRecord();
      if (current.status !== 'valid' && current.status !== 'missing') {
        setMessage('主草稿损坏或不可读取；冲突副本保持不变，请先导出备份。', true);
        render();
        return;
      }
      if (!confirm('将冲突副本载入当前编辑器；原冲突副本会保留。当前编辑内容可能被替换，是否继续？')) return;
      try {
        data = SPL.restoreDraft(result.record);
        reconcileRecordFormDrafts();
        state.draftRevision = current.status === 'valid' ? current.record.revision : null;
        state.draftConflict = false;
        state.dirty = true;
        setMessage('冲突副本已载入编辑器并保留原副本；请检查后另存为新修订。', true);
        render();
      } catch (err) { setMessage('冲突副本恢复失败：' + err.message, true); render(); }
    }));
    $$('[data-conflict-remove]').forEach(button => button.addEventListener('click', async () => {
      if (!confirm('确定删除这个冲突副本？此操作不可撤销。')) return;
      const result = await SPL.draft.removeConflict(button.dataset.conflictRemove);
      setMessage(result.status === 'removed' ? '已删除所选冲突副本。' : '未能删除冲突副本；其他副本未受影响。', result.status !== 'removed');
      render();
    }));
    const exportCorrupt = document.getElementById('export-corrupt-draft');
    if (exportCorrupt) exportCorrupt.addEventListener('click', () => {
      if (state.draftRaw) SPL.download('league-corrupt-draft-backup.txt', state.draftRaw, 'text/plain;charset=utf-8');
    });
    const exportCurrent = document.getElementById('export-current-draft');
    if (exportCurrent) exportCurrent.addEventListener('click', () => {
      SPL.download('league-memory-backup.json', JSON.stringify(SPL.cleanData(), null, 2), 'application/json;charset=utf-8');
    });
    const loadLatest = document.getElementById('load-latest-draft');
    if (loadLatest) loadLatest.addEventListener('click', () => {
      if (state.dirty) {
        setMessage('本页有未保存编辑；请先保存生成冲突副本或导出内存数据，再加载最新草稿。', true);
        render();
        return;
      }
      const current = SPL.draft.readRecord();
      if (current.status !== 'valid') {
        setMessage('无法读取最新草稿；当前数据未替换。', true);
        render();
        return;
      }
      try {
        data = SPL.restoreDraft(current.record);
        reconcileRecordFormDrafts();
        state.draftRevision = current.record.revision;
        state.draftConflict = false;
        state.draftProblem = '';
        setMessage('已加载最新草稿。', false);
        render();
      } catch (err) { setMessage('加载最新草稿失败：' + err.message, true); render(); }
    });

    const saveRoster = document.getElementById('save-roster');
    if (saveRoster) saveRoster.addEventListener('click', saveRosterAndMeta);
  }

  function markDirty() {
    const el = document.getElementById(state.tab === 'roster' ? 'roster-state' : 'save-state');
    if (el) { el.textContent = '有未保存修改'; el.className = 'save-state bad'; }
  }

  function readHalf(box) {
    return {
      seats: $$('.entry-row', box).map(row => {
        const scoreInput = row.querySelector('[data-score]').value;
        const parsed = normalizeScore(scoreInput);
        return {
          teamId: row.dataset.team,
          playerId: row.querySelector('[data-player]').value,
          scoreInput,
          score: parsed.valid ? parsed.score : null,
          scoreError: parsed.valid ? '' : parsed.error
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
      const allScoresValid = half.seats.length === 4 && half.seats.every(s => Number.isFinite(s.score));
      const sum = half.seats.reduce((a, s) => a + (Number.isFinite(s.score) ? s.score : 0), 0);
      const sumEl = box.querySelector('[data-sum]');
      if (sumEl) {
        sumEl.textContent = allScoresValid
          ? `合计 ${sum.toLocaleString('zh-CN')} / 100,000`
          : '请检查四个座位的点数';
        sumEl.className = 'sum ' + (allScoresValid && sum === 100000 ? 'ok' : 'bad');
      }
    });
  }

  async function saveResult(entry, tb, publishAfter) {
    if (publishAfter && !canPublish()) return;
    const teams = SPL.tableTeamIds(entry, tb);
    const errors = [];
    if (teams.length !== 4) {
      errors.push(`${entry.label} · TABLE ${tb.no}：该桌阵容尚未确定为四支队伍。`);
    } else {
      const seenTeams = new Set();
      teams.forEach((teamId, index) => {
        if (typeof teamId !== 'string' || !teamId.trim() || !SPL.teamMap[teamId]) {
          errors.push(`${entry.label} · TABLE ${tb.no}：第 ${index + 1} 个队伍 ID 无效。`);
        } else if (seenTeams.has(teamId)) {
          errors.push(`${entry.label} · TABLE ${tb.no}：队伍 ${SPL.teamMap[teamId].name} 重复。`);
        }
        seenTeams.add(teamId);
      });
    }

    const boxes = $$('.half-box');
    const halves = [];
    if (boxes.length !== halfCount(entry)) {
      errors.push(`${entry.label} · TABLE ${tb.no}：录分表单半庄数量与赛程要求不一致。`);
    }
    for (const box of boxes) {
      const half = readHalf(box);
      const halfNumber = Number(box.dataset.half) + 1;
      if (half.seats.length !== 4) {
        errors.push(`${entry.label} · TABLE ${tb.no} · 第 ${halfNumber} 半庄：必须有四个座位。`);
      }
      const seenPlayers = new Set();
      half.seats.forEach((seat, seatIndex) => {
        const seatLabel = `第 ${seatIndex + 1} 座`;
        if (teams[seatIndex] !== seat.teamId) {
          errors.push(`${entry.label} · TABLE ${tb.no} · 第 ${halfNumber} 半庄 · ${seatLabel}：队伍与当前桌次阵容不一致。`);
        }
        if (!seat.playerId) {
          errors.push(`${entry.label} · TABLE ${tb.no} · 第 ${halfNumber} 半庄 · ${seatLabel}：请选择选手。`);
        } else {
          const player = SPL.playerMap[seat.playerId];
          if (seenPlayers.has(seat.playerId)) {
            errors.push(`${entry.label} · TABLE ${tb.no} · 第 ${halfNumber} 半庄：选手 ${player ? player.name : seat.playerId} 重复。`);
          }
          seenPlayers.add(seat.playerId);
          if (!player) {
            errors.push(`${entry.label} · TABLE ${tb.no} · 第 ${halfNumber} 半庄 · ${seatLabel}：选手 ID 无效。`);
          } else if (player.teamId !== seat.teamId) {
            const team = SPL.teamMap[seat.teamId];
            errors.push(`${entry.label} · TABLE ${tb.no} · 第 ${halfNumber} 半庄 · ${seatLabel}：${player.name} 不属于 ${team ? team.name : '该座位'}。`);
          }
        }
        if (!Number.isFinite(seat.score)) {
          errors.push(`${entry.label} · TABLE ${tb.no} · 第 ${halfNumber} 半庄 · ${seatLabel}：${seat.scoreError || '点数无效。'}`);
        }
      });
      if (half.seats.length === 4 && half.seats.every(seat => Number.isFinite(seat.score))) {
        const sum = half.seats.reduce((total, seat) => total + seat.score, 0);
        if (sum !== 100000) {
          errors.push(`${entry.label} · TABLE ${tb.no} · 第 ${halfNumber} 半庄：点数合计 ${sum.toLocaleString('zh-CN')}，必须为 100,000。`);
        }
      }
      halves.push({ seats: half.seats.map(({ teamId, playerId, score }) => ({ teamId, playerId, score })) });
    }
    if (errors.length) {
      setMessage(errors.join(' '), true);
      render();
      return;
    }

    const r = { id: resultKey(entry.id, tb.no), dayId: entry.id, stage: entry.stage, table: Number(tb.no), halves };
    const list = SPL.results.filter(x => !(x.dayId === entry.id && Number(x.table) === Number(tb.no)));
    list.push(r);
    const formKey = recordFormKey(entry.id, tb.no);
    const formDraft = recordFormDrafts.get(formKey);
    if (formDraft) recordFormDrafts.set(formKey, Object.assign({}, formDraft, { dirty: false }));
    const candidateData = SPL.cleanData();
    candidateData.results = list;
    state.dirty = true;
    const saved = await saveDraft(true, true, candidateData);
    if (!saved) {
      const currentForm = recordFormDrafts.get(formKey);
      if (currentForm) {
        currentForm.baseSignature = recordBaseSignature(entry.id, tb.no);
        currentForm.dirty = true;
      } else if (formDraft) {
        recordFormDrafts.set(formKey, Object.assign({}, formDraft, {
          baseSignature: recordBaseSignature(entry.id, tb.no),
          dirty: true
        }));
      }
      state.dirty = true;
      render();
      return;
    }
    SPL.results = list;
    const currentForm = recordFormDrafts.get(formKey);
    if (currentForm && currentForm.dirty &&
        (!formDraft || currentForm.editRevision !== formDraft.editRevision)) {
      currentForm.baseSignature = recordBaseSignature(entry.id, tb.no);
    } else {
      recordFormDrafts.delete(formKey);
    }
    renderedView = null;
    setMessage(publishAfter
      ? `已保存 ${entry.label} · TABLE ${tb.no}，正在发布到 GitHub…`
      : `已保存 ${entry.label} · TABLE ${tb.no}，共 ${halves.length} 个半庄。`);
    render();
    if (publishAfter) await publishData();
  }

  async function saveRosterAndMeta() {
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
    state.dirty = true;
    rosterFormDirty = false;
    rosterFormDraft = null;
    renderedView = null;
    if (await saveDraft(true)) {
      state.message = '阵容与赛事设置已保存到本地草稿。';
      state.bad = false;
      render();
    }
  }

  function init() {
    const saved = SPL.draft.readRecord();
    if (saved.status === 'valid') {
      try {
        data = SPL.restoreDraft(saved.record);
        state.draftRevision = saved.record.revision;
      } catch (err) {
        state.draftProblem = 'corrupt';
        state.draftRaw = saved.raw;
      }
    } else if (saved.status === 'corrupt' || saved.status === 'unavailable') {
      state.draftProblem = saved.status;
      state.draftRaw = saved.raw;
      if (saved.status === 'unavailable') state.message = '无法读取本地草稿存储；没有清理或覆盖原内容。';
      else state.message = '本地草稿格式损坏；原始内容已保留，可下载备份。';
      state.bad = true;
    } else if (!SPL.isDemo) {
      const legacy = SPL.draft.readLegacy();
      if (legacy.status === 'legacy') {
        try {
          data = SPL.adopt(legacy.data);
          state.draftProblem = 'legacy';
          state.message = '已恢复旧版草稿（未验证来源）；旧草稿文件保留，当前保存将写入独立 v3 键。';
          state.bad = true;
        } catch (err) {
          state.draftProblem = 'legacy-corrupt';
          state.draftRaw = legacy.raw;
          state.message = '旧版草稿无法解析；原始内容已保留，可下载备份。';
          state.bad = true;
        }
      } else if (legacy.status === 'corrupt' || legacy.status === 'unavailable') {
        state.draftProblem = legacy.status;
        state.draftRaw = legacy.raw;
        state.message = legacy.status === 'corrupt'
          ? '旧版草稿格式损坏；原始内容已保留，可下载备份。'
          : '无法读取旧版草稿存储；没有清理或覆盖原内容。';
        state.bad = true;
      }
    }
    if (!data) data = SPL.cleanData();
    window.addEventListener('spl-draft-updated', event => {
      const detail = event.detail || {};
      const workspace = SPL.isDemo ? 'demo' : 'season';
      if (detail.workspace !== workspace || detail.revision === state.draftRevision) return;
      state.draftConflict = true;
      state.draftProblem = 'external-update';
      setMessage('检测到其他标签页更新了草稿；本页不会自动覆盖或重载。请先解决冲突，必要时导出当前编辑。', true);
      const status = document.getElementById('admin-status');
      if (status) {
        status.setAttribute('role', 'alert');
        status.style.display = '';
        status.innerHTML = `${icon('alert')}<span>${e(state.message)}</span>`;
      }
      const reload = document.getElementById('load-latest-draft');
      if (reload) reload.style.display = state.dirty ? 'none' : '';
    });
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
