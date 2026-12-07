(function () {
  'use strict';

  var state = null;
  var screenW = 1920, screenH = 1080;
  var autoTimer = null;
  var busy = false;

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function val(id) { var el = document.getElementById(id); return el ? el.value.trim() : ''; }
  function setStatus(msg, err) {
    var el = $('#status');
    el.textContent = msg;
    el.className = 'status' + (err ? ' err' : '');
  }
  function fmt(n) {
    n = Number(n);
    return Number.isFinite(n) ? n.toLocaleString('en-US') : '';
  }

  function collect() {
    if (!state) state = {};
    state.event = val('event');
    state.date = val('date');
    state.match = val('match');
    state.round = val('round');
    state.table = val('table');
    state.time = val('time');
    state.players = $$('.pcard').map(function (card, i) {
      return {
        seat: ['东', '南', '西', '北'][i],
        team: $('[data-f="team"]', card).value.trim(),
        name: $('[data-f="name"]', card).value.trim(),
        score: Number($('[data-f="score"]', card).value) || 0,
        avatar: $('[data-f="avatar"]', card).value.trim(),
        tenpai: $('[data-f="tenpai"]', card).checked,
        wait: $('[data-f="wait"]', card).value.trim()
      };
    });
    state.ocr_boxes = $$('.box-row').map(function (row) {
      var get = function (k) { return Math.round(Number($('[data-k="' + k + '"]', row).value) || 0); };
      return { x: get('x'), y: get('y'), w: get('w'), h: get('h'), rotate: get('rotate') };
    });
    return state;
  }

  function fill(s) {
    state = s;
    ['event', 'date', 'match', 'round', 'table', 'time'].forEach(function (k) {
      var el = document.getElementById(k);
      if (el) el.value = s[k] || '';
    });
    $$('.pcard').forEach(function (card, i) {
      var p = (s.players || [])[i] || {};
      $('[data-f="team"]', card).value = p.team || '';
      $('[data-f="name"]', card).value = p.name || '';
      $('[data-f="score"]', card).value = p.score != null ? p.score : 25000;
      $('[data-f="avatar"]', card).value = p.avatar || '';
      $('[data-f="tenpai"]', card).checked = !!p.tenpai;
      $('[data-f="wait"]', card).value = p.wait || '';
    });
    (s.ocr_boxes || []).forEach(function (b, i) {
      var row = $$('.box-row')[i];
      if (!row) return;
      ['x', 'y', 'w', 'h', 'rotate'].forEach(function (k) {
        var el = $('[data-k="' + k + '"]', row);
        if (el) el.value = b[k] != null ? b[k] : (k === 'rotate' ? [0, 270, 180, 90][i] : 0);
      });
    });
    renderBoxes();
  }

  function renderBoxes() {
    var img = $('#screenImg');
    var wrap = $('#screenWrap');
    if (!img || !wrap) return;
    if (wrap.classList.contains('is-empty')) {
      $$('.crop-box').forEach(function (box) { box.style.display = 'none'; });
      return;
    }    var rect = wrap.getBoundingClientRect();
    var iw = img.clientWidth || rect.width;
    var ih = img.clientHeight || rect.height;
    if (!iw || !ih || !state || !state.ocr_boxes) return;
    $$('.crop-box').forEach(function (box, i) {
      var b = state.ocr_boxes[i];
      if (!b) { box.style.display = 'none'; return; }
      box.style.display = 'block';
      box.style.left = (b.x / screenW * iw) + 'px';
      box.style.top = (b.y / screenH * ih) + 'px';
      box.style.width = Math.max(8, b.w / screenW * iw) + 'px';
      box.style.height = Math.max(8, b.h / screenH * ih) + 'px';
    });
  }

  async function api(path, opts) {
    var res = await fetch(path, Object.assign({ cache: 'no-store' }, opts || {}));
    var raw = await res.text();
    var data;
    try { data = JSON.parse(raw); } catch (_) { throw new Error('服务返回了非 JSON 内容，请确认打开的是 8770 端口'); }
    if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
    return data;
  }

  async function load() {
    try {
      fill(await api('/api/state'));
      setStatus('已连接导播服务');
    } catch (err) {
      setStatus('未连接 8770 服务：' + err.message, true);
    }
  }

  async function sync() {
    try {
      var data = await api('/api/state', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(collect())
      });
      fill(data.state);
      setStatus('已同步到直播画面 · ' + new Date().toLocaleTimeString());
    } catch (err) {
      setStatus('同步失败：' + err.message, true);
    }
  }

  async function capture() {
    setStatus('正在截取屏幕（自动最小化导播台）…');
    try {
      var data = await api('/api/screen', { method: 'POST' });
      var img = $('#screenImg');
      $('#screenWrap').classList.remove('is-empty');
      img.onload = function () { renderBoxes(); };
      img.src = data.image;
      screenW = data.width;
      screenH = data.height;
      $('#ocrResult').textContent = '屏幕 ' + screenW + ' × ' + screenH + '。把四个框拖到四家点数的位置，再点「读取四家点数」。';
      setStatus('已截屏');
    } catch (err) {
      setStatus('截屏失败：' + err.message, true);
    }
  }

  async function ocr(silent) {
    if (busy) return;
    busy = true;
    if (!silent) setStatus('正在 OCR…');
    try {
      var data = await api('/api/ocr', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ boxes: collect().ocr_boxes, minimize: !silent })
      });
      var ok = 0;
      (data.scores || []).forEach(function (score, i) {
        if (score == null) return;
        var card = $$('.pcard')[i];
        if (!card) return;
        $('[data-f="score"]', card).value = score;
        ok++;
      });
      $('#ocrResult').textContent = '识别结果：' + (data.texts || []).map(function (t, i) {
        return ['东', '南', '西', '北'][i] + ' ' + (data.scores[i] == null ? '—' : data.scores[i]) + (t ? ' [' + t + ']' : '');
      }).join('\n');
      setStatus(ok ? ('OCR 更新 ' + ok + ' 家，正在同步…') : 'OCR 未读到点数，请调整框', !ok);
      if (ok) await sync();
    } catch (err) {
      setStatus('OCR 失败：' + err.message, true);
    } finally {
      busy = false;
    }
  }

  function initBoxes() {
    $$('.crop-box').forEach(function (box) {
      var i = Number(box.getAttribute('data-b'));
      var mode = null, start = null;

      box.addEventListener('pointerdown', function (ev) {
        if (ev.target.tagName === 'I') mode = 'resize';
        else mode = 'move';
        var b = state.ocr_boxes[i];
        start = { x: ev.clientX, y: ev.clientY, b: Object.assign({}, b) };
        box.setPointerCapture(ev.pointerId);
        ev.preventDefault();
      });
      box.addEventListener('pointermove', function (ev) {
        if (!start || !state || !state.ocr_boxes) return;
        var wrap = $('#screenWrap').getBoundingClientRect();
        var dx = (ev.clientX - start.x) / wrap.width * screenW;
        var dy = (ev.clientY - start.y) / wrap.height * screenH;
        var b = state.ocr_boxes[i];
        if (mode === 'move') {
          b.x = Math.max(0, Math.min(screenW - b.w, Math.round(start.b.x + dx)));
          b.y = Math.max(0, Math.min(screenH - b.h, Math.round(start.b.y + dy)));
        } else {
          b.w = Math.max(24, Math.min(screenW - b.x, Math.round(start.b.w + dx)));
          b.h = Math.max(18, Math.min(screenH - b.y, Math.round(start.b.h + dy)));
        }
        renderBoxes();
      });
      box.addEventListener('pointerup', function () {
        start = null;
        if (state.ocr_boxes) {
          var row = $$('.box-row')[i];
          ['x', 'y', 'w', 'h'].forEach(function (k) {
            $('[data-k="' + k + '"]', row).value = state.ocr_boxes[i][k];
          });
        }
      });
    });
    $$('.box-row input').forEach(function (el) {
      el.addEventListener('change', function () {
        var i = Number(el.getAttribute('data-bx'));
        var k = el.getAttribute('data-k');
        if (!state.ocr_boxes[i]) return;
        state.ocr_boxes[i][k] = Math.round(Number(el.value) || 0);
        renderBoxes();
      });
    });
  }

  function fitPreview() {
    var frame = $('.preview-frame');
    var iframe = $('#preview');
    if (!frame || !iframe) return;
    var scale = frame.clientWidth / 1920;
    iframe.style.transform = 'scale(' + scale + ')';
    frame.style.height = Math.round(1080 * scale) + 'px';
  }

  function bind() {
    $('#sync').addEventListener('click', sync);
    $('#capture').addEventListener('click', capture);
    $('#ocr').addEventListener('click', function () { ocr(false); });
    $('#reset').addEventListener('click', async function () {
      if (!confirm('恢复为示例阵容？会覆盖当前导播状态。')) return;
      try {
        fill(await api('/api/state', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}) }));
        setStatus('已恢复示例');
      } catch (err) { setStatus('恢复失败：' + err.message, true); }
    });
    $('#autoOcr').addEventListener('change', function (e) {
      if (autoTimer) { clearInterval(autoTimer); autoTimer = null; }
      if (e.target.checked) {
        autoTimer = setInterval(function () { ocr(true); }, 4000);
        setStatus('自动 OCR 已开启（4 秒）');
      } else {
        setStatus('自动 OCR 已关闭');
      }
    });
    window.addEventListener('resize', function () { fitPreview(); renderBoxes(); });
    window.addEventListener('beforeunload', function () { if (autoTimer) clearInterval(autoTimer); });
  }

  initBoxes();
  bind();
  fitPreview();
  load();
})();
