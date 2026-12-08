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
    var tokens = raw.match(/[0-9][mpsz]|[1-7]z|[东南西北白发中]/gi);
    return tokens && tokens.length ? tokens : raw.split(/[\s,，/]+/).filter(Boolean);
  }

  function tileFile(token) {
    var key = String(token).toLowerCase();
    var honor = {
      '東': 'Ton', '东': 'Ton', '南': 'Nan', '西': 'Shaa', '北': 'Pei',
      '白': 'Haku', '發': 'Hatsu', '发': 'Hatsu', '中': 'Chun'
    };
    if (honor[token]) return honor[token];
    var m = key.match(/^([0-9])([mpsz])$/);
    if (!m) return '';
    var n = Number(m[1]);
    var suit = m[2];
    if (n === 0) {
      return ({ m: 'Man5-Dora', p: 'Pin5-Dora', s: 'Sou5-Dora' })[suit] || '';
    }
    if (suit === 'z') return ['Ton', 'Nan', 'Shaa', 'Pei', 'Haku', 'Hatsu', 'Chun'][n - 1] || '';
    var prefix = ({ m: 'Man', p: 'Pin', s: 'Sou' })[suit];
    return prefix ? prefix + n : '';
  }

  function renderWait(row, player) {
    var list = row.querySelector('.wait-list');
    if (!list) return;
    var tokens = waitTokens(player.wait);
    list.textContent = '';
    tokens.forEach(function (token) {
      var file = tileFile(token);
      if (!file) return;
      var tile = document.createElement('span');
      tile.className = 'wait-tile';
      var img = document.createElement('img');
      img.src = 'assets/tiles/' + file + '.svg';
      img.alt = token;
      tile.appendChild(img);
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
