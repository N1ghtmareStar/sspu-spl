/* ============================================================
   SSPU SP.League — core
   Data loading, scoring engine, shared UI
   ============================================================ */
(function () {
  'use strict';

  const SPL = window.SPL = window.SPL || {};
  SPL.pages = SPL.pages || {};
  SPL.version = '2027.02.01';

  /* ---------- tiny DOM / format helpers ---------- */
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const round1 = (v) => Math.round((Number(v) + (Number(v) >= 0 ? 1e-9 : -1e-9)) * 10) / 10;
  const safeDiv = (a, b) => (b > 0 ? a / b : 0);
  SPL.esc = esc;

  SPL.fmtPt = function (v, opts) {
    if (v == null || Number.isNaN(Number(v))) return '—';
    const n = Number(v);
    const abs = Math.abs(n);
    const digits = (opts && opts.digits != null) ? opts.digits : (abs % 1 > 1e-9 ? 1 : 0);
    const s = n.toFixed(digits);
    return (n > 0 ? '+' : '') + s;
  };
  SPL.fmtPtPlain = function (v) {
    if (v == null || Number.isNaN(Number(v))) return '—';
    const n = Number(v);
    return (Math.abs(n % 1) > 1e-9 ? n.toFixed(1) : String(Math.round(n)));
  };
  SPL.fmtScore = (v) => (v == null || Number.isNaN(Number(v))) ? '—' : Number(v).toLocaleString('zh-CN');
  SPL.ptClass = (v) => Number(v) > 0 ? 'pos' : Number(v) < 0 ? 'neg' : '';

  SPL.weekdayCN = (dateStr) => {
    if (!dateStr) return '';
    const d = new Date(dateStr + 'T00:00:00+08:00');
    return ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][d.getDay()] || '';
  };
  SPL.dateCN = (dateStr) => {
    if (!dateStr) return '';
    const d = new Date(dateStr + 'T00:00:00+08:00');
    return `${d.getMonth() + 1}月${d.getDate()}日`;
  };
  SPL.dateShort = (dateStr) => {
    if (!dateStr) return '';
    const d = new Date(dateStr + 'T00:00:00+08:00');
    return `${String(d.getMonth() + 1).padStart(2, '0')}.${String(d.getDate()).padStart(2, '0')}`;
  };
  SPL.dateLongCN = (dateStr) => {
    const d = new Date(dateStr + 'T00:00:00+08:00');
    return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日`;
  };
  SPL.toDate = (dateStr, time) => new Date(`${dateStr}T${time || '00:00'}:00+08:00`);
  SPL.now = () => new Date();

  SPL.countdown = function (target) {
    const ms = new Date(target).getTime() - Date.now();
    if (ms <= 0) return { done: true, d: 0, h: 0, m: 0, s: 0 };
    const s = Math.floor(ms / 1000);
    return {
      done: false,
      d: Math.floor(s / 86400),
      h: Math.floor((s % 86400) / 3600),
      m: Math.floor((s % 3600) / 60),
      s: s % 60
    };
  };

  /* ---------- icons ---------- */
  const ICONS = {
    arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    arrowUpRight: '<path d="M7 17 17 7M8 7h9v9"/>',
    chevron: '<path d="m6 9 6 6 6-6"/>',
    calendar: '<rect x="3" y="5" width="18" height="16" rx="1"/><path d="M16 3v4M8 3v4M3 10h18"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    pin: '<path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
    menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
    download: '<path d="M12 3v12m0 0 4-4m-4 4-4-4M4 19h16"/>',
    upload: '<path d="M12 16V4m0 0 4 4m-4-4L8 8M4 20h16"/>',
    trophy: '<path d="M8 4h8v5a4 4 0 0 1-8 0V4Z"/><path d="M8 6H5v2a3 3 0 0 0 3 3M16 6h3v2a3 3 0 0 1-3 3M12 13v5M8 21h8M9 18h6"/>',
    users: '<circle cx="9" cy="8" r="3"/><path d="M3 20a6 6 0 0 1 12 0M16 5a3 3 0 0 1 0 6M17 20a6 6 0 0 0-3-5.2"/>',
    chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
    list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    grid: '<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    alert: '<path d="M10.3 3.5 2.4 18a2 2 0 0 0 1.8 3h15.6a2 2 0 0 0 1.8-3L13.7 3.5a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4M12 17h.01"/>',
    check: '<path d="m5 12 4 4L19 6"/>',
    refresh: '<path d="M20 11a8 8 0 1 0-2.3 6.7M20 5v6h-6"/>',
    edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
    eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
    x: '<path d="m6 6 12 12M18 6 6 18"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    play: '<path d="m8 5 11 7-11 7V5Z"/>',
    shield: '<path d="M12 3 4 6v6c0 5 8 9 8 9s8-4 8-9V6l-8-3Z"/><path d="m9 12 2 2 4-4"/>',
    flag: '<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>',
    spark: '<path d="m12 3 2.4 6.6L21 12l-6.6 2.4L12 21l-2.4-6.6L3 12l6.6-2.4Z"/>',
    link: '<path d="M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1.5 1.5"/><path d="M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1.5-1.5"/>',
    home: '<path d="m3 11 9-8 9 8M5 10v10h14V10"/>',
    dot: '<circle cx="12" cy="12" r="4"/>',
    copy: '<rect x="9" y="9" width="12" height="12" rx="1"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>'
  };
  SPL.icon = function (name, cls) {
    const path = ICONS[name] || ICONS.dot;
    return `<svg class="${cls || ''}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
  };

  /* ---------- data preparation ---------- */
  const params = new URLSearchParams(location.search);
  SPL.isDemo = params.has('demo');
  SPL.isPreview = params.has('preview');
  SPL.isStatic = params.has('static');
  SPL.isAdmin = document.body && document.body.dataset.page === 'admin';
  const DRAFT_KEY = 'spl-league-draft-v1';

  SPL.draft = {
    read() {
      try { return JSON.parse(localStorage.getItem(DRAFT_KEY) || 'null'); } catch (e) { return null; }
    },
    write(data) {
      const payload = JSON.parse(JSON.stringify(data));
      payload.savedAt = new Date().toISOString();
      localStorage.setItem(DRAFT_KEY, JSON.stringify(payload));
      return payload;
    },
    clear() { localStorage.removeItem(DRAFT_KEY); }
  };

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const s = document.createElement('script');
      s.src = src;
      s.onload = () => resolve(true);
      s.onerror = () => { s.remove(); reject(new Error('无法加载 ' + src)); };
      document.head.appendChild(s);
    });
  }

  const DEFAULT_META = {
    name: 'SSPU SP.League', fullName: '上海第二工业大学 麻雀联赛', shortName: 'SP.League',
    edition: '第二届', season: 2, year: 2027,
    tagline: '向顶点，出手。', enTagline: 'AIM FOR THE TOP.',
    dates: '', regularDates: '', venue: '雀魂 · 比赛场', organizer: 'SSPU 麻雀部', city: '上海',
    draft: true, placeholder: true, returnPoints: 25000, uma: [45, 5, -15, -35], carryRatio: 0.5,
    regularMatchDays: 21, halvesPerDay: 2, semifinalHalves: 16, finalHalves: 12,
    semifinalTeamCount: 6, finalTeamCount: 4, advanceFromRegular: 6, advanceFromSemifinal: 4,
    teamCount: 8, playerCount: 4, minGames: 0,
    opening: '', finalDate: '', links: {}, notes: ''
  };

  function normalize(raw) {
    if (!raw || !Array.isArray(raw.teams)) throw new Error('赛事数据格式不正确');
    const meta = Object.assign({}, DEFAULT_META, raw.meta || {});
    meta.uma = (meta.uma && meta.uma.length === 4) ? meta.uma.map(Number) : [45, 5, -15, -35];
    meta.carryRatio = Number(meta.carryRatio);
    if (!Number.isFinite(meta.carryRatio)) meta.carryRatio = 0.5;

    const teams = raw.teams.map((t, i) => {
      const color = t.color || ['#E5484D', '#4C7DFF', '#D9A441', '#2FBF8F', '#9B6BFF', '#C9D8E8', '#FF6B35', '#F05D8F'][i % 8];
      return Object.assign({}, t, {
        color,
        color2: t.color2 || '#11151c',
        players: (t.players || []).map((p, j) => Object.assign({}, p, {
          id: p.id || `${t.id}p${j + 1}`,
          name: p.name || `选手 ${j + 1}`,
          avatar: p.avatar || '',
          role: p.role || ''
        }))
      });
    });
    const teamMap = {};
    const playerMap = {};
    teams.forEach(t => {
      teamMap[t.id] = t;
      t.players.forEach(p => { p.teamId = t.id; playerMap[p.id] = p; });
    });

    const schedule = (raw.schedule || []).map((s, i) => Object.assign({}, s, {
      no: Number(s.no) || i + 1,
      stage: s.stage || 'regular',
      tables: (s.tables || []).map((tb, j) => ({ no: Number(tb.no) || j + 1, teams: Array.isArray(tb.teams) ? tb.teams.slice() : [] }))
    })).sort((a, b) => (a.date + (a.time || '')).localeCompare(b.date + (b.time || '')) || a.no - b.no);

    let results = (raw.results || []).map((r, i) => {
      let halves = r.halves;
      if (!Array.isArray(halves)) {
        halves = [r.first_half, r.second_half].filter(Boolean).map(h => {
          const seats = h.seats || ['east', 'south', 'west', 'north'].map(k => h[k]).filter(Boolean);
          return { seats: seats.map(s => ({ teamId: s.teamId || s.team_id, playerId: s.playerId || s.player_id, score: Number(s.score) })) };
        });
      }
      halves = (halves || []).map(h => ({
        seats: (h.seats || []).map(s => ({
          teamId: s.teamId || s.team_id,
          playerId: s.playerId || s.player_id,
          score: Number(s.score)
        }))
      }));
      return Object.assign({}, r, {
        id: r.id || `r${i + 1}`,
        dayId: r.dayId || r.day || '',
        stage: r.stage || 'regular',
        table: Number(r.table) || 1,
        halves
      });
    }).filter(r => r.halves.some(h => h.seats.length === 4 && h.seats.every(s => Number.isFinite(s.score))));

    const penalties = (raw.penalties || []).map(p => Object.assign({ pt: Number(p.pt) || 0 }, p));
    return { meta, teams, teamMap, playerMap, schedule, results, penalties, raw };
  }

  SPL.adopt = function (raw) {
    const data = raw && raw.teamMap ? raw : normalize(raw);
    SPL.data = data;
    SPL.meta = data.meta;
    SPL.teams = data.teams;
    SPL.teamMap = data.teamMap;
    SPL.playerMap = data.playerMap;
    SPL.schedule = data.schedule;
    SPL.results = data.results;
    SPL.penalties = data.penalties;
    return data;
  };

  SPL.ready = (async function () {
    try {
      if (SPL.isDemo) await loadScript('data/demo.js');
      if (SPL.isPreview) {
        const d = SPL.draft.read();
        if (d && Array.isArray(d.teams)) window.LEAGUE_DATA = d;
      }
    } catch (e) {
      console.warn(e);
    }
    const data = normalize(window.LEAGUE_DATA);
    SPL.adopt(data);
    document.documentElement.style.setProperty('--season-color', 'var(--gold)');
    if (SPL.isDemo) document.body.classList.add('is-demo');
    if (SPL.isPreview) document.body.classList.add('is-preview');
    if (SPL.isStatic) document.documentElement.classList.add('no-reveal');
    return data;
  })();

  SPL.cleanData = function () {
    return {
      meta: JSON.parse(JSON.stringify(SPL.meta)),
      teams: JSON.parse(JSON.stringify(SPL.teams)),
      schedule: JSON.parse(JSON.stringify(SPL.schedule)),
      results: JSON.parse(JSON.stringify(SPL.results)),
      penalties: JSON.parse(JSON.stringify(SPL.penalties))
    };
  };

  /* ---------- scoring engine ---------- */
  const SEAT_KEYS = ['east', 'south', 'west', 'north'];

  SPL.halfPts = function (half) {
    if (!half || !Array.isArray(half.seats)) return [];
    const seats = half.seats.filter(s => s && s.score !== null && s.score !== '' && Number.isFinite(Number(s.score)));
    if (seats.length !== 4) return [];
    const uma = SPL.meta.uma, ret = SPL.meta.returnPoints;
    const order = seats.slice().sort((a, b) => Number(b.score) - Number(a.score));
    const out = new Array(4);
    let i = 0;
    while (i < 4) {
      let j = i;
      while (j < 4 && Number(order[j].score) === Number(order[i].score)) j += 1;
      const avg = uma.slice(i, j).reduce((a, b) => a + b, 0) / (j - i);
      for (let k = i; k < j; k += 1) {
        const seat = order[k];
        out[k] = {
          seat,
          rank: i + 1,
          pt: (Number(seat.score) - ret) / 1000 + avg
        };
      }
      i = j;
    }
    return out;
  };

  SPL.resultPts = function (result) {
    return (result.halves || []).map((h, i) => ({ half: i + 1, rows: SPL.halfPts(h) }));
  };

  SPL.resultsFor = (stage) => SPL.results.filter(r => r.stage === stage);
  SPL.scheduleFor = (stage) => SPL.schedule.filter(s => s.stage === stage);

  SPL.resultFor = function (dayId, table) {
    return SPL.results.find(r => r.dayId === dayId && Number(r.table) === Number(table)) || null;
  };

  SPL.penaltiesFor = function (stage) {
    const out = {};
    SPL.penalties.forEach(p => {
      let st = p.stage;
      if (!st) {
        const day = SPL.schedule.find(s => s.date === p.date || s.id === p.dayId);
        st = day ? day.stage : 'regular';
      }
      if (st !== stage) return;
      out[p.teamId] = (out[p.teamId] || 0) + (Number(p.pt) || 0);
    });
    return out;
  };

  SPL.stageName = (stage) => ({ regular: '常规赛', semifinal: '半决赛', final: '决赛' }[stage] || stage);
  SPL.stageEn = (stage) => ({ regular: 'REGULAR SEASON', semifinal: 'SEMIFINAL', final: 'GRAND FINAL' }[stage] || stage);

  SPL.advanceCount = function (stage) {
    if (stage === 'semifinal') return Math.min(SPL.meta.advanceFromRegular || 6, SPL.teams.length);
    if (stage === 'final') return Math.min(SPL.meta.advanceFromSemifinal || 4, SPL.teams.length);
    return SPL.teams.length;
  };

  SPL.participants = function (stage) {
    if (stage === 'semifinal') {
      const n = SPL.advanceCount('semifinal');
      if (n >= SPL.teams.length) return SPL.teams.map(t => t.id);
      return SPL.teamStandings('regular').slice(0, n).map(r => r.team.id);
    }
    if (stage === 'final') {
      const scheduleFinal = SPL.schedule.find(s => s.stage === 'final');
      const listed = scheduleFinal && scheduleFinal.tables && scheduleFinal.tables[0] && scheduleFinal.tables[0].teams;
      if (listed && listed.length === 4) return listed.slice();
      if (!SPL.hasResults('semifinal')) return [];
      const semi = SPL.teamStandings('semifinal');
      if (!semi.length) return [];
      return semi.slice(0, SPL.advanceCount('final')).map(r => r.team.id);
    }
    return SPL.teams.map(t => t.id);
  };

  SPL.tableTeamIds = function (entry, table) {
    if (table && table.teams && table.teams.length === 4) return table.teams.slice();
    if (!table) return [];
    const stage = entry.stage;
    if (stage === 'semifinal') {
      const seeds = SPL.participants('semifinal');
      const idx = table.seedIdx || [];
      if (seeds.length < 6 || idx.length !== 4) return [];
      return idx.map(i => seeds[i - 1]).filter(Boolean);
    }
    if (stage === 'final') {
      const seeds = SPL.participants('final');
      const idx = table.seedIdx || [1, 2, 3, 4];
      if (seeds.length < 4) return [];
      return idx.map(i => seeds[i - 1]).filter(Boolean);
    }
    return [];
  };

  function emptyStat() {
    return { pt: 0, games: 0, firsts: 0, seconds: 0, thirds: 0, fourths: 0, form: [], best: null, worst: null, scores: [] };
  }

  SPL.stageEarned = function (stage) {
    const stats = {};
    SPL.teams.forEach(t => { stats[t.id] = emptyStat(); });
    SPL.resultsFor(stage).forEach(r => {
      (r.halves || []).forEach(h => {
        SPL.halfPts(h).forEach(({ seat, pt, rank }) => {
          if (!stats[seat.teamId]) stats[seat.teamId] = emptyStat();
          const st = stats[seat.teamId];
          st.pt += pt;
          st.games += 1;
          st.form.push(rank);
          if (rank === 1) st.firsts += 1;
          if (rank === 2) st.seconds += 1;
          if (rank === 3) st.thirds += 1;
          if (rank === 4) st.fourths += 1;
          st.scores.push(Number(seat.score));
          st.best = st.best == null ? Number(seat.score) : Math.max(st.best, Number(seat.score));
          st.worst = st.worst == null ? Number(seat.score) : Math.min(st.worst, Number(seat.score));
        });
      });
    });
    return stats;
  };

  SPL.stageProgress = function (stage) {
    let expected = 0, done = 0;
    const fallback = stage === 'regular' ? (SPL.meta.halvesPerDay || 2)
      : stage === 'semifinal' ? 16 : 12;
    SPL.scheduleFor(stage).forEach(entry => {
      (entry.tables || []).forEach(tb => {
        expected += Number(tb.halves || entry.halves || fallback);
        const r = SPL.resultFor(entry.id, tb.no);
        if (r) done += (r.halves || []).filter(h => h.seats.length === 4 && h.seats.every(s => s.score !== null && s.score !== '' && Number.isFinite(Number(s.score)))).length;
      });
    });
    return { expected, done, complete: expected > 0 && done >= expected };
  };

  SPL.stageComplete = (stage) => SPL.stageProgress(stage).complete;

  SPL.hasResults = function (stage) {
    return SPL.results.some(r => r.stage === stage && (r.halves || []).some(h => h.seats.length === 4));
  };

  SPL.currentStage = function () {
    if (!SPL.hasResults('regular') && !SPL.stageComplete('regular')) return 'regular';
    if (!SPL.stageComplete('regular')) return 'regular';
    if (!SPL.stageComplete('semifinal')) return 'semifinal';
    return 'final';
  };

  SPL.teamStandings = function (stage) {
    const ids = SPL.participants(stage);
    if (!ids.length) return [];
    const earned = SPL.stageEarned(stage);
    const pens = SPL.penaltiesFor(stage);
    let baseMap = {};
    if (stage === 'semifinal') {
      baseMap = {};
      SPL.teamStandings('regular').forEach(r => { baseMap[r.team.id] = round1(r.pt * SPL.meta.carryRatio); });
    } else if (stage === 'final') {
      baseMap = {};
      SPL.teamStandings('semifinal').forEach(r => { baseMap[r.team.id] = round1(r.pt * SPL.meta.carryRatio); });
    }
    const rows = ids.map(id => {
      const team = SPL.teamMap[id];
      const st = earned[id] || emptyStat();
      const base = baseMap[id] || 0;
      const pen = pens[id] || 0;
      return {
        team, base, earned: st.pt, penalty: pen, pt: round1(base + st.pt + pen),
        games: st.games, firsts: st.firsts, seconds: st.seconds, thirds: st.thirds, fourths: st.fourths,
        form: st.form.slice(-5), best: st.best, worst: st.worst
      };
    }).filter(r => r.team);
    rows.sort((a, b) => b.pt - a.pt || b.firsts - a.firsts || b.seconds - a.seconds || a.team.name.localeCompare(b.team.name, 'zh-CN'));
    let rank = 0, prev = null;
    rows.forEach((r, i) => {
      if (prev == null || Math.abs(r.pt - prev) > 1e-9) rank = i + 1;
      r.rank = rank;
      r.tie = rows.filter(x => Math.abs(x.pt - r.pt) < 1e-9).length > 1;
      prev = r.pt;
    });
    const champion = stage === 'final' && SPL.stageComplete('final') && rows.length ? rows[0] : null;
    rows.forEach((r, i) => {
      r.isChampion = !!champion && r === champion;
      r.position = i + 1;
    });
    return rows;
  };

  SPL.rankDelta = function (stage, teamId) {
    const days = SPL.scheduleFor(stage).filter(d => SPL.resultFor(d.id, 1) || SPL.resultFor(d.id, 2));
    if (days.length < 1) return 0;
    const last = days[days.length - 1];
    const current = SPL.teamStandings(stage);
    const cur = current.find(r => r.team.id === teamId);
    if (!cur) return 0;
    // recompute with results up to the previous day
    const saved = SPL.results;
    try {
      const dayIds = days.map(d => d.id);
      SPL.results = saved.filter(r => r.dayId !== last.id);
      const prevRows = SPL.teamStandings(stage);
      const prev = prevRows.find(r => r.team.id === teamId);
      SPL.results = saved;
      return prev ? prev.rank - cur.rank : 0;
    } catch (e) {
      SPL.results = saved;
      return 0;
    }
  };

  SPL.playerStandings = function (stage) {
    const stats = {};
    SPL.resultsFor(stage).forEach(r => {
      (r.halves || []).forEach(h => {
        SPL.halfPts(h).forEach(({ seat, pt, rank }) => {
          if (!seat.playerId) return;
          const p = SPL.playerMap[seat.playerId];
          if (!p) return;
          if (!stats[seat.playerId]) {
            stats[seat.playerId] = { player: p, team: SPL.teamMap[seat.teamId] || SPL.teamMap[p.teamId], pt: 0, raw: 0, games: 0, firsts: 0, seconds: 0, thirds: 0, fourths: 0, scores: [] };
          }
          const st = stats[seat.playerId];
          const score = Number(seat.score);
          st.pt += pt;
          st.raw += Number.isFinite(score) ? (score - (SPL.meta.returnPoints || 25000)) / 1000 : 0;
          st.games += 1;
          st.scores.push(score);
          if (rank === 1) st.firsts += 1;
          else if (rank === 2) st.seconds += 1;
          else if (rank === 3) st.thirds += 1;
          else st.fourths += 1;
        });
      });
    });
    const rows = Object.values(stats).map(st => {
      const g = st.games;
      return Object.assign(st, {
        pt: round1(st.pt),
        raw: round1(st.raw),
        winRate: safeDiv(st.firsts, g),
        rentaiRate: safeDiv(st.firsts + st.seconds, g),
        avoidRate: safeDiv(g - st.fourths, g),
        avgRank: g ? (st.firsts + st.seconds * 2 + st.thirds * 3 + st.fourths * 4) / g : 0,
        best: st.scores.length ? Math.max.apply(null, st.scores) : null,
        worst: st.scores.length ? Math.min.apply(null, st.scores) : null
      });
    });
    rows.sort((a, b) => b.pt - a.pt || b.firsts - a.firsts || b.avgRank - a.avgRank);
    let rank = 0, prev = null;
    rows.forEach((r, i) => {
      if (prev == null || Math.abs(r.pt - prev) > 1e-9) rank = i + 1;
      r.rank = rank;
      r.position = i + 1;
      prev = r.pt;
    });
    return rows;
  };

  SPL.playerSeasonRow = function (playerId, stage) {
    return SPL.playerStandings(stage).find(r => r.player.id === playerId) || null;
  };

  SPL.teamTrend = function (teamId, stage) {
    const days = SPL.scheduleFor(stage);
    const baseRows = stage === 'semifinal' ? SPL.teamStandings('regular')
      : stage === 'final' ? SPL.teamStandings('semifinal') : [];
    const baseRow = baseRows.find(r => r.team.id === teamId);
    let acc = baseRow ? round1(baseRow.pt * SPL.meta.carryRatio) : 0;
    const out = [{ label: 'START', value: acc, date: '' }];
    days.forEach(day => {
      let got = 0;
      (day.tables || []).forEach(tb => {
        const r = SPL.resultFor(day.id, tb.no);
        if (!r) return;
        (r.halves || []).forEach(h => {
          SPL.halfPts(h).forEach(x => { if (x.seat.teamId === teamId) got += x.pt; });
        });
      });
      if (got !== 0 || SPL.resultFor(day.id, 1) || SPL.resultFor(day.id, 2)) {
        acc = round1(acc + got);
        out.push({ label: day.label, value: acc, date: day.date });
      }
    });
    return out;
  };

  SPL.teamGames = function (teamId, stage, limit) {
    const rows = [];
    SPL.resultsFor(stage).forEach(r => {
      const day = SPL.schedule.find(d => d.id === r.dayId);
      (r.halves || []).forEach((h, hi) => {
        SPL.halfPts(h).forEach(({ seat, pt, rank }) => {
          if (seat.teamId !== teamId) return;
          const p = SPL.playerMap[seat.playerId];
          rows.push({
            date: day ? day.date : '', dayLabel: day ? day.label : '', table: r.table, half: hi + 1,
            player: p ? p.name : '—', score: Number(seat.score), rank, pt, opponents: h.seats.filter(s => s.teamId !== teamId).map(s => SPL.teamMap[s.teamId]).filter(Boolean)
          });
        });
      });
    });
    rows.sort((a, b) => (b.date + b.dayLabel + b.table + b.half).localeCompare(a.date + a.dayLabel + a.table + a.half));
    return limit ? rows.slice(0, limit) : rows;
  };

  SPL.teamTotals = function (teamId, stage) {
    const row = SPL.teamStandings(stage).find(r => r.team.id === teamId);
    return row || { team: SPL.teamMap[teamId], pt: 0, base: 0, earned: 0, games: 0, firsts: 0, seconds: 0, thirds: 0, fourths: 0, form: [], rank: null };
  };

  SPL.teamPlayerRows = function (teamId, stage) {
    const rows = SPL.playerStandings(stage);
    return SPL.teamMap[teamId].players.map(p => rows.find(r => r.player.id === p.id) || {
      player: p, team: SPL.teamMap[teamId], pt: 0, games: 0, firsts: 0, seconds: 0, thirds: 0, fourths: 0,
      winRate: 0, rentaiRate: 0, avoidRate: 0, avgRank: 0, best: null, worst: null
    });
  };

  SPL.nextMatch = function () {
    const now = Date.now();
    const pending = SPL.schedule.filter(d => {
      if (SPL.stageComplete(d.stage)) return false;
      return SPL.toDate(d.date, d.time).getTime() + 3 * 3600 * 1000 >= now;
    });
    if (pending.length) return pending[0];
    return SPL.schedule[SPL.schedule.length - 1] || null;
  };

  SPL.latestDay = function () {
    const withResults = SPL.schedule.filter(d => (d.tables || []).some(tb => SPL.resultFor(d.id, tb.no)));
    return withResults.length ? withResults[withResults.length - 1] : null;
  };

  SPL.statusOf = function (entry) {
    const progress = SPL.stageProgress(entry.stage);
    const has = (entry.tables || []).some(tb => SPL.resultFor(entry.id, tb.no));
    const date = SPL.toDate(entry.date, entry.time);
    if (progress.complete) return { key: 'done', label: '已完赛' };
    if (has) return { key: 'live', label: '进行中' };
    const today = new Date();
    if (date.toDateString() === today.toDateString()) return { key: 'today', label: '今日' };
    if (date.getTime() < Date.now()) return { key: 'pending', label: '待录入' };
    return { key: 'upcoming', label: '未开始' };
  };

  SPL.statusChip = function (entry) {
    const st = SPL.statusOf(entry);
    return `<span class="chip ${st.key === 'done' ? 'done' : st.key === 'today' ? 'today' : st.key === 'live' ? 'live' : ''}"><i class="dot"></i>${st.label}</span>`;
  };

  SPL.teamChip = function (teamId, opts) {
    opts = opts || {};
    const t = SPL.teamMap[teamId];
    if (!t) return '<span class="mini-team">待定</span>';
    return `<span class="mini-team" style="--tc:${esc(t.color)}">
      <img src="${esc(t.logo)}" alt="" loading="lazy"/>
      <span>${esc(opts.short === false ? t.name : t.short)}</span>
    </span>`;
  };

  SPL.formDots = function (form, n) {
    const list = (form || []).slice(-(n || 5));
    if (!list.length) return '<span class="dim tiny">—</span>';
    return `<span class="form-dots">${list.map(r => `<i class="form-dot r${r}">${r}</i>`).join('')}</span>`;
  };

  SPL.teamBar = function (team, pct, value) {
    return `<div class="bar-row" style="--tc:${esc(team.color)}">
      <span class="bl"><img src="${esc(team.logo)}" alt=""/>${esc(team.short)}</span>
      <span class="bt"><span class="bf" data-width="${clamp(pct, 0, 100)}%"></span></span>
      <span class="bv">${value}</span>
    </div>`;
  };

  SPL.sparkline = function (points, color, opts) {
    opts = opts || {};
    const w = opts.width || 560, h = opts.height || 150;
    const pad = 8;
    if (!points || points.length < 2) {
      return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><line x1="${pad}" y1="${h / 2}" x2="${w - pad}" y2="${h / 2}" stroke="rgba(242,238,228,.12)" stroke-dasharray="3 4"/></svg>`;
    }
    const vals = points.map(p => p.value);
    const min = Math.min.apply(null, vals), max = Math.max.apply(null, vals);
    const span = Math.max(1, max - min);
    const x = i => pad + i * (w - pad * 2) / (points.length - 1);
    const y = v => pad + (1 - (v - min) / span) * (h - pad * 2);
    const line = points.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ');
    const area = `${line} L${x(points.length - 1)},${h - pad} L${x(0)},${h - pad} Z`;
    const grid = [0, .25, .5, .75, 1].map(g => `<line x1="${pad}" y1="${pad + g * (h - pad * 2)}" x2="${w - pad}" y2="${pad + g * (h - pad * 2)}" stroke="rgba(242,238,228,.06)" stroke-width="1"/>`).join('');
    const last = points[points.length - 1];
    const gid = 'spark-' + Math.random().toString(36).slice(2, 9);
    return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="积分走势">
      <defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="${color}" stop-opacity=".25"/><stop offset="1" stop-color="${color}" stop-opacity="0"/>
      </linearGradient></defs>
      ${grid}
      <path d="${area}" fill="url(#${gid})" opacity=".7"/>
      <path d="${line}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke"/>
      <circle cx="${x(points.length - 1)}" cy="${y(last.value)}" r="3.5" fill="${color}"/>
      <circle cx="${x(points.length - 1)}" cy="${y(last.value)}" r="8" fill="${color}" opacity=".18"/>
    </svg>`;
  };

  /* ---------- export / import ---------- */
  SPL.exportData = function (data) {
    const copy = JSON.parse(JSON.stringify(data));
    delete copy.teamMap; delete copy.playerMap; delete copy.raw; delete copy.savedAt;
    return `/* 第二届 SSPU SP.League — 赛事数据\n   由录分台导出 · ${new Date().toLocaleString('zh-CN')}\n   替换 data/league.js 后刷新页面生效。 */\nwindow.LEAGUE_DATA = ${JSON.stringify(copy, null, 2)};\n`;
  };

  SPL.parseData = function (text) {
    if (!text) throw new Error('文件为空');
    text = String(text).trim();
    let start = text.indexOf('{'), end = text.lastIndexOf('}');
    if (start < 0 || end <= start) throw new Error('找不到数据对象');
    const obj = JSON.parse(text.slice(start, end + 1));
    if (!obj.teams || !obj.schedule) throw new Error('数据缺少 teams 或 schedule');
    return obj;
  };

  SPL.download = function (filename, text, type) {
    const blob = new Blob([text], { type: type || 'application/javascript;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 200);
  };

  SPL.downloadCSV = function (filename, rows) {
    const csv = rows.map(r => r.map(v => {
      const s = String(v == null ? '' : v);
      return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    }).join(',')).join('\r\n');
    SPL.download(filename, '\ufeff' + csv, 'text/csv;charset=utf-8');
  };

  /* ---------- chrome ---------- */
  const NAV = [
    ['index.html', 'home', '首页', 'HOME'],
    ['schedule.html', 'schedule', '赛程', 'SCHEDULE'],
    ['standings.html', 'standings', '积分榜', 'STANDINGS'],
    ['data.html', 'data', '数据', 'DATA'],
    ['teams.html', 'teams', '队伍', 'TEAMS'],
    ['handbook.html', 'handbook', '手册', 'RULEBOOK'],
    ['archive.html', 'archive', '往届记录', 'ARCHIVE']
  ];

  SPL.injectChrome = function () {
    const page = document.body.dataset.page || 'home';
    const header = document.getElementById('site-header');
    if (header) {
      const links = NAV.map(([href, key, cn, en]) =>
        `<a class="nav-link ${page === key || (page === 'archive-team' && key === 'archive') ? 'is-active' : ''}" href="${href}">${cn}</a>`).join('');
      const mobile = NAV.map(([href, key, cn, en]) =>
        `<a href="${href}" class="${page === key || (page === 'archive-team' && key === 'archive') ? 'is-active' : ''}">${cn}<span>${en}</span></a>`).join('');
      header.outerHTML = `<header class="site-header" id="site-header">
        <div class="header-inner">
          <a class="brand" href="index.html" aria-label="SSPU SP.League 首页">
            <img class="brand-mark" src="assets/brand/league-mark.svg" alt=""/>
            <span class="brand-text">
              <span class="brand-name">SSPU <em>SP.</em>LEAGUE</span>
              <span class="brand-sub">SEASON 02 / 2027</span>
            </span>
          </a>
          <nav class="header-nav" aria-label="主导航">${links}</nav>
          <div class="header-side">
            <span class="season-chip">${SPL.isDemo ? 'DEMO' : SPL.isPreview ? 'PREVIEW' : '2027'}</span>
            <a class="header-cta" href="admin.html">${SPL.icon('edit')}录分台</a>
          </div>
          <button class="menu-toggle" aria-label="打开菜单" aria-expanded="false"><span></span><span></span><span></span></button>
        </div>
      </header>
      <div class="mobile-nav" id="mobile-nav">
        ${mobile}
        <a class="mobile-cta" href="admin.html">录分台 / RECORDER</a>
      </div>`;
    }
    const footer = document.getElementById('site-footer');
    if (footer) {
      footer.outerHTML = `<footer class="site-footer">
        <div class="container">
          <div class="footer-top">
            <div class="footer-brand">
              <img src="assets/brand/league-mark.svg" alt=""/>
              <div>
                <h3>SSPU <em>SP.</em>LEAGUE</h3>
                <p>第二届 · 上海第二工业大学麻雀联赛<br/>SEASON 02 / 2027 · 雀魂比赛场</p>
              </div>
            </div>
            <div class="footer-links">
              <div class="footer-col"><h4>LEAGUE</h4>
                <a href="schedule.html">赛程</a><a href="standings.html">积分榜</a><a href="data.html">选手数据</a>
              </div>
              <div class="footer-col"><h4>CLUBS</h4>
                <a href="teams.html">参赛队伍</a><a href="handbook.html">赛事手册</a><a href="archive.html">往届记录</a><a href="records.html">往届牌谱</a><a href="admin.html">录分台</a>
              </div>
              <div class="footer-col"><h4>CONNECT</h4>
                <span>SSPU 麻雀部</span><span>上海 · 第二工业大学</span><span>MAHJONG SOUL</span>
              </div>
            </div>
          </div>
          <div class="footer-bottom">
            <span>© 2027 SSPU SP.League · 第二届赛事组委会</span>
            <span class="footer-mark">AIM FOR THE TOP.</span>
            <span class="fine">本站为赛事展示站，队伍与选手信息以官方公告为准。</span>
          </div>
        </div>
      </footer>`;
    }
    const bar = document.createElement('div');
    bar.className = 'scroll-progress';
    bar.id = 'scroll-progress';
    document.body.appendChild(bar);
  };

  SPL.bindChrome = function () {
    const header = document.getElementById('site-header');
    const progress = document.getElementById('scroll-progress');
    const onScroll = () => {
      if (header) header.classList.toggle('is-scrolled', window.scrollY > 10);
      if (progress) {
        const max = document.documentElement.scrollHeight - window.innerHeight;
        progress.style.width = max > 0 ? (window.scrollY / max * 100) + '%' : '0%';
      }
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
    const toggle = $('.menu-toggle');
    const mobile = document.getElementById('mobile-nav');
    if (toggle && mobile) {
      toggle.addEventListener('click', () => {
        const open = toggle.classList.toggle('is-open');
        mobile.classList.toggle('is-open', open);
        toggle.setAttribute('aria-expanded', String(open));
        document.body.style.overflow = open ? 'hidden' : '';
      });
      mobile.querySelectorAll('a').forEach(a => a.addEventListener('click', () => {
        toggle.classList.remove('is-open'); mobile.classList.remove('is-open'); document.body.style.overflow = '';
      }));
    }
  };

  SPL.reveal = function (root) {
    const items = $$('.reveal', root || document).filter(el => !el.classList.contains('is-in'));
    if (!('IntersectionObserver' in window)) { items.forEach(el => el.classList.add('is-in')); return; }
    const io = new IntersectionObserver(entries => {
      entries.forEach(ent => {
        if (!ent.isIntersecting) return;
        const el = ent.target;
        el.style.transitionDelay = (el.dataset.delay || 0) + 'ms';
        el.classList.add('is-in');
        io.unobserve(el);
      });
    }, { threshold: .08, rootMargin: '0px 0px -40px 0px' });
    items.forEach(el => io.observe(el));
  };

  SPL.animateBars = function (root) {
    $$('[data-width]', root || document).forEach(el => {
      requestAnimationFrame(() => { el.style.width = el.dataset.width; });
    });
  };

  SPL.setTitle = function (sub) {
    document.title = sub ? `${sub} · SSPU SP.League` : 'SSPU SP.League · 第二届上海第二工业大学麻雀联赛';
  };

  SPL.empty = function (title, text, action) {
    return `<div class="panel" style="padding:44px 24px;text-align:center">
      <div style="font-family:var(--font-serif);font-size:20px;letter-spacing:.08em;margin-bottom:8px">${esc(title)}</div>
      <p class="dim" style="font-size:11px;letter-spacing:.04em">${esc(text || '')}</p>
      ${action ? `<div style="margin-top:18px">${action}</div>` : ''}
    </div>`;
  };

  SPL.pageHead = function (opts) {
    return `<section class="page-head">
      <div class="container">
        <div>
          <div class="eyebrow">${esc(opts.eyebrow || 'SSPU SP.LEAGUE / SEASON 02')}</div>
          <h1 class="page-title"><span class="cn">${esc(opts.cn || '')}</span>${esc(opts.title || '')}</h1>
          ${opts.sub ? `<p class="page-sub">${opts.sub}</p>` : ''}
        </div>
        <div class="page-head-meta">${opts.meta || ''}</div>
      </div>
    </section>`;
  };

  SPL.bindDayAccordions = function (root) {
    $$('[data-acc]', root || document).forEach(btn => {
      btn.addEventListener('click', () => {
        const card = btn.closest('.day-acc');
        if (!card) return;
        card.classList.toggle('is-open');
        btn.setAttribute('aria-expanded', card.classList.contains('is-open') ? 'true' : 'false');
      });
    });
  };

  /* ---------- boot ---------- */
  document.addEventListener('DOMContentLoaded', async function () {
    SPL.injectChrome();
    SPL.bindChrome();
    try {
      await SPL.ready;
    } catch (e) {
      console.error(e);
      const app = document.getElementById('app');
      if (app) app.innerHTML = `<div class="container" style="padding-top:120px"><div class="panel" style="padding:30px"><h2 style="font-family:var(--font-serif)">数据加载失败</h2><p class="muted" style="margin-top:8px;font-size:12px">${esc(e.message)}</p><p class="dim" style="font-size:11px;margin-top:8px">请确认 data/league.js 存在且格式正确。</p></div></div>`;
      return;
    }
    const page = document.body.dataset.page || 'home';
    try {
      if (page === 'admin') {
        if (window.SPL_ADMIN && !window.SPL_ADMIN.isAuthed()) {
          window.SPL_ADMIN.mount();
          return;
        }
        if (SPL.pages.admin) SPL.pages.admin();
      } else if (SPL.pages[page]) {
        SPL.pages[page]();
      }
      SPL.reveal();
      SPL.animateBars();
      document.documentElement.classList.add('is-ready');
    } catch (e) {
      console.error(e);
      const app = document.getElementById('app');
      if (app) app.innerHTML = `<div class="container" style="padding-top:120px"><div class="panel" style="padding:30px"><h2 style="font-family:var(--font-serif)">页面渲染失败</h2><p class="muted" style="margin-top:8px;font-size:12px">${esc(e.message)}</p></div></div>`;
    }
  });
})();
