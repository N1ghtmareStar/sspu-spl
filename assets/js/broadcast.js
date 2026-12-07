(function () {
  'use strict';

  var rows = Array.prototype.slice.call(document.querySelectorAll('.player-row'));
  var last = '';

  function text(sel, value) {
    var el = document.querySelector(sel);
    if (el && value != null) el.textContent = value;
  }

  function money(value) {
    var n = Number(value);
    if (!Number.isFinite(n)) return '25,000';
    return n.toLocaleString('en-US');
  }

  function roundLabel(value) {
    var raw = String(value || '东 1 局').trim();
    var m = raw.match(/([东南西北])\s*(\d+)\s*局(?:\s*(\d+)\s*本场)?/);
    if (!m) return raw;
    var honba = Number(m[3] || 0);
    return m[1] + Number(m[2]) + '局' + (honba > 0 ? honba + '本场' : '');
  }

  function waitTokens(value) {
    var raw = String(value || '').trim();
    if (!raw) return [];
    var tokens = raw.match(/[1-9][mpsz]|[1-7]z|[东南西北白发中]/g);
    return tokens && tokens.length ? tokens : raw.split(/[\s,，/]+/).filter(Boolean);
  }

  function renderWait(row, player) {
    var list = row.querySelector('.wait-list');
    if (!list) return;
    var tokens = waitTokens(player.wait);
    list.textContent = '';
    tokens.forEach(function (token) {
      var tile = document.createElement('span');
      tile.className = 'wait-tile';
      tile.textContent = token;
      list.appendChild(tile);
    });
  }

  function apply(state) {
    if (!state) return;
    var dateLabel = state.date || state.stage || 'SEMI FINAL';
    text('.stage-pill', dateLabel);
    var round = roundLabel(state.round);
    text('.event-match', (state.match || '第 1 试合') + ' · ' + round);
    text('.game-hud > b', state.event || '第二届 SSPU SP.League');
    text('.gh-stage', dateLabel + ' · ' + (state.match || '第 1 试合'));
    text('.gh-right strong', round);
    text('.gh-right > span', (state.table || 'TABLE 01') + ' · ' + (state.time || '19:30'));

    (state.players || []).slice(0, rows.length).forEach(function (p, i) {
      var row = rows[i];
      if (!row) return;
      var team = row.querySelector('.player-team');
      var name = row.querySelector('.player-name');
      var score = row.querySelector('.player-score');
      var img = row.querySelector('.player-portrait img');
      if (team && p.team) team.textContent = p.team;
      if (name && p.name) name.textContent = p.name;
      if (score && p.score != null) {
        score.textContent = money(p.score);
        score.classList.toggle('negative', Number(p.score) < 0);
      }
      if (img && p.avatar) img.src = p.avatar;
      row.classList.toggle('is-tenpai', !!p.tenpai);
      renderWait(row, p);
    });
  }

  async function poll() {
    try {
      var res = await fetch('/api/state?_=' + Date.now(), { cache: 'no-store' });
      if (!res.ok) return;
      var raw = await res.text();
      if (raw === last) return;
      last = raw;
      apply(JSON.parse(raw));
    } catch (_) {
      /* static host: keep the baked-in fallback */
    }
  }

  poll();
  setInterval(poll, 1200);
})();
