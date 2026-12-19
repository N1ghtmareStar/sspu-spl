(function () {
  'use strict';

  var rows = Array.prototype.slice.call(document.querySelectorAll('.player-row'));
  var last = '';
  var localMode = !!document.querySelector('meta[name="director-local-mode"]');
  var tokenMeta = document.querySelector('meta[name="director-api-token"]');
  var apiToken = tokenMeta ? tokenMeta.getAttribute('content') : '';
  var polling = true;

  function text(sel, value) {
    var el = document.querySelector(sel);
    if (el && value != null) el.textContent = value;
  }

  function connectionLabel(value) {
    var badge = document.querySelector('.live-pill');
    if (!badge) return;
    var textNode = Array.prototype.slice.call(badge.childNodes).find(function (node) {
      return node.nodeType === 3;
    });
    if (textNode) textNode.nodeValue = value;
    else badge.appendChild(document.createTextNode(value));
    badge.setAttribute('aria-label', value);
  }

  function safeAvatar(value) {
    var raw = String(value || '');
    if (/^\/?assets\/archive\/players\/t[1-8]p[1-4]\.svg$/.test(raw)) return raw;
    try {
      var url = new URL(raw);
      if (url.protocol === 'https:' && url.hostname && !url.username && !url.password) return url.href;
    } catch (_) {
      return '';
    }
    return '';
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
      var avatar = safeAvatar(p.avatar);
      if (img && avatar) img.src = avatar;
      row.classList.toggle('is-tenpai', !!p.tenpai);
      renderWait(row, p);
    });
  }

  async function poll() {
    if (!localMode || !polling) return;
    if (!apiToken) {
      polling = false;
      connectionLabel('SESSION MISSING');
      return;
    }
    try {
      var res = await fetch('/api/state?_=' + Date.now(), {
        cache: 'no-store',
        headers: { 'X-Director-Token': apiToken }
      });
      if (res.status === 401) {
        polling = false;
        connectionLabel('SESSION EXPIRED');
        return;
      }
      if (!res.ok) {
        connectionLabel('DISCONNECTED');
        return;
      }
      var raw = await res.text();
      if (raw === last) return;
      var data = JSON.parse(raw);
      last = raw;
      apply(data);
      connectionLabel('LIVE');
    } catch (_) {
      connectionLabel('STALE');
    }
  }

  if (localMode) {
    poll();
    setInterval(poll, 1200);
  }
})();
