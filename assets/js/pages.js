/* ============================================================
   SSPU SP.League — page renderers
   ============================================================ */
(function () {
  'use strict';
  const SPL = window.SPL;
  const P = SPL.pages = SPL.pages || {};
  const e = SPL.esc;
  const icon = SPL.icon;
  const meta = () => SPL.meta;

  const state = {
    scheduleStage: null,
    scheduleMonth: 'all',
    standingsStage: null,
    standingsView: 'team',
    openDay: null,
    dataStage: null,
    dataSort: { key: 'pt', dir: -1 },
    dataTeam: 'all'
  };

  const pct = (v, digits) => `${(Number(v) * 100).toFixed(digits == null ? 1 : digits)}%`;
  const team = (id) => SPL.teamMap[id];
  const stageLabel = (s) => SPL.stageName(s);
  const stageEn = (s) => SPL.stageEn(s);

  function teamCard(t, i) {
    return `<a class="team-card reveal" href="team.html?id=${encodeURIComponent(t.id)}" style="--tc:${e(t.color)};--tc2:${e(t.color2)}" data-delay="${i * 45}">
      <div>
        <img class="crest" src="${e(t.logo)}" alt="${e(t.name)} 队徽" loading="lazy"/>
        <div class="en">${e(t.en)}</div>
        <h3>${e(t.name)}</h3>
        <div class="roster">${t.players.map(p => `<span>${e(p.name)}</span>`).join('')}</div>
      </div>
      <div class="card-foot"><span>ROSTER / 04</span><b>查看阵容 →</b></div>
    </a>`;
  }

  function teamMiniRow(t, opts) {
    opts = opts || {};
    return `<a class="mini-team" href="team.html?id=${encodeURIComponent(t.id)}" style="--tc:${e(t.color)}">
      <span class="bar"></span><span>${e(opts.full ? t.name : t.short)}</span>
    </a>`;
  }

  function resultHalfLine(half, label) {
    const pts = SPL.halfPts(half);
    if (!pts.length) return '';
    const sorted = pts.slice().sort((a, b) => a.rank - b.rank);
    return `<div class="half-line">
      <span class="half-label">${e(label)}</span>
      <div class="seat-list">${sorted.map(({ seat, pt, rank }) => {
        const t = team(seat.teamId);
        const p = SPL.playerMap[seat.playerId];
        return `<span class="seat">
          <i class="r r${rank}">${rank}</i>
          <span>${e(p ? p.name : '—')}</span>
          <small style="color:${t ? t.color : 'inherit'}">${e(t ? t.short : '')}</small>
          <span class="pt ${SPL.ptClass(pt)}">${SPL.fmtPt(pt)}</span>
        </span>`;
      }).join('')}</div>
    </div>`;
  }

  function resultDayHtml(day, opts) {
    opts = opts || {};
    const tables = (day.tables || []).map(tb => {
      const r = SPL.resultFor(day.id, tb.no);
      if (!r) return '';
      return `<div class="result-card">
        <div class="result-head"><b>TABLE ${String(tb.no).padStart(2, '0')}</b><span>${(r.halves || []).length} 半庄</span><span class="right">${e(day.date)} ${e(day.time)}</span></div>
        ${(r.halves || []).map((h, i) => resultHalfLine(h, `第 ${i + 1} 半庄`)).join('')}
      </div>`;
    }).filter(Boolean).join('');
    return tables || '';
  }

  function firstDayPreview(day) {
    if (!day) return '';
    return `<div class="result-list">${(day.tables || []).map(tb => {
      const ids = SPL.tableTeamIds(day, tb);
      return `<div class="result-card">
        <div class="result-head"><b>TABLE ${String(tb.no).padStart(2, '0')}</b><span>${e(day.time)}</span><span class="right">${e(day.weekday || SPL.weekdayCN(day.date))}</span></div>
        <div class="half-line"><span class="half-label">对阵</span><div class="seat-list">${ids.map(id => teamMiniRow(team(id), { full: false })).join('') || '<span class="dim tiny">待定</span>'}</div></div>
      </div>`;
    }).join('')}</div>`;
  }

  function countdownMarkup(id) {
    return `<div class="countdown" id="${id}">
      <div class="cd-cell"><b data-cd="d">--</b><span>DAYS</span></div>
      <div class="cd-cell"><b data-cd="h">--</b><span>HRS</span></div>
      <div class="cd-cell"><b data-cd="m">--</b><span>MIN</span></div>
      <div class="cd-cell"><b data-cd="s">--</b><span>SEC</span></div>
    </div>`;
  }

  function mountCountdown() {
    const el = document.getElementById('season-countdown');
    if (!el) return;
    const label = document.getElementById('countdown-label');
    const target = (() => {
      const opening = new Date(meta().opening || '2027-01-15T19:30:00+08:00').getTime();
      if (Date.now() < opening) return { at: opening, text: '距离开幕' };
      const next = SPL.nextMatch();
      if (next && !SPL.stageComplete(next.stage)) return { at: SPL.toDate(next.date, next.time).getTime(), text: '下一比赛日' };
      const final = new Date(meta().finalDate || '2027-04-11T14:00:00+08:00').getTime();
      if (Date.now() < final) return { at: final, text: '距离决赛' };
      return { at: 0, text: 'SEASON 02 · 已结束' };
    })();
    if (label) label.innerHTML = `<span>${target.text}</span><b>${target.text.includes('结束') ? '2027' : 'COUNTDOWN'}</b>`;
    let timer = null;
    const tick = () => {
      if (!target.at) {
        ['d', 'h', 'm', 's'].forEach(k => { const n = el.querySelector(`[data-cd="${k}"]`); if (n) n.textContent = '00'; });
        return;
      }
      const c = SPL.countdown(target.at);
      if (c.done) {
        ['d', 'h', 'm', 's'].forEach(k => { const n = el.querySelector(`[data-cd="${k}"]`); if (n) n.textContent = '00'; });
        if (timer) clearInterval(timer);
        return;
      }
      const vals = { d: c.d, h: c.h, m: c.m, s: c.s };
      Object.keys(vals).forEach(k => {
        const n = el.querySelector(`[data-cd="${k}"]`);
        if (n) n.textContent = String(vals[k]).padStart(2, '0');
      });
    };
    tick();
    timer = setInterval(tick, 1000);
  }

  /* ============================================================
     HOME
     ============================================================ */
  P.home = function () {
    SPL.setTitle('');
    const app = document.getElementById('app');
    const m = meta();
    const stage = SPL.currentStage();
    const rows = SPL.teamStandings(stage === 'final' ? 'final' : stage);
    const fallbackRows = rows.length ? rows : SPL.teamStandings('regular');
    const next = SPL.nextMatch();
    const latest = SPL.latestDay();
    const first = SPL.scheduleFor('regular')[0];
    const teams = SPL.teams;

    const nextTables = next ? (next.tables || []).map(tb => {
      const ids = SPL.tableTeamIds(next, tb);
      const lines = ids.length ? ids.map(id => teamMiniRow(team(id))).join('') : Array.from({ length: 4 }).map(() => '<span class="mini-team dim">待定</span>').join('');
      return `<div class="next-table">
        <div class="t-label"><span>TABLE ${String(tb.no).padStart(2, '0')}</span><b>${tb.halves || (next.stage === 'regular' ? 2 : 1)} 半庄</b></div>
        <div class="t-teams">${lines}</div>
      </div>`;
    }).join('') : '';

    const latestHtml = latest ? resultDayHtml(latest) : `<div class="panel" style="padding:26px">
      <div class="eyebrow no-line" style="margin-bottom:10px">WAITING FOR THE FIRST HAND</div>
      <div style="font-family:var(--font-serif);font-size:23px;letter-spacing:.06em;margin-bottom:7px">等待第一声「和了」</div>
      <p class="muted" style="font-size:11.5px;line-height:1.9;max-width:520px">${e(m.dates)} · ${e(m.venue)}。开幕战对阵如下，赛果将在每个比赛日结束后更新。</p>
      <div style="margin-top:18px">${firstDayPreview(first)}</div>
    </div>`;

    const snapRowsRaw = (fallbackRows.length ? fallbackRows : teams.map((t, i) => ({ team: t, pt: 0, games: 0, rank: i + 1, form: [] })));
    const snapHasGames = snapRowsRaw.some(r => r.games > 0);
    const snapRows = (snapHasGames ? snapRowsRaw.slice(0, 4) : teams.slice(0, 4).map((t, i) => ({ team: t, pt: 0, games: 0, rank: 0, form: [] })));
    const snap = `<div class="snap-table reveal">
      <div class="snap-row head"><span>#</span><span>队伍</span><span class="snap-g">场次</span><span style="text-align:right">PT</span><span style="text-align:right">近 5</span></div>
      ${snapRows.map(r => `<a class="snap-row" href="team.html?id=${encodeURIComponent(r.team.id)}">
        <span class="snap-rank">${snapHasGames ? String(r.position).padStart(2, '0') : '—'}</span>
        <span class="team-cell"><img src="${e(r.team.logo)}" alt=""/><span class="names"><b>${e(r.team.name)}</b><small>${e(r.team.en)}</small></span></span>
        <span class="snap-g">${r.games || 0}</span>
        <span class="snap-pt ${r.pt > 0 ? 'pos' : r.pt < 0 ? 'neg' : ''}">${SPL.fmtPt(r.pt)}</span>
        <span>${SPL.formDots(r.form)}</span>
      </a>`).join('')}
    </div>`;

    const stageRows = SPL.teamStandings(stage);
    const rankLabel = stage === 'regular' ? '常规赛积分榜' : `${stageLabel(stage)}积分榜`;

    app.innerHTML = `
    <section class="hero">
      <div class="hero-ghost" aria-hidden="true">SP</div>
      <div class="hero-grid" aria-hidden="true"></div>
      <div class="hero-inner container wide">
        <div class="hero-copy">
          <div class="hero-edition">
            <span class="edition-badge">第二届</span>
            <span class="kicker">SSPU STUDENT MAHJONG LEAGUE / SEASON 02</span>
          </div>
          <h1>
            <span class="hero-cn">上海第二工业大学 · 麻雀联赛</span>
            <span class="hero-title">SSPU<span class="line-2"><span class="l2-prefix">SP</span><span class="dot">.</span><span class="l2-rest">League</span></span></span>
          </h1>
          <p class="hero-sub">八支队伍，二十一个比赛日，四十二个半庄。<strong>在雀魂比赛场，向顶点出手。</strong><br/>第二届 SSPU SP.League，2027 年 1 月开幕。</p>
          <div class="hero-meta">
            <span class="hero-meta-item">${icon('calendar')}<span>赛期</span>${e(m.dates)}</span>
            <span class="hero-meta-item">${icon('pin')}<span>赛场</span>${e(m.venue)}</span>
            <span class="hero-meta-item">${icon('users')}<span>规模</span>8 队 / 32 人</span>
          </div>
          <div class="hero-actions">
            <a class="btn btn-primary" href="schedule.html">${icon('calendar')}查看赛程</a>
            <a class="btn btn-ghost" href="handbook.html">${icon('list')}赛事手册</a>
            <a class="btn btn-ghost" href="standings.html">${icon('chart')}积分榜</a>
          </div>
          <div class="hero-registration"><span class="reg-dot"></span><b>${e(m.registrationStatus || '报名进行中')}</b><span>QQ 群 <strong>${e(m.qqGroup || '958270146')}</strong></span><span class="hero-reg-sep">官方 Bilibili：${e(m.bilibiliName || 'SSPU麻雀部')}</span></div>
        </div>
        <aside class="season-card">
          <div class="season-card-top">
            <div><div class="season-label">SEASON</div><div class="season-number">02</div></div>
            <div class="season-year"><b>2027</b>JAN — APR<br/>SSPU · SHANGHAI</div>
          </div>
          <div class="countdown-block">
            <div class="countdown-label" id="countdown-label"><span>距离开幕</span><b>COUNTDOWN</b></div>
            ${countdownMarkup('season-countdown')}
          </div>
          <div class="season-venue"><span>VENUE</span><b>${e(m.venue)}</b></div>
          <div class="team-bar-list">
            ${teams.map(t => `<div class="team-bar" style="--tc:${e(t.color)}"><span>${e(t.short)}</span><i></i><b>${e(t.en.split(' ')[0])}</b></div>`).join('')}
          </div>
          <div class="season-card-foot"><span><i class="live-dot"></i>8 CLUBS / ${m.regularMatchDays || 21} MATCHDAYS</span><span>SP.LEAGUE</span></div>
        </aside>
      </div>
      <div class="hero-ticker" aria-hidden="true">
        <div class="ticker-track">
          ${[0, 1].map(() => `<div class="ticker-group">
            <span class="ticker-star">✦</span>
            ${teams.map(t => `<span class="ticker-item" style="--tc:${e(t.color)}"><i></i><b>${e(t.name)}</b>${e(t.en)}</span>`).join('')}
            <span class="ticker-item" style="--tc:var(--gold)"><i></i><b>2027.01.15</b>SEASON KICKOFF</span>
            <span class="ticker-star">✦</span>
          </div>`).join('')}
        </div>
      </div>
    </section>

    <div class="container wide" style="padding-top:44px">
      <section class="stats-strip reveal">
        <div class="stat-cell" data-idx="01"><div class="stat-value">8<small>CLUBS</small></div><div class="stat-label">参赛队伍</div><div class="stat-note">每队 4 名选手，常规赛可轮换</div></div>
        <div class="stat-cell" data-idx="02"><div class="stat-value">32<small>PLAYERS</small></div><div class="stat-label">登记选手</div><div class="stat-note">每场比赛每队 2 个半庄出场位</div></div>
        <div class="stat-cell" data-idx="03"><div class="stat-value">21<small>MATCHDAYS</small></div><div class="stat-label">常规赛比赛日</div><div class="stat-note">周四 / 周五夜场 · 周日双场</div></div>
        <div class="stat-cell" data-idx="04"><div class="stat-value">42<small>HALVES</small></div><div class="stat-label">每队常规赛半庄</div><div class="stat-note">每日 2 桌 × 2 半庄</div></div>
      </section>
    </div>

    <div class="container wide" style="padding-top:22px">
      <div class="home-grid">
        <section class="panel next-match corner reveal">
          <div class="next-top"><span class="label">NEXT MATCHDAY / ${next ? String(next.no).padStart(2, '0') : '—'}</span>${next ? SPL.statusChip(next) : ''}</div>
          ${next ? `<div class="next-body">
            <div class="next-date">
              <div class="d">${String(new Date(next.date + 'T00:00:00+08:00').getDate()).padStart(2, '0')}</div>
              <div class="m">${String(new Date(next.date + 'T00:00:00+08:00').getMonth() + 1).padStart(2, '0')} / 2027</div>
              <div class="w">${e(next.weekday || SPL.weekdayCN(next.date))} · ${e(next.time)}</div>
            </div>
            <div class="next-info">
              <h3>${e(next.label)}${next.stage !== 'regular' ? ` · ${e(stageLabel(next.stage))}` : ''}</h3>
              <div class="time">${e(next.slot || '')} · ${e(meta().venue)}</div>
              <div class="next-tables">${nextTables}</div>
            </div>
          </div>` : `<div class="empty-row">赛程待公布</div>`}
          <div style="padding:0 22px 18px"><a class="btn btn-sm btn-ghost" href="schedule.html">完整赛程 ${icon('arrow')}</a></div>
        </section>
        <aside class="panel side-card reveal" data-delay="100">
          <div class="quote-mark">“</div>
          <div class="big">不是每一手都能和牌，<br/>但每一手都可以<em>逼近顶点</em>。</div>
          <div class="foot"><span>SSPU SP.LEAGUE · SEASON 02</span><a href="handbook.html" style="color:var(--gold)">阅读手册 →</a></div>
        </aside>
      </div>
    </div>

    <section class="page-section">
      <div class="container wide">
        <div class="section-head">
          <h2><small>STANDINGS / 积分</small>${rankLabel}</h2>
          <a class="more" href="standings.html">完整积分榜 ${icon('arrow')}</a>
        </div>
        ${snap}
        <p class="dim" style="font-size:10px;margin-top:10px;letter-spacing:.04em">常规赛前 6 名进入半决赛；半决赛前 4 名进入决赛。积分按每半庄结算，阶段之间折半继承。</p>
      </div>
    </section>

    <section class="page-section">
      <div class="container wide">
        <div class="section-head">
          <h2><small>LATEST RESULTS / 赛果</small>最新赛果</h2>
          <a class="more" href="standings.html">全部对局 ${icon('arrow')}</a>
        </div>
        ${latestHtml}
      </div>
    </section>

    ${(function () {
      const ch = teams.find(t => t.name === m.previousChampion) || (m.previousChampionName ? {
        name: m.previousChampionName,
        color: m.previousChampionColor || '#D9B05F',
        logo: m.previousChampionLogo || 'assets/archive/t1.png'
      } : null);
      if (!ch) return '';
      return `<div class="container wide" style="padding-top:0;padding-bottom:10px">
        <a class="champion-strip reveal" href="archive.html" style="--tc:${e(ch.color)}">
          <div class="cs-label"><span>DEFENDING CHAMPION</span><b>2025-26 / 第一届</b></div>
          <img src="${e(ch.logo)}" alt=""/>
          <div class="cs-name"><b>${e(ch.name)}</b><small>首届冠军 · 169.8 FINAL PT</small></div>
          <span class="cs-link">查看往届记录 ${icon('arrow')}</span>
        </a>
      </div>`;
    })()}

    <section class="page-section">
      <div class="container wide">
        <div class="section-head">
          <h2><small>FORMAT / 赛制</small>从常规赛，到顶点</h2>
          <span class="kicker">THREE STAGES · ONE CHAMPION</span>
        </div>
        <div class="format-grid reveal">
          <div class="format-step"><div class="big-num">01</div><div class="step-no">STAGE 01</div><h3>常规赛</h3><div class="en">REGULAR SEASON</div><p>8 队进行 ${m.regularMatchDays || 21} 个比赛日。每个比赛日 2 桌同时进行，每桌 2 个半庄；每队每日 2 个半庄，半庄之间可以换人。常规赛结束，前 6 名进入半决赛。</p></div>
          <div class="format-step"><div class="big-num">02</div><div class="step-no">STAGE 02</div><h3>半决赛</h3><div class="en">SEMIFINAL · 6 → 4</div><p>常规赛积分折半带入。6 队单桌轮转，每半庄 4 队出战；每队进行 ${m.semifinalHalves || 16} 个半庄，总积分前 4 名晋级决赛，积分再次折半带入决赛。</p></div>
          <div class="format-step"><div class="big-num">03</div><div class="step-no">STAGE 03</div><h3>决赛</h3><div class="en">GRAND FINAL · 4 → 1</div><p>4 强同场，每队进行 ${m.finalHalves || 12} 个半庄。总积分最高者加冕第二届 SSPU SP.League 冠军；同分依次比较一位数、二位数与直接对局。</p></div>
        </div>
      </div>
    </section>

    <section class="page-section">
      <div class="container wide">
        <div class="section-head">
          <h2><small>CLUBS / 队伍</small>八支队伍</h2>
          <a class="more" href="teams.html">全部阵容 ${icon('arrow')}</a>
        </div>
        <div class="team-grid">${teams.map(teamCard).join('')}</div>
      </div>
    </section>

    <section class="closing-section">
      <div class="container wide">
        <div class="closing-inner reveal">
          <div class="eyebrow">SEASON 02 · AIM FOR THE TOP</div>
          <h2>向顶点，<em>出手。</em></h2>
          <p>第二届 SSPU SP.League。牌桌之上，没有退路，只有下一手。</p>
          <div class="btn-row"><a class="btn btn-primary" href="handbook.html">${icon('list')}阅读赛事手册</a><a class="btn btn-ghost" href="teams.html">${icon('users')}认识八支队伍</a></div>
        </div>
      </div>
    </section>`;

    mountCountdown();
    SPL.reveal(app);
  };

  /* ============================================================
     SCHEDULE
     ============================================================ */
  function mondayOf(dateStr) {
    const d = new Date(dateStr + 'T00:00:00+08:00');
    const day = (d.getDay() + 6) % 7;
    d.setDate(d.getDate() - day);
    return d;
  }
  function weekKey(dateStr) {
    const d = mondayOf(dateStr);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }
  function weekRange(dateStr) {
    const d = mondayOf(dateStr);
    const end = new Date(d); end.setDate(d.getDate() + 6);
    const fmt = x => `${String(x.getMonth() + 1).padStart(2, '0')}.${String(x.getDate()).padStart(2, '0')}`;
    return `${fmt(d)} — ${fmt(end)}`;
  }

  function scheduleDetail(entry) {
    return `<div class="detail-grid">${(entry.tables || []).map(tb => {
      const ids = SPL.tableTeamIds(entry, tb);
      const r = SPL.resultFor(entry.id, tb.no);
      const halves = r ? r.halves : [];
      return `<div class="detail-table">
        <h4>TABLE ${String(tb.no).padStart(2, '0')} / ${tb.halves || 1} 半庄</h4>
        ${halves.length ? halves.map((h, i) => {
          const pts = SPL.halfPts(h).slice().sort((a, b) => a.rank - b.rank);
          return `<div class="detail-half"><div class="dh-head"><span>第 ${i + 1} 半庄</span><span>${e(entry.time)}</span></div>
            ${pts.map(({ seat, pt, rank }) => {
              const t = team(seat.teamId); const p = SPL.playerMap[seat.playerId];
              return `<div class="detail-seat"><span class="r">${rank}</span><span>${e(p ? p.name : '—')} <small style="color:${t ? t.color : 'inherit'}">${e(t ? t.short : '')}</small></span><span class="sc">${SPL.fmtScore(seat.score)}</span><span class="pt ${SPL.ptClass(pt)}">${SPL.fmtPt(pt)}</span></div>`;
            }).join('')}
          </div>`;
        }).join('') : `<div class="detail-half"><div class="dh-head"><span>阵容待定</span><span>TABLE ${String(tb.no).padStart(2, '0')}</span></div>
          ${ids.map(id => `<div class="detail-seat"><span class="r">—</span><span>${e(team(id).name)}</span><span class="sc">—</span><span class="pt dim">—</span></div>`).join('') || '<div class="detail-seat dim">对阵待定</div>'}
        </div>`}
      </div>`;
    }).join('')}</div>`;
  }

  function dayCard(entry, isOpen) {
    const tables = (entry.tables || []).map(tb => {
      const ids = SPL.tableTeamIds(entry, tb);
      return `<div class="day-table">
        <div class="dt-label"><span>TABLE ${String(tb.no).padStart(2, '0')}</span><span>${ids.length ? '4 队' : '待定'}</span></div>
        <div class="dt-teams">${ids.length ? ids.map(id => `<span class="dt-team" style="--tc:${e(team(id).color)}"><i></i>${e(team(id).short)}</span>`).join('') : '<span class="dt-team dim">对阵待定</span>'}</div>
      </div>`;
    }).join('');
    return `<article class="day-card ${isOpen ? 'is-open' : ''}" data-day-card="${e(entry.id)}">
      <div class="day-main" data-day-toggle="${e(entry.id)}" role="button" tabindex="0" aria-expanded="${isOpen ? 'true' : 'false'}">
        <div class="day-date"><b>${e(entry.date.slice(8, 10))}</b><div><span>${e(entry.date.slice(5, 7))}月</span><span class="wd">${e(entry.weekday || SPL.weekdayCN(entry.date))}</span></div></div>
        <div class="day-slot"><b>${e(entry.time)}</b>${e(entry.slot || '')}</div>
        <div class="day-tables ${(entry.tables || []).length > 2 ? 'four' : ''}">${tables}</div>
        <div class="day-status">${SPL.statusChip(entry)}</div>
        <button class="day-toggle" aria-label="展开">${icon('chevron')}</button>
      </div>
      <div class="day-detail">${scheduleDetail(entry)}</div>
    </article>`;
  }

  function knockoutCard(stage, label, en, desc) {
    const entries = SPL.scheduleFor(stage);
    const first = entries[0];
    if (!first) return '';
    const last = entries[entries.length - 1];
    const isSemi = stage === 'semifinal';
    const ids = isSemi ? SPL.participants('semifinal') : SPL.participants('final');
    const seedRows = isSemi ? SPL.teamStandings('regular') : SPL.teamStandings('semifinal');
    const seedMap = {};
    seedRows.forEach(r => { seedMap[r.team.id] = r.games > 0 ? r.rank : 0; });
    const perTeam = isSemi ? (meta().semifinalHalves || 16) : (meta().finalHalves || 12);
    const teamCount = isSemi ? 6 : 4;
    return `<div class="ko-card reveal" data-en="${e(en)}">
      <div class="ko-label">${e(en)}</div>
      <h3>${e(label)}</h3>
      <div class="ko-meta">${e(first.date.replace(/-/g, '.'))}${first.date !== last.date ? ' — ' + e(last.date.replace(/-/g, '.')) : ''} · ${teamCount} 队 · 每队 ${perTeam} 半庄</div>
      <div class="ko-table">${ids.length ? ids.map(id => `<div class="ko-team"><img src="${e(team(id).logo)}" alt=""/><span>${e(team(id).name)}</span><span class="ko-seed">${seedMap[id] ? 'SEED ' + String(seedMap[id]).padStart(2, '0') : 'SEED —'}</span></div>`).join('') : `<div class="ko-empty">${e(desc)}</div>`}</div>
      ${ids.length ? `<div class="ko-meta" style="margin:10px 0 0;font-size:9px">${isSemi ? '单桌轮转 · 每半庄 4 队出战' : '4 强同场 · 每半庄 4 队'}</div>` : ''}
    </div>`;
  }

  P.schedule = function () {
    SPL.setTitle('赛程');
    const app = document.getElementById('app');
    const m = meta();
    const current = SPL.currentStage();
    let stage = state.scheduleStage || (current === 'regular' ? 'regular' : current);
    let month = state.scheduleMonth || 'all';
    if (!['regular', 'semifinal', 'final', 'all'].includes(stage)) stage = 'all';

    const months = Array.from(new Set(SPL.schedule.map(x => x.date.slice(0, 7)))).sort();
    const filtered = SPL.schedule.filter(x => (stage === 'all' || x.stage === stage) && (month === 'all' || x.date.startsWith(month)));
    const groups = {};
    filtered.forEach(x => { const k = weekKey(x.date); if (!groups[k]) groups[k] = []; groups[k].push(x); });
    const groupKeys = Object.keys(groups).sort();
    const weekIndex = {};
    Array.from(new Set(SPL.schedule.map(x => weekKey(x.date)))).sort().forEach((k, i) => { weekIndex[k] = i + 1; });

    const weeks = groupKeys.map(k => {
      const list = groups[k];
      return `<div class="week-block">
        <div class="week-head"><span class="w-no">WEEK ${String(weekIndex[k]).padStart(2, '0')}</span><span class="w-date">${weekRange(list[0].date)}</span><span class="w-line"></span><span class="w-date">${list.length} MATCHDAY${list.length > 1 ? 'S' : ''}</span></div>
        ${list.map(x => dayCard(x, state.openDay === x.id)).join('')}
      </div>`;
    }).join('');

    const regularCount = SPL.scheduleFor('regular').length;

    app.innerHTML = `
    ${SPL.pageHead({
      eyebrow: 'SSPU SP.LEAGUE / SEASON 02',
      cn: 'SCHEDULE',
      title: '赛程',
      sub: `常规赛 ${regularCount} 个比赛日，沿用第一届周节奏：周四、周五夜场，周日午场与夜场双场；首周与收官周相应调整。每个比赛日 2 桌同时进行，每桌 2 个半庄；半庄之间可以换人。`,
      meta: `<span class="chip">${icon('calendar')} ${e(m.dates)}</span><span class="chip">${icon('pin')} ${e(m.venue)}</span><span class="chip draft">赛程已定档</span>`
    })}
    <div class="page-section tight"><div class="container wide">
      <div class="filter-bar">
        ${[['all', '全部'], ['regular', '常规赛'], ['semifinal', '半决赛'], ['final', '决赛']].map(([k, label]) => `<button class="filter-btn ${stage === k ? 'is-active' : ''}" data-sched-stage="${k}">${label}${k === 'regular' ? `<span class="dim" style="margin-left:6px">${regularCount}</span>` : ''}</button>`).join('')}
        <span class="filter-spacer"></span>
        <div class="legend"><span><i style="background:var(--gold)"></i>今日</span><span><i style="background:var(--green)"></i>已完赛</span><span><i style="background:#343b46"></i>未开始</span></div>
      </div>
      <div class="filter-bar" style="margin-top:-10px">
        ${[['all', '全部月份'], ...months.map(x => [x, `${Number(x.slice(5))} 月`])].map(([k, label]) => `<button class="filter-btn ${month === k ? 'is-active' : ''}" data-sched-month="${k}" style="font-size:10px">${label}</button>`).join('')}
      </div>
      ${weeks || SPL.empty('没有符合条件的比赛日', '试试切换阶段或月份。')}
    </div></div>

    <div class="page-section"><div class="container wide">
      <div class="section-head"><h2><small>KNOCKOUT / 淘汰赛</small>半决赛与决赛</h2><span class="kicker">WIN OR GO HOME</span></div>
      <div class="ko-grid">
        ${knockoutCard('semifinal', '半决赛', 'SEMIFINAL', '常规赛结束后，前 6 名进入半决赛')}
        ${knockoutCard('final', '决赛', 'GRAND FINAL', '半决赛结束后，前 4 名进入决赛')}
      </div>
      <p class="dim" style="font-size:10px;margin-top:12px;line-height:1.8">半决赛 6 队单桌轮转，每半庄 4 队出战，每队 16 个半庄；决赛 4 强同场，每队 12 个半庄。淘汰赛同样采用 25000 点返点与 +45 / +5 / −15 / −35 顺位马点。</p>
    </div></div>`;

    app.querySelectorAll('[data-sched-stage]').forEach(btn => {
      btn.addEventListener('click', () => { state.scheduleStage = btn.dataset.schedStage; P.schedule(); });
    });
    app.querySelectorAll('[data-sched-month]').forEach(btn => {
      btn.addEventListener('click', () => { state.scheduleMonth = btn.dataset.schedMonth; P.schedule(); });
    });
    app.querySelectorAll('[data-day-toggle]').forEach(btn => {
      const toggle = () => {
        const card = btn.closest('.day-card');
        const open = card.classList.toggle('is-open');
        btn.setAttribute('aria-expanded', open ? 'true' : 'false');
        state.openDay = open ? btn.dataset.dayToggle : null;
      };
      btn.addEventListener('click', toggle);
      btn.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); toggle(); } });
    });
    SPL.reveal(app);
  };

  /* ============================================================
     STANDINGS
     ============================================================ */
  function stageTabsHtml(active, type) {
    return `<div class="stage-tabs">${['regular', 'semifinal', 'final'].map(k =>
      `<button class="stage-tab ${active === k ? 'is-active' : ''}" data-${type}-tab="${k}">${stageLabel(k)}</button>`).join('')}</div>`;
  }

  function teamExpected(stage) {
    if (stage === 'regular') return (meta().regularMatchDays || 21) * (meta().halvesPerDay || 2);
    if (stage === 'semifinal') return meta().semifinalHalves || 16;
    return meta().finalHalves || 12;
  }

  function gapText(v) {
    return v == null ? '—' : (v < 0 ? '−' : '') + Math.abs(v).toFixed(1);
  }

  function teamStandingsTable(rows, stage) {
    const isNonReg = stage !== 'regular';
    if (!rows.length) {
      return SPL.empty(stage === 'final' ? '决赛席位待定' : '暂无积分数据', stage === 'final' ? '半决赛结束后，前四名将进入决赛。' : '录入第一场赛果后，积分榜会自动更新。');
    }
    const cut = stage === 'regular' ? (meta().advanceFromRegular || 6) : stage === 'semifinal' ? (meta().advanceFromSemifinal || 4) : 0;
    const anyGames = rows.some(r => r.games > 0);
    const expected = teamExpected(stage);
    const gaps = rows.map((r, i) => {
      const gap = anyGames && i > 0 ? rows[i - 1].pt - r.pt : null;
      let cutGap = null;
      if (cut && anyGames && rows.length > cut) {
        const line = rows[cut - 1].pt;
        cutGap = r.pt - line;
      }
      return { gap, cutGap };
    });
    const colCount = 10 + (isNonReg ? 1 : 0);
    return `<div class="stand-table-wrap team-stand-wrap"><table class="stand-table team-table">
      <thead><tr><th>顺位</th><th>队伍</th><th class="r">总积分</th><th class="c">对局数</th>${isNonReg ? '<th class="r">继承</th>' : ''}<th class="c">1位</th><th class="c">2位</th><th class="c">3位</th><th class="c">4位</th><th class="r">积分差</th><th class="r">晋级线差</th></tr></thead>
      <tbody>
        ${rows.map((r, i) => {
          const delta = SPL.rankDelta(stage, r.team.id);
          return `<tr class="${cut && i === cut - 1 ? 'is-cut' : ''}">
            <td><span class="rank-cell"><span class="rank-num">${anyGames ? String(r.position).padStart(2, '0') : '—'}</span>${anyGames && delta ? `<span class="rank-delta ${delta > 0 ? 'up' : 'down'}">${delta > 0 ? '▲' : '▼'}${Math.abs(delta)}</span>` : (anyGames ? '<span class="rank-delta flat">—</span>' : '')}</span></td>
            <td><a class="stand-team" href="team.html?id=${encodeURIComponent(r.team.id)}"><img src="${e(r.team.logo)}" alt=""/><span><b>${e(r.team.name)}${r.isChampion ? '<span class="champion-tag">CHAMPION</span>' : ''}</b><small>${e(r.team.en)}</small></span></a></td>
            <td class="pt ${r.pt > 0 ? 'pos' : r.pt < 0 ? 'neg' : ''}">${SPL.fmtPt(r.pt)}</td>
            <td class="games">${r.games}/${expected}</td>
            ${isNonReg ? `<td class="base">${SPL.fmtPt(r.base)}</td>` : ''}
            <td class="pcell">${r.firsts}</td>
            <td class="pcell">${r.seconds}</td>
            <td class="pcell">${r.thirds}</td>
            <td class="pcell">${r.fourths}</td>
            <td class="num-cell">${gapText(gaps[i].gap)}</td>
            <td class="num-cell ${gaps[i].cutGap != null && gaps[i].cutGap < 0 ? 'neg' : ''}">${gapText(gaps[i].cutGap)}</td>
          </tr>${cut && anyGames && i === cut - 1 ? `<tr><td colspan="${colCount}" class="cut-label">${stage === 'regular' ? '晋级线 / 前六名进入半决赛' : '晋级线 / 前四名进入决赛'}</td></tr>` : ''}`;
        }).join('')}
      </tbody>
    </table></div>
    <div class="mobile-stand">${rows.map((r, i) => `<a class="ms-row" href="team.html?id=${encodeURIComponent(r.team.id)}">
      <span class="ms-rank">${anyGames ? String(r.position).padStart(2, '0') : '—'}</span>
      <img src="${e(r.team.logo)}" alt=""/>
      <span class="ms-team"><b>${e(r.team.name)}${r.isChampion ? ' <em>CHAMPION</em>' : ''}</b><small>${e(r.team.en)} · ${r.games}/${expected} 半庄 · ${r.firsts} 一位 / ${r.fourths} 四位</small><small class="ms-gap">积分差 ${gapText(gaps[i].gap)} · 晋级线 ${gapText(gaps[i].cutGap)}</small></span>
      <span class="ms-right"><b class="${r.pt > 0 ? 'pos' : r.pt < 0 ? 'neg' : ''}">${SPL.fmtPt(r.pt)}</b><span class="form-dots">${SPL.formDots(r.form, 3)}</span></span>
    </a>`).join('')}</div>`;
  }

  function playerStandingsTable(rows) {
    if (!rows.length) return SPL.empty('暂无个人数据', '赛果录入后，个人积分榜会随半庄结算自动生成。');
    return `<div class="stand-table-wrap player-stand-wrap"><table class="stand-table player-table s2-player-table">
      <thead><tr><th>顺位</th><th>选手</th><th>队伍</th><th class="r">总积分</th><th class="r">素点</th><th class="c">对局数</th><th class="r">平均顺位</th><th class="c">1位</th><th class="c">2位</th><th class="c">3位</th><th class="c">4位</th><th class="r">Top率</th><th class="r">连对率</th><th class="r">避四率</th><th class="r">最高得点</th></tr></thead>
      <tbody>${rows.map(r => `<tr>
        <td><span class="rank-cell"><span class="rank-num">${String(r.position).padStart(2, '0')}</span></span></td>
        <td><a class="player-name" href="team.html?id=${encodeURIComponent(r.team.id)}"><img src="${e(r.player.avatar)}" alt="" loading="lazy"/><span><b>${e(r.player.name)}${r.player.role === 'captain' ? '<span class="cap">C</span>' : ''}</b><small>${e(r.player.en || '')}</small></span></a></td>
        <td><a class="stand-team" href="team.html?id=${encodeURIComponent(r.team.id)}" style="min-width:0"><span><b style="font-size:11px">${e(r.team.short)}</b><small>${e(r.team.en.split(' ')[0])}</small></span></a></td>
        <td class="pt ${r.pt > 0 ? 'pos' : r.pt < 0 ? 'neg' : ''}">${SPL.fmtPt(r.pt)}</td>
        <td class="num-cell">${r.raw > 0 ? '+' : ''}${r.raw.toFixed(1)}</td>
        <td class="pcell">${r.games}</td>
        <td class="pcell">${r.avgRank.toFixed(2)}</td>
        <td class="pcell">${r.firsts}</td>
        <td class="pcell">${r.seconds}</td>
        <td class="pcell">${r.thirds}</td>
        <td class="pcell">${r.fourths}</td>
        <td class="pcell">${pct(r.winRate)}</td>
        <td class="pcell">${pct(r.rentaiRate)}</td>
        <td class="pcell">${pct(r.avoidRate)}</td>
        <td class="num-cell">${r.best != null ? r.best.toLocaleString('en-US') : '—'}</td>
      </tr>`).join('')}</tbody>
    </table></div>
    <div class="mobile-stand">${rows.map(r => `<a class="ms-row" href="team.html?id=${encodeURIComponent(r.team.id)}">
      <span class="ms-rank">${String(r.position).padStart(2, '0')}</span>
      <img class="ms-avatar" src="${e(r.player.avatar)}" alt=""/>
      <span class="ms-team"><b>${e(r.player.name)}</b><small>${e(r.team.short)} · ${r.games} 半庄 · 素点 ${r.raw > 0 ? '+' : ''}${r.raw.toFixed(1)}</small><small class="ms-gap">Top ${pct(r.winRate)} · 连对 ${pct(r.rentaiRate)} · 最高 ${r.best != null ? r.best.toLocaleString('en-US') : '—'}</small></span>
      <span class="ms-right"><b class="${r.pt > 0 ? 'pos' : r.pt < 0 ? 'neg' : ''}">${SPL.fmtPt(r.pt)}</b><span class="dim tiny">平均 ${r.avgRank.toFixed(2)}</span></span>
    </a>`).join('')}</div>`;
  }

  function resultsSection(stage) {
    const days = SPL.scheduleFor(stage).filter(d => (d.tables || []).some(tb => SPL.resultFor(d.id, tb.no)));
    if (!days.length) return `<div class="results-head"><div><h2>对局结果</h2><p>点击比赛日展开每桌、每个半庄的详细赛果。</p></div></div>${SPL.empty('暂无已录入赛果', '比赛日结束后，赛务组会在此更新。')}`;
    const latest = days[days.length - 1];
    const open = state.openDay == null ? latest.id : state.openDay;
    return `<div class="results-head"><div><h2>对局结果</h2><p>点击比赛日展开每桌、每个半庄的详细赛果。</p></div><span class="kicker">${days.length} MATCHDAYS RECORDED</span></div>
      ${days.slice().reverse().map(d => `<div class="day-acc ${open === d.id ? 'is-open' : ''}">
        <button class="day-acc-head" data-acc aria-expanded="${open === d.id ? 'true' : 'false'}">
          <b>${e(d.label)}</b><span>${e(d.date)} ${e(d.time)} · ${e(meta().venue)}</span>
          <span class="chip done" style="margin-left:auto">${d.stage === 'regular' ? `${(d.tables || []).length} 桌` : 'KNOCKOUT'}</span>
          <span class="chev">${icon('chevron')}</span>
        </button>
        <div class="day-acc-body"><div class="acc-tables">${(d.tables || []).map(tb => {
          const r = SPL.resultFor(d.id, tb.no);
          if (!r) return '';
          return `<div class="acc-table"><div class="at-head"><span>TABLE ${String(tb.no).padStart(2, '0')}</span><span>${e(d.time)}</span></div>
            ${(r.halves || []).map((h, i) => {
              const pts = SPL.halfPts(h).slice().sort((a, b) => a.rank - b.rank);
              return `<div class="acc-half"><div class="ah-head">第 ${i + 1} 半庄</div>
                ${pts.map(({ seat, pt, rank }) => { const p = SPL.playerMap[seat.playerId]; const t = team(seat.teamId); return `<div class="acc-seat"><span class="r">${rank}</span><span>${e(p ? p.name : '—')} <small style="color:${t ? t.color : 'inherit'}">${e(t ? t.short : '')}</small></span><span class="sc">${SPL.fmtScore(seat.score)}</span><span class="pt ${SPL.ptClass(pt)}">${SPL.fmtPt(pt)}</span></div>`; }).join('')}
              </div>`;
            }).join('')}
          </div>`;
        }).join('')}</div></div>
      </div>`).join('')}`;
  }

  P.standings = function () {
    SPL.setTitle('积分榜');
    const app = document.getElementById('app');
    const params = new URLSearchParams(location.search);
    const requestedStage = params.get('stage');
    const requestedView = params.get('view');
    if (['regular', 'semifinal', 'final'].includes(requestedStage)) state.standingsStage = requestedStage;
    if (requestedView === 'player' || requestedView === 'team') state.standingsView = requestedView;
    const stage = state.standingsStage || SPL.currentStage();
    const view = state.standingsView || 'team';
    const rows = SPL.teamStandings(stage);
    const playerRows = view === 'player' ? SPL.playerStandings(stage) : [];
    const progress = SPL.stageProgress(stage);
    const note = {
      regular: '每半庄按点数与顺位马点结算：PT =（点数 − 25000）÷ 1000 + 顺位马点。21 个比赛日后，前 6 名进入半决赛；每队常规赛 42 个半庄。',
      semifinal: `常规赛积分按 ${Math.round(meta().carryRatio * 100)}% 带入半决赛。6 队单桌轮转，每半庄 4 队出战；每队 ${meta().semifinalHalves || 16} 个半庄，总积分前 4 名晋级决赛。`,
      final: `半决赛积分按 ${Math.round(meta().carryRatio * 100)}% 带入决赛。4 强同场，每队 ${meta().finalHalves || 12} 个半庄，总积分最高者夺冠。`
    }[stage];

    app.innerHTML = `
    ${SPL.pageHead({
      eyebrow: 'SSPU SP.LEAGUE / SEASON 02',
      cn: 'STANDINGS',
      title: '积分榜',
      sub: note,
      meta: `<span class="chip ${progress.complete ? 'done' : 'draft'}">${progress.done} / ${progress.expected} 桌次</span><span class="chip">PT =（点数 − 25000）÷ 1000 + 马点</span>`
    })}
    <div class="page-section tight"><div class="container wide">
      <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap">
        ${stageTabsHtml(stage, 'standings')}
        <span class="kicker">${stageEn(stage)} · ${rows.length ? rows.length : '—'} TEAMS</span>
      </div>
      <div class="view-tabs">
        <button class="view-tab ${view === 'team' ? 'is-active' : ''}" data-view-tab="team">队伍积分榜</button>
        <button class="view-tab ${view === 'player' ? 'is-active' : ''}" data-view-tab="player">个人积分榜</button>
      </div>
      <p class="stand-note">${e(note)}${view === 'player' ? ' 个人榜统计该阶段每名选手全部出场半庄；素点为（点数 − 25000）÷ 1000 的累计，Top 率为一位率，连对率为一 / 二位率，避四率为非四位率。' : ' 场次为该阶段队伍半庄数；积分差为与上一名的差距，晋级线差为与晋级线的差距。'}</p>
      ${view === 'team' ? teamStandingsTable(rows, stage) : playerStandingsTable(playerRows)}
      ${!rows.some(r => r.games > 0) ? '<p class="dim" style="font-size:11px;margin-top:10px;color:var(--gold-soft)">尚未录入任何半庄，名次与数据将在首个比赛日后更新。</p>' : ''}
      <p class="dim" style="font-size:10px;margin-top:10px;line-height:1.8">同分时依次比较：一位数 → 二位数 → 直接对局 PT → 队伍名称。常规赛积分与淘汰赛继承均保留 1 位小数。${meta().minGames ? ` 每名选手常规赛至少出场 ${meta().minGames} 个半庄。` : ''}</p>
    </div></div>
    <div class="page-section"><div class="container wide">${resultsSection(stage)}</div></div>`;

    app.querySelectorAll('[data-standings-tab]').forEach(btn => btn.addEventListener('click', () => { state.standingsStage = btn.dataset.standingsTab; state.openDay = null; P.standings(); }));
    app.querySelectorAll('[data-view-tab]').forEach(btn => btn.addEventListener('click', () => { state.standingsView = btn.dataset.viewTab; P.standings(); }));
    SPL.bindDayAccordions(app);
    SPL.reveal(app);
  };

  /* ============================================================
     DATA
     ============================================================ */
  const SORT_COLS = [
    ['rank', '#'], ['player', '选手'], ['team', '队伍'], ['games', 'G'], ['pt', 'PT'],
    ['firsts', '1位'], ['rentai', '连对'], ['avoid', '避四'], ['avg', '平均'], ['best', '最高']
  ];
  const sortVal = (r, key) => {
    if (key === 'player') return r.player.name;
    if (key === 'team') return r.team.short;
    if (key === 'rentai') return r.rentaiRate;
    if (key === 'avoid') return r.avoidRate;
    if (key === 'avg') return r.avgRank;
    return r[key];
  };

  function leaderCard(label, en, player, value, sub, color) {
    if (!player) {
      return `<div class="leader-card" style="--tc:${color || '#343b46'}"><div class="lc-label">${e(label)}</div><div class="lc-main"><div><h3>—</h3><p>${e(en)}</p></div></div><div class="lc-value">—</div><div class="lc-sub">等待第一位领跑者</div></div>`;
    }
    return `<div class="leader-card" style="--tc:${e(player.team.color)}">
      <div class="lc-label">${e(label)}</div>
      <div class="lc-main"><img src="${e(player.player.avatar)}" alt=""/><div><h3>${e(player.player.name)}</h3><p>${e(player.team.name)} · ${e(en)}</p></div></div>
      <div class="lc-value">${value}<small>${e(sub)}</small></div>
    </div>`;
  }

  function dataTable(rows, sort) {
    if (!rows.length) return SPL.empty('暂无选手数据', '录入赛果后，这里会自动汇总每名选手的半庄数、PT、一位率与平均顺位。');
    const sorted = rows.slice().sort((a, b) => {
      const av = sortVal(a, sort.key), bv = sortVal(b, sort.key);
      if (typeof av === 'string') return sort.dir * av.localeCompare(bv, 'zh-CN');
      return sort.dir * (av - bv);
    });
    return `<div class="stand-table-wrap data-table-wrap"><table class="stand-table player-table">
      <thead><tr>${SORT_COLS.map(([k, label], i) => `<th class="${i === 0 ? '' : i <= 2 ? '' : k === 'pt' || k === 'best' ? 'r' : 'c'}">
        <button class="sort-btn ${sort.key === k ? 'is-active' : ''}" data-sort="${k}">${label}${sort.key === k ? `<span class="arr">${sort.dir < 0 ? '▼' : '▲'}</span>` : '<span class="arr">↕</span>'}</button>
      </th>`).join('')}</tr></thead>
      <tbody>${sorted.map((r, i) => `<tr>
        <td><span class="rank-cell"><span class="rank-num">${String(i + 1).padStart(2, '0')}</span></span></td>
        <td><a class="player-name" href="team.html?id=${encodeURIComponent(r.team.id)}"><img src="${e(r.player.avatar)}" alt="" loading="lazy"/><span><b>${e(r.player.name)}${r.player.role === 'captain' ? '<span class="cap">C</span>' : ''}</b><small>${e(r.player.en || '')}</small></span></a></td>
        <td><a class="stand-team" href="team.html?id=${encodeURIComponent(r.team.id)}" style="min-width:0"><span><b style="font-size:11px">${e(r.team.short)}</b><small>${e(r.team.en.split(' ')[0])}</small></span></a></td>
        <td class="pcell">${r.games}</td>
        <td class="pcell strong ${r.pt > 0 ? 'pos' : r.pt < 0 ? 'neg' : ''}">${SPL.fmtPt(r.pt)}</td>
        <td class="pcell">${r.firsts}</td>
        <td class="pcell">${pct(r.rentaiRate)}</td>
        <td class="pcell">${pct(r.avoidRate)}</td>
        <td class="pcell">${r.avgRank.toFixed(2)}</td>
        <td class="pcell">${r.best ? SPL.fmtScore(r.best) : '—'}</td>
      </tr>`).join('')}</tbody>
    </table></div>
    <div class="mobile-stand">${sorted.map((r, i) => `<a class="ms-row" href="team.html?id=${encodeURIComponent(r.team.id)}">
      <span class="ms-rank">${String(i + 1).padStart(2, '0')}</span>
      <img src="${e(r.player.avatar)}" alt=""/>
      <span class="ms-team"><b>${e(r.player.name)}${r.player.role === 'captain' ? '<em>C</em>' : ''}</b><small>${e(r.team.short)} · ${r.games} 半庄 · ${r.firsts} 一位</small></span>
      <span class="ms-right"><b class="${SPL.ptClass(r.pt)}">${SPL.fmtPt(r.pt)}</b><span>AVG ${r.avgRank.toFixed(2)}</span></span>
    </a>`).join('')}</div>`;
  }

  P.data = function () {
    SPL.setTitle('选手数据');
    const app = document.getElementById('app');
    const stage = state.dataStage || SPL.currentStage();
    const allRows = SPL.playerStandings(stage);
    const teamRows = SPL.teamStandings(stage);
    const rows = allRows.filter(r => state.dataTeam === 'all' || r.team.id === state.dataTeam);
    const top = allRows[0];
    const mostFirst = allRows.slice().sort((a, b) => b.firsts - a.firsts || b.pt - a.pt)[0];
    const avgPool = allRows.filter(r => r.games >= 4);
    const bestAvg = (avgPool.length ? avgPool : allRows).slice().sort((a, b) => a.avgRank - b.avgRank)[0];
    const maxAbs = Math.max.apply(null, [1].concat(teamRows.map(r => Math.abs(r.pt))));

    app.innerHTML = `
    ${SPL.pageHead({
      eyebrow: 'SSPU SP.LEAGUE / SEASON 02',
      cn: 'DATA',
      title: '选手数据',
      sub: '从每个半庄的点数与顺位，拆解这个赛季的走势。数据随赛果自动汇总，可按阶段、队伍筛选，并导出 CSV。',
      meta: `<span class="chip">${allRows.length} 名出场选手</span><span class="chip">${teamRows.reduce((a, r) => a + r.games, 0)} 个队伍半庄</span>`
    })}
    <div class="page-section tight"><div class="container wide">
      <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:14px;flex-wrap:wrap;margin-bottom:20px">
        ${stageTabsHtml(stage, 'data')}
        <span class="kicker">${stageEn(stage)} / PLAYER INDEX</span>
      </div>
      <div class="leader-grid">
        ${leaderCard('PT LEADER', '总积分领跑', top, top ? SPL.fmtPt(top.pt) : '—', 'PT', '#D8B05F')}
        ${leaderCard('MOST FIRST PLACES', '一位次数', mostFirst, mostFirst ? mostFirst.firsts : '—', '1ST', '#C9D8E2')}
        ${leaderCard('BEST AVERAGE RANK', '平均顺位最佳', bestAvg, bestAvg ? bestAvg.avgRank.toFixed(2) : '—', 'AVG', '#2FBF8F')}
      </div>
      <div class="data-toolbar">
        <div class="left">
          <div class="field" style="min-width:180px"><label>筛选队伍</label><select id="data-team">
            <option value="all">全部队伍</option>
            ${SPL.teams.map(t => `<option value="${e(t.id)}" ${state.dataTeam === t.id ? 'selected' : ''}>${e(t.name)}</option>`).join('')}
          </select></div>
          <span class="dim" style="font-size:10px">共 ${rows.length} 名选手</span>
        </div>
        <div class="right"><button class="btn btn-sm btn-ghost" id="export-csv">${icon('download')}导出 CSV</button></div>
      </div>
      ${dataTable(rows, state.dataSort)}
      <p class="data-note">连对率 =（一位 + 二位）÷ 出场半庄；避四率 =（出场 − 四位）÷ 出场；平均顺位越低越好。点击表头可排序。</p>
    </div></div>

    <div class="page-section"><div class="container wide">
      <div class="section-head"><h2><small>TEAM COMPARISON / 队伍对比</small>积分分布</h2><span class="kicker">${stageEn(stage)}</span></div>
      <div class="bar-chart">
        ${teamRows.length ? teamRows.map(r => SPL.teamBar(r.team, Math.abs(r.pt) / maxAbs * 100, SPL.fmtPt(r.pt))).join('') : '<div class="empty-row">暂无数据</div>'}
        <div class="bar-axis"><span>0</span><span>PT</span></div>
      </div>
      <div class="stand-table-wrap data-team-wrap" style="margin-top:18px"><table class="stand-table">
        <thead><tr><th>#</th><th>队伍</th><th class="c">场次</th><th class="c">一位</th><th class="c">二位</th><th class="c">三位</th><th class="c">四位</th><th class="r">PT</th></tr></thead>
        <tbody>${teamRows.map(r => `<tr>
          <td><span class="rank-cell"><span class="rank-num">${String(r.position).padStart(2, '0')}</span></span></td>
          <td><a class="stand-team" href="team.html?id=${encodeURIComponent(r.team.id)}"><img src="${e(r.team.logo)}" alt=""/><span><b>${e(r.team.name)}</b><small>${e(r.team.en)}</small></span></a></td>
          <td class="pcell">${r.games}</td><td class="pcell">${r.firsts}</td><td class="pcell">${r.seconds}</td><td class="pcell">${r.thirds}</td><td class="pcell">${r.fourths}</td>
          <td class="pt ${r.pt > 0 ? 'pos' : r.pt < 0 ? 'neg' : ''}">${SPL.fmtPt(r.pt)}</td>
        </tr>`).join('')}</tbody>
      </table></div>
      <div class="mobile-stand" style="margin-top:18px">${teamRows.map(r => `<a class="ms-row" href="team.html?id=${encodeURIComponent(r.team.id)}">
        <span class="ms-rank">${String(r.position).padStart(2, '0')}</span>
        <img src="${e(r.team.logo)}" alt=""/>
        <span class="ms-team"><b>${e(r.team.name)}</b><small>${r.games} 半庄 · ${r.firsts} 一位 · ${r.fourths} 四位</small></span>
        <span class="ms-right"><b class="${SPL.ptClass(r.pt)}">${SPL.fmtPt(r.pt)}</b></span>
      </a>`).join('')}</div>
    </div></div>`;

    app.querySelectorAll('[data-data-tab]').forEach(btn => btn.addEventListener('click', () => { state.dataStage = btn.dataset.dataTab; P.data(); }));
    app.querySelectorAll('[data-sort]').forEach(btn => btn.addEventListener('click', () => {
      const key = btn.dataset.sort;
      state.dataSort = { key, dir: state.dataSort.key === key ? -state.dataSort.dir : (key === 'player' || key === 'team' || key === 'avg' ? 1 : -1) };
      P.data();
    }));
    const teamSel = document.getElementById('data-team');
    if (teamSel) teamSel.addEventListener('change', () => { state.dataTeam = teamSel.value; P.data(); });
    const csv = document.getElementById('export-csv');
    if (csv) csv.addEventListener('click', () => {
      const header = ['排名', '选手', '队伍', '出场', 'PT', '一位', '二位', '三位', '四位', '连对率', '避四率', '平均顺位', '最高点数'];
      const body = rows.map((r, i) => [i + 1, r.player.name, r.team.name, r.games, r.pt.toFixed(1), r.firsts, r.seconds, r.thirds, r.fourths, pct(r.rentaiRate), pct(r.avoidRate), r.avgRank.toFixed(2), r.best || '']);
      SPL.downloadCSV(`SSPU-SPL-2027-${stage}-player-data.csv`, [header].concat(body));
    });
    SPL.reveal(app);
    SPL.animateBars(app);
  };

  /* ============================================================
     TEAMS / TEAM DETAIL
     ============================================================ */
  P.teams = function () {
    SPL.setTitle('参赛队伍');
    const app = document.getElementById('app');
    app.innerHTML = `
    ${SPL.pageHead({
      eyebrow: 'SSPU SP.LEAGUE / SEASON 02',
      cn: 'CLUBS',
      title: '参赛队伍',
      sub: '第二届队伍与选手名单仍在筹备。当前以八种颜色队名占位，保留完整版式与数据结构；最终名单公布后统一替换。',
      meta: `<span class="chip">8 CLUBS</span><span class="chip">32 PLAYERS</span><span class="chip draft">阵容待定</span>`
    })}
    <div class="page-section"><div class="container wide">
      <div class="teams-intro">
        <p>第二届队伍名称、选手名单、队长与队徽尚未确定。当前用金队、蓝队、粉队、青队、橙队、绿队、紫队、红队八支颜色队占位；点击任意队伍可先查看版式与数据结构。</p>
        <div class="right"><b>08</b>CLUBS / ONE CHAMPION</div>
      </div>
      <div class="team-grid">${SPL.teams.map(teamCard).join('')}</div>
    </div></div>`;
    SPL.reveal(app);
  };

  P.team = function () {
    const app = document.getElementById('app');
    const id = new URLSearchParams(location.search).get('id');
    const t = SPL.teamMap[id];
    if (!t) {
      SPL.setTitle('队伍');
      app.innerHTML = `<div class="container" style="padding:120px 0">${SPL.empty('找不到这支队伍', '链接可能已失效，或队伍编号有误。', '<a class="btn btn-sm" href="teams.html">返回队伍列表</a>')}</div>`;
      return;
    }
    SPL.setTitle(t.name);
    let stage = SPL.currentStage();
    const participants = SPL.participants(stage);
    if (!participants.includes(t.id)) stage = 'regular';
    const totals = SPL.teamTotals(t.id, stage);
    const allPlayers = SPL.teamPlayerRows(t.id, stage);
    const trend = SPL.teamTrend(t.id, stage);
    const games = SPL.teamGames(t.id, stage, 10);
    const stageName = stageLabel(stage);

    app.innerHTML = `
    <section class="team-hero" style="--tc:${e(t.color)};--tc2:${e(t.color2)}">
      <div class="container wide">
        <img class="big-crest" src="${e(t.logo)}" alt="${e(t.name)} 队徽"/>
        <div>
          <div class="th-en">${e(t.en)} / SEASON 02</div>
          <h1>${e(t.name)}</h1>
          ${t.fullName ? `<div class="th-full">${e(t.fullName)}</div>` : ''}
          <div class="motto"><span class="motto-label">队伍宣言 / TEAM STATEMENT</span>“${e(t.motto || '向顶点，出手。')}”</div>
        </div>
        <div class="th-side">
          <div class="rank">${SPL.hasResults(stage) && totals.rank ? String(totals.rank).padStart(2, '0') : '—'}</div>
          <small>${SPL.hasResults(stage) ? `${e(stageName)}排名 · ${SPL.fmtPt(totals.pt)} PT` : 'PRE-SEASON · 0 PT'}</small>
        </div>
      </div>
      <div class="container wide">
        <div class="team-stats">
          <div class="team-stat"><div class="v">${SPL.fmtPt(totals.pt)}</div><div class="l">总积分<span>TOTAL PT</span></div></div>
          <div class="team-stat"><div class="v">${totals.games}</div><div class="l">出场半庄<span>HALVES</span></div></div>
          <div class="team-stat"><div class="v">${totals.firsts}</div><div class="l">一位次数<span>FIRST PLACES</span></div></div>
          <div class="team-stat"><div class="v">${allPlayers.reduce((a, p) => a + p.games, 0)}</div><div class="l">选手半庄<span>PLAYER HALVES</span></div></div>
        </div>
      </div>
    </section>
    <div class="page-section tight"><div class="container wide">
      <div class="section-head"><h2><small>ROSTER / 阵容</small>四名登记选手</h2><span class="kicker">${e(t.en)}</span></div>
      <div class="roster-grid">${t.players.map(p => {
        const row = allPlayers.find(x => x.player.id === p.id) || { pt: 0, games: 0, firsts: 0, winRate: 0, avgRank: 0 };
        return `<div class="player-card" style="--tc:${e(t.color)}">
          <div class="avatar"><img src="${e(p.avatar)}" alt="${e(p.name)}" loading="lazy"/></div>
          ${p.role === 'captain' ? '<span class="pc-role">CAPTAIN</span>' : ''}
          <div class="pc-body">
            <div class="pc-name"><b>${e(p.name)}</b><small>${e(p.en || '')}</small></div>
            ${p.title ? `<div class="pc-title"><span>称号</span>${e(p.title)}</div>` : ''}
            ${p.intro ? `<p class="pc-intro"><span>个人介绍 / 参赛宣言</span>“${e(p.intro)}”</p>` : ''}
            <div class="pc-stats">
              <div><b class="${row.pt > 0 ? 'pos' : row.pt < 0 ? 'neg' : ''}">${SPL.fmtPt(row.pt)}</b><span>PT</span></div>
              <div><b>${row.games}</b><span>半庄</span></div>
              <div><b>${row.firsts}</b><span>一位</span></div>
            </div>
          </div>
        </div>`;
      }).join('')}</div>
    </div></div>
    <div class="page-section"><div class="container wide">
      <div class="team-detail-grid">
        <div class="chart-panel">
          <h3>SEASON TREND / 积分走势</h3>
          <p>${e(stageName)}累计积分，每场比赛日后更新。</p>
          <div class="chart-wrap">${games.length ? SPL.sparkline(trend, t.color) : '<div class="chart-empty">开赛后生成积分走势</div>'}</div>
          <div class="chart-legend"><span>START ${SPL.fmtPt(trend[0] ? trend[0].value : 0)}</span><span style="margin-left:auto">NOW ${SPL.fmtPt(totals.pt)}</span></div>
        </div>
        <div class="chart-panel">
          <h3>RECENT GAMES / 近期对局</h3>
          <p>最近 ${games.length} 个半庄。</p>
          <div class="games-list">${games.length ? games.map(g => `<div class="game-row">
            <span class="gd">${e(String(g.dayLabel).replace(/^第\s*/, 'D').replace(/\s*比赛日$/, ''))} · H${g.half}</span>
            <span class="gr"><i class="r r${g.rank}" style="background:${g.rank === 1 ? 'var(--gold)' : g.rank === 2 ? '#c3cbd6' : g.rank === 3 ? '#7d8794' : '#343b46'}">${g.rank}</i>${e(g.player)}</span>
            <span class="sc">${SPL.fmtScore(g.score)}</span>
            <span class="pt ${SPL.ptClass(g.pt)}">${SPL.fmtPt(g.pt)}</span>
          </div>`).join('') : '<div class="empty-row">尚无出场记录</div>'}</div>
        </div>
      </div>
      <div style="margin-top:20px"><a class="btn btn-sm btn-ghost" href="teams.html">${icon('arrow')} 返回队伍列表</a></div>
    </div></div>`;
    SPL.reveal(app);
  };

  /* ============================================================
     ARCHIVE / FIRST EDITION
     ============================================================ */
  function archiveTeamRow(r, cols, teamFn = team) {
    const t = teamFn(r.team);
    if (!t) return '';
    return `<tr>
      <td><span class="archive-rank ${r.rank === 1 ? 'is-first' : ''}">${String(r.rank).padStart(2, '0')}</span></td>
      <td><a class="archive-team" href="archive-team.html?id=${encodeURIComponent(t.id)}"><img src="${e(t.logo)}" alt=""/><span><b>${e(t.name)}</b><small>${e(t.en)}</small></span></a></td>
      ${cols.map(c => `<td class="${c.cls || ''}">${c.value(r, t)}</td>`).join('')}
    </tr>`;
  }

  P.archive = function () {
    SPL.setTitle('往届记录');
    const app = document.getElementById('app');
    const A = window.SPL_ARCHIVE;
    if (!A) {
      app.innerHTML = `<div class="container" style="padding:120px 0">${SPL.empty('档案尚未加载', '请刷新页面重试。', '<a class="btn btn-sm" href="index.html">返回首页</a>')}</div>`;
      return;
    }
    const historicTeams = A.teams || {};
    const team = id => {
      const base = SPL.teamMap[id] || {};
      return { ...base, ...(historicTeams[id] || {}) };
    };
    const champ = team(A.champion);
    const championRoster = (A.championRoster || []).join(' · ') || (champ ? champ.players.map(p => p.name).join(' · ') : '');
    const S = window.SPL_ARCHIVE_STATS || null;
    const ADV = window.SPL_ARCHIVE_ADVANCED || null;
    const advById = new Map((ADV && ADV.players ? ADV.players : []).map(p => [Number(p.playerId), p]));
    const advRate = (r, key) => {
      const a = advById.get(Number(r.playerId));
      return a && Number.isFinite(Number(a[key])) ? `${Number(a[key]).toFixed(1)}%` : '—';
    };
    const regByTeam = S ? Object.fromEntries(S.stages.regular.teams.map(r => [r.team, r])) : {};
    const finalAwards = new Map((A.final || []).map(r => [r.team, r.award]));
    const semiAwards = new Map((A.semi || []).map(r => [r.team, r.award]));
    const regularRows = S ? S.stages.regular.teams.map(r => ({ ...r, award: finalAwards.get(r.team) || '' })) : A.regular;
    const semiRows = S ? S.stages.semifinal.teams.map(r => ({
      ...r,
      regular: regByTeam[r.team] ? regByTeam[r.team].pt : 0,
      semi: r.total,
      award: semiAwards.get(r.team) || ''
    })) : A.semi;
    const finalRows = S ? S.stages.final.teams.map(r => {
      const semi = S.stages.semifinal.teams.find(x => x.team === r.team);
      return {
        ...r,
        regular: regByTeam[r.team] ? regByTeam[r.team].pt : 0,
        semi: semi ? semi.total : 0,
        final: r.total,
        award: finalAwards.get(r.team) || ''
      };
    }) : A.final;
    const prepareTeamRows = (rows, cut, gamesTotal) => {
      rows.forEach(r => {
        r._total = Number(r.total != null ? r.total : r.pt) || 0;
        r.gamesTotal = gamesTotal;
      });
      rows.forEach((r, i) => {
        r.gap = i === 0 ? null : rows[i - 1]._total - r._total;
        r.cutGap = cut ? r._total - rows[cut - 1]._total : null;
      });
      return rows;
    };
    prepareTeamRows(semiRows, 4, 16);
    prepareTeamRows(finalRows, 0, 12);
    const teamStatCols = withAward => [
      { value: r => `<b class="${r._total > 0 ? 'pos' : r._total < 0 ? 'neg' : ''}">${one(r._total)}</b>`, cls: 'archive-strong' },
      { value: r => `${r.games}/${r.gamesTotal}` },
      { value: r => r.first },
      { value: r => r.second },
      { value: r => r.third },
      { value: r => r.fourth },
      { value: r => r.gap == null ? '/' : one(r.gap) },
      { value: r => r.cutGap == null ? '—' : `<span class="${r.cutGap < 0 ? 'neg' : ''}">${one(r.cutGap)}</span>` },
      ...(withAward ? [{ value: r => `<span class="archive-award ${r.rank === 1 ? 'is-champion' : ''}">${e(r.award)}</span>` }] : [])
    ];
    const teamStatHead = withAward => `<thead><tr><th>顺位</th><th>队伍</th><th>总积分</th><th>对局数</th><th>1位</th><th>2位</th><th>3位</th><th>4位</th><th>积分差</th><th>晋级线差</th>${withAward ? '<th>结果</th>' : ''}</tr></thead>`;
    const stageMeta = [
      { key: 'regular', label: '常规赛', sub: '84 HALVES' },
      { key: 'semifinal', label: '半决赛', sub: '24 HALVES' },
      { key: 'final', label: '决赛', sub: '12 HALVES' }
    ];
    const one = n => (Math.round((Number(n) || 0) * 10) / 10).toFixed(1);
    const playerTable = stage => {
      const rows = S && S.stages[stage] ? S.stages[stage].players : [];
      const one = n => (Math.round((Number(n) || 0) * 10) / 10).toFixed(1);
      const pct = n => `${(Number(n) || 0).toFixed(2)}%`;
      const rate = (r, key) => stage === 'regular' ? advRate(r, key) : '—';
      return `<div class="archive-player-panel" data-archive-player-panel="${stage}" ${stage === 'regular' ? '' : 'hidden'}>
        <div class="archive-table-wrap"><table class="archive-table archive-player-table">
          <thead><tr><th>顺位</th><th>所属队伍</th><th>选手名</th><th>总积分</th><th>素点</th><th>对局数</th><th>平均顺位</th><th>1位</th><th>2位</th><th>3位</th><th>4位</th><th>Top率</th><th>和牌率</th><th>放铳率</th><th>立直率</th><th>副露率</th><th>连对率</th><th>避四率</th><th>最高得点</th></tr></thead>
          <tbody>${rows.map(r => {
            const t = team(r.team);
            return `<tr>
              <td><span class="archive-rank ${r.rank === 1 ? 'is-first' : ''}">${String(r.rank).padStart(2, '0')}</span></td>
              <td>${t ? `<a class="ap-team" href="archive-team.html?id=${encodeURIComponent(t.id)}"><i style="background:${e(t.color)}"></i>${e(t.name)}</a>` : e(r.teamName || '')}</td>
              <td><span class="ap-name">${e(r.name)}${r.sub ? '<em class="ap-sub">替补</em>' : ''}</span></td>
              <td><b class="${r.pt > 0 ? 'pos' : r.pt < 0 ? 'neg' : ''}">${one(r.pt)}</b></td>
              <td class="${r.raw > 0 ? 'pos' : r.raw < 0 ? 'neg' : ''}">${one(r.raw)}</td>
              <td>${r.games}</td>
              <td>${r.avgRank.toFixed(2)}</td>
              <td>${r.firsts}</td><td>${r.seconds}</td><td>${r.thirds}</td><td>${r.fourths}</td>
              <td>${pct(r.topRate)}</td><td>${rate(r, 'winsRate')}</td><td>${rate(r, 'dealinsRate')}</td><td>${rate(r, 'riichiRate')}</td><td>${rate(r, 'callsRate')}</td><td>${pct(r.rentaiRate)}</td><td>${pct(r.avoidRate)}</td>
              <td>${Number(r.best).toLocaleString('en-US')}</td>
            </tr>`;
          }).join('')}</tbody>
        </table></div>
        <div class="archive-player-cards">${rows.map(r => {
          const t = team(r.team);
          return `<div class="archive-pcard" style="--tc:${e(t ? t.color : 'var(--line)')}">
            <span class="apc-rank">${String(r.rank).padStart(2, '0')}</span>
            <span class="apc-main"><b>${e(r.name)}${r.sub ? '<em>替补</em>' : ''}</b><small>${e(t ? t.name : r.teamName || '')} · ${r.games} 场 · ${r.firsts} 一位 · Top ${(Number(r.topRate) || 0).toFixed(1)}%</small><small class="apc-meta">素点 ${one(r.raw)} · 平均顺位 ${r.avgRank.toFixed(2)} · 最高 ${Number(r.best).toLocaleString('en-US')}</small><small class="apc-rates">和牌 ${rate(r, 'winsRate')} · 放铳 ${rate(r, 'dealinsRate')} · 立直 ${rate(r, 'riichiRate')} · 副露 ${rate(r, 'callsRate')}</small></span>
            <span class="apc-pt ${r.pt > 0 ? 'pos' : r.pt < 0 ? 'neg' : ''}">${one(r.pt)}</span>
          </div>`;
        }).join('')}</div>
      </div>`;
    };
    const finalCols = teamStatCols(true);
    const semiCols = teamStatCols(true);
    const regularCols = [
      { value: r => `<b class="${(r.total != null ? r.total : r.pt) > 0 ? 'pos' : (r.total != null ? r.total : r.pt) < 0 ? 'neg' : ''}">${one(r.total != null ? r.total : r.pt)}</b>`, cls: 'archive-strong' },
      { value: r => `${r.games}/42` },
      { value: r => r.first },
      { value: r => r.second },
      { value: r => r.third },
      { value: r => r.fourth },
      { value: r => r.gap == null ? '/' : one(r.gap) },
      { value: r => r.cutGap == null ? '—' : `<span class="${r.cutGap < 0 ? 'neg' : ''}">${one(r.cutGap)}</span>` }
    ];
    const archiveCards = (rows, ptKey, sub) => `<div class="archive-cards">
      ${rows.map(r => {
        const t = team(r.team);
        if (!t) return '';
        const pt = Number(r[ptKey]) || 0;
        return `<a class="archive-card" href="archive-team.html?id=${encodeURIComponent(t.id)}" style="--tc:${e(t.color)}">
          <span class="ac-rank">${String(r.rank).padStart(2, '0')}</span>
          <img src="${e(t.logo)}" alt=""/>
          <span class="ac-team"><b>${e(t.name)}</b><small>${e(sub(r))}</small><small class="ac-meta">${r.games}/${r.gamesTotal || 42} 半庄 · ${r.first} 一位 / ${r.fourth} 四位</small><small class="ac-meta">积分差 ${r.gap == null ? '/' : one(r.gap)} · 晋级线 ${r.cutGap == null ? '—' : one(r.cutGap)}</small></span>
          <span class="ac-pt ${pt > 0 ? 'pos' : pt < 0 ? 'neg' : ''}">${SPL.fmtPt(pt)}</span>
        </a>`;
      }).join('')}
    </div>`;

    app.innerHTML = `
    ${SPL.pageHead({
      eyebrow: 'SSPU SP.LEAGUE / ARCHIVE',
      cn: 'ARCHIVE',
      title: '往届记录',
      sub: '第一届 SSPU SP.League「2025-26」已经落幕。唐诗麻将加冕首届冠军，小黑屋拿下常规赛 MVP。这里保存那个赛季的完整排名、选手数据、奖项与规则，作为第二届的起点。',
      meta: `<span class="chip">2025-26 SEASON</span><span class="chip">120 正赛半庄</span><span class="chip">首届冠军 · 唐诗麻将</span>`
    })}

    <div class="page-section" style="padding-top:0"><div class="container wide">
      <div class="brand-band reveal">
        <img src="assets/archive/league-mark-2025-26.png" alt="第一届 SSPU SP.League 赛事图标"/>
        <div class="bb-copy">
          <span>FIRST EDITION / OFFICIAL LEAGUE MARK</span>
          <b>第一届赛事图标</b>
          <p>2025–26 赛季使用的 SP.League 赛事标识，随第一届档案一并保存。</p>
        </div>
        <a class="bb-link" href="records.html">查看 120 局牌谱 →</a>
      </div>
    </div></div>

    <div class="page-section"><div class="container wide">
      <div class="archive-champion reveal" style="--tc:${e(champ ? champ.color : '#D9B05F')}">
        <img src="${e(champ ? champ.logo : 'assets/teams/t1.svg')}" alt=""/>
        <div class="archive-champion-copy">
          <div class="eyebrow no-line">2025-26 CHAMPION · FIRST EDITION</div>
          <h2>${e(champ ? champ.name : '唐诗麻将')}</h2>
          <p>${e(championRoster)}</p>
          <div class="archive-motto">“${e(champ ? champ.motto : '四条幸运的蛆')}”</div>
        </div>
        <div class="archive-champion-score"><b>${(Number(finalRows[0] && finalRows[0].final) || 169.7).toFixed(1)}</b><span>FINAL PT</span><small>决赛第一</small></div>
      </div>
      <div class="archive-podium reveal">
        ${finalRows.map(r => {
          const t = team(r.team);
          if (!t) return '';
          return `<a class="podium-card rank-${r.rank}" href="archive-team.html?id=${encodeURIComponent(t.id)}" style="--tc:${e(t.color)}">
            <span class="podium-rank">${String(r.rank).padStart(2, '0')}</span>
            <img src="${e(t.logo)}" alt=""/>
            <span class="podium-team"><b>${e(t.name)}</b><small>${e(r.award)} · ${SPL.fmtPt(r.final)} PT</small></span>
          </a>`;
        }).join('')}
      </div>
    </div></div>

    <div class="page-section"><div class="container wide">
      <div class="section-head"><h2><small>FINAL / 决赛</small>最终四强</h2><span class="kicker">FINAL STANDINGS</span></div>
      <div class="archive-table-wrap"><table class="archive-table archive-team-stats">
        ${teamStatHead(true)}
        <tbody>${finalRows.map(r => archiveTeamRow(r, finalCols, team)).join('')}</tbody>
      </table></div>${archiveCards(finalRows, 'final', r => r.award)}
    </div></div>

    <div class="page-section"><div class="container wide">
      <div class="section-head"><h2><small>SEMIFINAL / 半决赛</small>六强</h2><span class="kicker">SEMIFINAL STANDINGS</span></div>
      <div class="archive-table-wrap"><table class="archive-table archive-team-stats">
        ${teamStatHead(true)}
        <tbody>${semiRows.map(r => archiveTeamRow(r, semiCols, team)).join('')}</tbody>
      </table></div>${archiveCards(semiRows, 'semi', r => r.award)}
    </div></div>

    <div class="page-section"><div class="container wide">
      <div class="section-head"><h2><small>REGULAR / 常规赛</small>八队最终排名</h2><span class="kicker">42 HALVES EACH</span></div>
      <div class="archive-table-wrap"><table class="archive-table archive-regular">
        <thead><tr><th>顺位</th><th>队伍</th><th>总积分</th><th>对局数</th><th>1位</th><th>2位</th><th>3位</th><th>4位</th><th>积分差</th><th>晋级线差</th></tr></thead>
        <tbody>${regularRows.map(r => archiveTeamRow(r, regularCols, team)).join('')}</tbody>
      </table></div>${archiveCards(regularRows, 'pt', r => `${r.games} 场 · ${r.first} 一位`)}
    </div></div>

    <div class="page-section"><div class="container wide">
      <div class="section-head"><h2><small>PLAYERS / 选手</small>逐半庄选手数据</h2><span class="kicker">120 OFFICIAL HALVES</span></div>
      <p class="archive-source">按 120 个正赛半庄的官方统计口径。2025-12-21 的两局表演赛不计入排名；决赛中「松饼咖啡」作为特级保护动物会替补出场，已标注并计入队伍总分。队伍表为含 50% 阶段继承的总 PT，选手表为各阶段原始 PT。青里纱 / 居云有一局同分，雀魂后台按座次、SPL 按同分顺位马点处理，榜单以官方数据为准（相差 10 PT）。${ADV ? ` 和牌率 / 放铳率 / 立直率 / 副露率来自牌谱逐局解析，目前已完成 ${ADV.officialGames}/120 场正赛，未解析选手以 — 表示。` : ''}</p>
      <div class="archive-player-tabs">${stageMeta.map((s, i) => `<button type="button" class="archive-player-tab ${i === 0 ? 'is-active' : ''}" data-archive-player-tab="${s.key}">${s.label}<span>${s.sub}</span></button>`).join('')}</div>
      ${stageMeta.map(s => playerTable(s.key)).join('')}
      <div class="btn-row" style="margin-top:20px"><a class="btn btn-ghost btn-sm" href="records.html">${icon('list')}查看 120 局逐局牌谱</a></div>
    </div></div>

    <div class="page-section"><div class="container wide">
      <div class="section-head"><h2><small>AWARDS / 表彰</small>赛季奖项</h2><span class="kicker">2025-26 HONOURS</span></div>
      <div class="award-grid reveal">
        ${A.awards.map(a => {
          const t = team(a.team);
          return `<div class="award-card" style="--tc:${e(t ? t.color : 'var(--gold)')}">
            <div class="award-name">${e(a.name)}<span>${e(a.en)}</span></div>
            <div class="award-winner">${e(a.winner)}</div>
            <div class="award-detail">${e(a.detail)}<i style="background:${e(t ? t.color : 'var(--gold)')}"></i></div>
          </div>`;
        }).join('')}
      </div>
    </div></div>

    <div class="page-section"><div class="container wide">
      <div class="section-head"><h2><small>RULES / 沿革</small>从第一届到第二届</h2><span class="kicker">SAME PT · NEW SEASON</span></div>
      <div class="rules-compare reveal">
        <div class="rule-card">
          <div class="rule-era">第一届 · 2025-26</div>
          <h3>25,000 返点 / 45-5-15-35</h3>
          <ul><li>常规赛 42 个半庄 / 队</li><li>半决赛每队 16 个半庄，前 6 进 4</li><li>决赛每队 12 个半庄</li><li>8 队 32 人，指名会议组队</li></ul>
          <a class="more" href="handbook.html">查看本届手册 ${icon('arrow')}</a>
        </div>
        <div class="rule-card is-current">
          <div class="rule-era">第二届 · 2027</div>
          <h3>25,000 返点 / 45-5-15-35</h3>
          <ul><li>常规赛 21 个比赛日 / 42 个半庄</li><li>8 队常规赛，前 6 进半决赛，前 4 进决赛</li><li>半决赛每队 16 个半庄；决赛每队 12 个半庄</li><li>第二届队伍与选手名单筹备中</li></ul>
          <a class="more" href="standings.html">查看本届积分榜 ${icon('arrow')}</a>
        </div>
      </div>
      <p class="rule-equivalence">两届沿用同一套 25,000 点返点与 45 / 5 / −15 / −35 马点，逐半庄 PT 完全一致；第二届沿用 6 队半决赛与 4 强决赛。</p>
      <p class="dim" style="font-size:10px;line-height:1.9;margin-top:14px">往届排名与选手数据按 120 个正赛半庄牌谱重新统计；2025-12-21 的两局表演赛不计入。赛季奖项与冠军名单沿用赛事文档。第二届赛制与积分以本页右侧及《赛事手册》为准。</p>
      <div class="btn-row" style="margin-top:22px"><a class="btn btn-ghost" href="records.html">${icon('list')}查看 120 局牌谱记录</a></div>
    </div></div>

    <section class="closing-section"><div class="container wide"><div class="closing-inner reveal">
      <div class="eyebrow">SEASON 02 · THE NEXT CHAPTER</div>
      <h2>看过往届，<em>再看今朝。</em></h2>
      <p>冠军已经写进档案。第二届的牌桌，从 2027 年 1 月开始。</p>
      <div class="btn-row"><a class="btn btn-primary" href="schedule.html">${icon('calendar')}查看第二届赛程</a><a class="btn btn-ghost" href="teams.html">${icon('users')}认识八支队伍</a></div>
    </div></div></section>`;
    app.querySelectorAll('[data-archive-player-tab]').forEach(btn => {
      btn.addEventListener('click', () => {
        const stage = btn.dataset.archivePlayerTab;
        app.querySelectorAll('[data-archive-player-tab]').forEach(b => b.classList.toggle('is-active', b === btn));
        app.querySelectorAll('[data-archive-player-panel]').forEach(p => { p.hidden = p.dataset.archivePlayerPanel !== stage; });
      });
    });
    SPL.reveal(app);
  };

  P.archiveTeam = function () {
    const app = document.getElementById('app');
    const id = new URLSearchParams(location.search).get('id');
    const A = window.SPL_ARCHIVE || {};
    const S = window.SPL_ARCHIVE_STATS || null;
    const t = (A.teams || {})[id];
    if (!t) {
      SPL.setTitle('往届队伍');
      app.innerHTML = `<div class="container" style="padding:120px 0">${SPL.empty('找不到这支往届队伍', '链接可能已失效，或队伍编号有误。', '<a class="btn btn-sm" href="archive.html">返回往届记录</a>')}</div>`;
      return;
    }
    SPL.setTitle(`${t.name} · 往届记录`);
    const stageRows = stage => (S && S.stages && S.stages[stage] ? S.stages[stage].teams : []);
    const pick = stage => stageRows(stage).find(r => r.team === id) || null;
    const reg = pick('regular'), semi = pick('semifinal'), fin = pick('final');
    const main = fin || semi || reg || { rank: '—', total: 0, pt: 0, games: 0, firsts: 0 };
    const mainStage = fin ? '决赛' : semi ? '半决赛' : '常规赛';
    const playerStats = {};
    const regularPlayers = S && S.stages && S.stages.regular ? S.stages.regular.players : [];
    regularPlayers.filter(r => r.team === id && !r.sub).forEach(r => {
      playerStats[r.name] = { pt: Number(r.pt) || 0, games: Number(r.games) || 0, firsts: Number(r.firsts) || 0 };
    });
    const roster = (t.players || []).map(p => {
      const st = playerStats[p.name] || { pt: 0, games: 0, firsts: 0 };
      return `<div class="player-card" style="--tc:${e(t.color)}">
        <div class="avatar"><img src="${e(p.avatar)}" alt="${e(p.name)}" loading="lazy"/></div>
        ${p.role === 'captain' ? '<span class="pc-role">CAPTAIN</span>' : ''}
        <div class="pc-body">
          <div class="pc-name"><b>${e(p.name)}</b><small>${e(p.en || '')}</small></div>
          ${p.title ? `<div class="pc-title"><span>称号</span>${e(p.title)}</div>` : ''}
          ${p.intro ? `<p class="pc-intro"><span>个人介绍 / 参赛宣言</span>“${e(p.intro)}”</p>` : ''}
          <div class="pc-stats">
            <div><b class="${st.pt > 0 ? 'pos' : st.pt < 0 ? 'neg' : ''}">${SPL.fmtPt(st.pt)}</b><span>常规赛 PT</span></div>
            <div><b>${st.games}</b><span>半庄</span></div>
            <div><b>${st.firsts}</b><span>一位</span></div>
          </div>
        </div>
      </div>`;
    }).join('');
    const stageCard = (stage, label, en, row) => {
      if (!row) return '';
      const pt = row.total != null ? row.total : row.pt;
      const first = row.first != null ? row.first : row.firsts;
      const stats = [
        { label: '排名', value: row.rank, valid: Number.isInteger(row.rank) && row.rank > 0 },
        { label: '半庄', value: row.games, valid: Number.isInteger(row.games) && row.games >= 0 },
        { label: '一位', value: first, valid: Number.isInteger(first) && first >= 0 },
        { label: '二位', value: row.second, valid: Number.isInteger(row.second) && row.second >= 0 },
        { label: '三位', value: row.third, valid: Number.isInteger(row.third) && row.third >= 0 },
        { label: '四位', value: row.fourth, valid: Number.isInteger(row.fourth) && row.fourth >= 0 }
      ].filter(item => item.valid);
      return `<div class="archive-stage-card">
        <div class="asc-head"><span>${label}</span><small>${en}</small></div>
        ${typeof pt === 'number' && Number.isFinite(pt) ? `<div class="asc-main"><b>${SPL.fmtPt(pt)}</b><span>PT</span></div>` : ''}
        ${stats.length ? `<div class="asc-meta">${stats.map(item => `<span><b>${item.value}</b>${item.label}</span>`).join('')}</div>` : ''}
      </div>`;
    };
    app.innerHTML = `
    ${SPL.pageHead({
      eyebrow: 'SSPU SP.LEAGUE / ARCHIVE / ' + (t.en || ''),
      cn: 'FIRST EDITION',
      title: t.name,
      sub: '第一届 SSPU SP.League「2025-26」参赛队伍。此页保留当届队名、队徽、选手与最终战绩，不代表第二届阵容。',
      meta: `<span class="chip">2025-26 SEASON</span><span class="chip">${stageRows('regular').length} CLUBS</span><span class="chip">往届记录</span>`
    })}
    <section class="team-hero" style="--tc:${e(t.color)};--tc2:${e(t.color || '#d8b05f')}">
      <div class="container wide">
        <img class="big-crest" src="${e(t.logo)}" alt="${e(t.name)} 队徽"/>
        <div>
          <div class="th-en">${e(t.en || '')} / FIRST EDITION 2025-26</div>
          <h1>${e(t.name)}</h1>
          ${t.fullName ? `<div class="th-full">${e(t.fullName)}</div>` : ''}
          <div class="motto"><span class="motto-label">队伍宣言 / TEAM STATEMENT</span>“${e(t.motto || '向顶点，出手。')}”</div>
        </div>
        <div class="th-side">
          <div class="rank">${main.rank !== '—' ? String(main.rank).padStart(2, '0') : '—'}</div>
          <small>${mainStage}排名 · ${SPL.fmtPt(main.total != null ? main.total : main.pt)} PT</small>
        </div>
      </div>
      <div class="container wide">
        <div class="team-stats">
          <div class="team-stat"><div class="v">${SPL.fmtPt(main.total != null ? main.total : main.pt)}</div><div class="l">最终积分<span>TOTAL PT</span></div></div>
          <div class="team-stat"><div class="v">${main.games}</div><div class="l">${mainStage}半庄<span>HALVES</span></div></div>
          <div class="team-stat"><div class="v">${main.first != null ? main.first : (main.firsts || 0)}</div><div class="l">一位次数<span>FIRST PLACES</span></div></div>
          <div class="team-stat"><div class="v">${(t.players || []).length}</div><div class="l">登记选手<span>PLAYERS</span></div></div>
        </div>
      </div>
    </section>
    <div class="page-section"><div class="container wide">
      <div class="archive-hist-note">${icon('info')} 这是第一届的历史队伍页面。第二届同名队伍、选手与队徽均未确定；返回 <a href="teams.html">本届队伍</a> 查看当前占位名单。</div>
      <div class="archive-stage-grid">
        ${stageCard('regular', '常规赛', 'REGULAR SEASON', reg)}
        ${stageCard('semifinal', '半决赛', 'SEMIFINAL', semi)}
        ${stageCard('final', '决赛', 'GRAND FINAL', fin)}
      </div>
    </div></div>
    <div class="page-section tight"><div class="container wide">
      <div class="section-head"><h2><small>ROSTER / 阵容</small>当届四名登记选手</h2><span class="kicker">${e(t.en || '')}</span></div>
      <p class="archive-source">阵容数字为常规赛 42 个半庄；阶段团队累计见上方三张卡片。${id === 't6' ? '决赛替补松饼咖啡的 2 局已计入特级保护动物会的决赛总分，但不列入四名登记选手。' : ''}</p>
      <div class="roster-grid">${roster || '<div class="empty-row">暂无阵容资料</div>'}</div>
    </div></div>
    <div class="page-section"><div class="container wide">
      <div class="btn-row"><a class="btn btn-sm btn-ghost" href="archive.html">${icon('arrow')} 返回往届记录</a><a class="btn btn-sm btn-ghost" href="records.html">${icon('list')} 查看 120 局牌谱</a></div>
    </div></div>`;
    SPL.reveal(app);
  };
  P['archive-team'] = P.archiveTeam;

  /* ============================================================
     RECORDS (first-season game log)
     ============================================================ */
  P.records = function () {
    SPL.setTitle('第一届牌谱记录');
    const G = window.SPL_ARCHIVE_GAMES;
    const app = document.getElementById('app');
    if (!G || !G.games || !G.games.length) {
      app.innerHTML = `${SPL.pageHead({
        eyebrow: 'SSPU SP.LEAGUE / MATCH LOG',
        cn: 'MATCH LOG',
        title: '牌谱记录',
        sub: '第一届牌谱数据暂未载入。',
        meta: '<span class="chip">2025-26 SEASON</span>'
      })}<div class="page-section"><div class="container wide"><div class="empty-state">暂无牌谱记录。</div></div></div>`;
      return;
    }
    const teamMap = new Map((SPL.teams || []).map(t => [t.id, t]));
    const stages = [
      ['all', '全部', G.games.length],
      ['regular', '常规赛', G.stageCounts.regular || 0],
      ['semifinal', '半决赛', G.stageCounts.semifinal || 0],
      ['final', '决赛', G.stageCounts.final || 0],
      ['extra', '表演赛', G.stageCounts.extra || 0]
    ];
    let stage = 'all';

    const fmtScore = n => Number(n).toLocaleString('en-US');
    const fmtPt = n => `${n > 0 ? '+' : ''}${Number(n).toFixed(1)}`;
    const colorOf = id => {
      const t = teamMap.get(id);
      return t && t.color ? t.color : '#d8b05f';
    };

    app.innerHTML = `
    ${SPL.pageHead({
      eyebrow: 'SSPU SP.LEAGUE / MATCH LOG',
      cn: 'MATCH LOG',
      title: '牌谱记录',
      sub: '第一届 SSPU SP.League「2025-26」逐局牌谱。120 个正赛半庄，按常规赛、半决赛、决赛归档；另有 2 局表演赛不计入正式排名。',
      meta: `<span class="chip">2025-26 SEASON</span><span class="chip">120 正赛半庄</span><span class="chip">8 队 / 32 人</span>`
    })}

    <div class="page-section"><div class="container wide">
      <div class="record-kpis reveal">
        <div class="record-kpi"><small>OFFICIAL HALVES / 正赛半庄</small><b>${G.officialGames}</b><span>常规 + 半决赛 + 决赛</span></div>
        <div class="record-kpi"><small>REGULAR / 常规赛</small><b>${G.stageCounts.regular}</b><span>21 个比赛日</span></div>
        <div class="record-kpi"><small>SEMIFINAL / 半决赛</small><b>${G.stageCounts.semifinal}</b><span>6 队 · 每队 16 半庄</span></div>
        <div class="record-kpi"><small>FINAL / 决赛</small><b>${G.stageCounts.final}</b><span>4 队 · 每队 12 半庄</span></div>
      </div>
      <p class="record-source">来源：${e(G.source)} · 共 ${G.games.length} 局（${G.officialGames} 局正赛 + ${G.extraGames} 局表演赛）。表演赛为 2025-12-21 的两局，不计入正赛与排名。决赛中松饼咖啡作为特级保护动物会替补出场 2 局，其点数已按队伍计入档案总分。雀魂后台在同分时按座次排顺位，SPL 则按同分顺位马点处理；本页保留原始导出，档案榜单采用官方校正后的总分。</p>
    </div></div>

    <div class="page-section"><div class="container wide">
      <div class="record-toolbar">
        <div class="record-tabs" role="tablist" aria-label="牌谱阶段">
          ${stages.map(([id, label, count]) => `<button class="record-tab ${id === 'all' ? 'is-active' : ''}" data-record-stage="${id}" type="button">${label}<span>${count}</span></button>`).join('')}
        </div>
        <span class="record-count" id="record-count"></span>
      </div>
      <div class="record-list" id="record-list"></div>
    </div></div>

    <section class="closing-section"><div class="container wide"><div class="closing-inner reveal">
      <div class="eyebrow">ARCHIVE · THE FIRST CHAPTER</div>
      <h2>每一局，<em>都有据可查。</em></h2>
      <p>第二届的牌谱会在每个比赛日后补进档案。</p>
      <div class="btn-row"><a class="btn btn-primary" href="archive.html">${icon('arrow')}返回往届记录</a><a class="btn btn-ghost" href="handbook.html">${icon('list')}查看赛事手册</a></div>
    </div></div></section>`;

    const list = document.getElementById('record-list');
    const count = document.getElementById('record-count');
    const rowHTML = g => {
      const seats = g.seats.map(s => `<div class="record-seat ${s.rank === 1 ? 'is-first' : ''}" style="--tc:${e(colorOf(s.team))}">
        <span class="rs-pos">${s.rank}</span>
        <span class="rs-name">${e(s.name)}${s.sub ? '<em>替补</em>' : ''}<small>${e(s.teamName || '—')}</small></span>
        <span class="rs-score">${fmtScore(s.score)}</span>
        <span class="rs-pt ${s.pt > 0 ? 'pos' : s.pt < 0 ? 'neg' : ''}">${fmtPt(s.pt)}</span>
      </div>`).join('');
      const link = g.link ? `<a class="record-link" href="${e(g.link)}" target="_blank" rel="noopener noreferrer" aria-label="打开牌谱">${icon('arrowUpRight')}</a>` : '<span class="record-link is-disabled"></span>';
      return `<article class="record-row ${g.official ? '' : 'is-extra'}" data-game-stage="${g.stage}">
        <div class="record-when"><b>${e(g.date.slice(5).replace('-', '.'))}</b><span>${e(g.date.slice(0, 4))}</span><small>${e(g.stageName)} · 第 ${g.half} 半庄</small></div>
        <div class="record-seats">${seats}</div>
        ${link}
      </article>`;
    };
    const render = () => {
      const rows = G.games.filter(g => stage === 'all' || g.stage === stage).slice().reverse();
      list.innerHTML = rows.map(rowHTML).join('');
      count.textContent = `${rows.length} HALVES`;
    };
    app.querySelectorAll('[data-record-stage]').forEach(btn => {
      btn.addEventListener('click', () => {
        stage = btn.getAttribute('data-record-stage');
        app.querySelectorAll('[data-record-stage]').forEach(b => b.classList.toggle('is-active', b === btn));
        render();
      });
    });
    render();
    SPL.reveal(app);
  };

  /* ============================================================
     HANDBOOK (static content enhancement)
     ============================================================ */
  P.handbook = function () {
    SPL.setTitle('赛事手册');
    const links = Array.from(document.querySelectorAll('.handbook-nav a'));
    const sections = links.map(a => document.querySelector(a.getAttribute('href'))).filter(Boolean);
    if (!('IntersectionObserver' in window) || !sections.length) return;
    const io = new IntersectionObserver(entries => {
      entries.forEach(ent => {
        if (!ent.isIntersecting) return;
        links.forEach(a => a.classList.toggle('is-active', a.getAttribute('href') === '#' + ent.target.id));
      });
    }, { rootMargin: '-20% 0px -65% 0px', threshold: 0 });
    sections.forEach(s => io.observe(s));
  };
})();
