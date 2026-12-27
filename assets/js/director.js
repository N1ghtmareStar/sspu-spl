(function () {
  'use strict';

  var state = null;
  var screenW = 1920, screenH = 1080;
  var autoTimer = null;
  var busy = false;
  var formRevision = 0;
  var syncRequestSequence = 0;
  var localMode = !!document.querySelector('meta[name="director-local-mode"]');
  var tokenMeta = document.querySelector('meta[name="director-api-token"]');
  var apiToken = tokenMeta ? tokenMeta.getAttribute('content') : '';
  var sessionExpired = false;
  var captureStatus = null;
  var captureModeChoice = 'desktop';
  var windows = [];
  var selectedHwnd = null;
  var captureBusy = false;
  var captureRequestSequence = 0;
  var screenRequestSequence = 0;
  var screenLoaded = false;
  var captureNotice = '';
  var captureNoticeError = false;
  var CAPTURE_CODES = {
    capture_switching: '采集模式正在切换',
    calibration_required: '尚未校准 ROI',
    window_not_selected: '尚未选择并验证窗口',
    window_size_changed: '窗口尺寸已变化，请重新校准 ROI',
    black_frame: '采集到全黑画面',
    window_closed: '目标窗口已关闭',
    target_window_invalid: '目标窗口不存在或已关闭',
    capture_closed: '采集服务已关闭',
    window_capture_unavailable: '窗口采集不可用',
    window_identity_incomplete: '窗口身份信息不完整',
    invalid_hwnd: '窗口选择无效'
  };

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function val(id) { var el = document.getElementById(id); return el ? el.value.trim() : ''; }
  function setStatus(msg, err) {
    var el = $('#status');
    el.textContent = msg;
    el.className = 'status' + (err ? ' err' : '');
  }
  function setConnection(label) {
    var el = $('#conn');
    if (el) el.textContent = label;
  }
  function disableApiControls() {
    ['sync', 'capture', 'ocr', 'reset', 'autoOcr', 'modeDesktop', 'modeWindow',
      'refreshWindows', 'windowSelect', 'applyWindow', 'restoreDesktop', 'calibrateRoi',
      ].forEach(function (id) {
      var el = document.getElementById(id);
      if (el) el.disabled = true;
    });
  }
  function fmt(n) {
    n = Number(n);
    return Number.isFinite(n) ? n.toLocaleString('en-US') : '';
  }
  function isApiAvailable() {
    return localMode && !!apiToken && !sessionExpired;
  }
  function captureCodeLabel(code) {
    return CAPTURE_CODES[code] || code || '';
  }
  function captureReasonText(status) {
    if (!status) return '采集状态尚未读取';
    var label = captureCodeLabel(status.code);
    return status.reason || label || '采集源不可用';
  }
  function captureOcrAvailable() {
    if (!isApiAvailable() || captureBusy || captureIsSwitching() || !captureStatus) return false;
    if (captureStatus.mode === 'desktop') return !captureStatus.paused;
    return captureStatus.mode === 'window' && captureStatus.state === 'ready' && !captureStatus.paused;
  }
  function captureIsSwitching() {
    return !!(captureStatus && captureStatus.code === 'capture_switching');
  }
  function setCaptureNotice(message, isError) {
    captureNotice = message || '';
    captureNoticeError = !!isError;
    renderCaptureStatus();
  }
  function renderWindowOptions() {
    var select = $('#windowSelect');
    if (!select) return;
    select.innerHTML = '';
    var placeholder = document.createElement('option');
    placeholder.value = '';
    placeholder.textContent = windows.length ? '请选择目标窗口' : '没有可用窗口';
    select.appendChild(placeholder);
    windows.forEach(function (win) {
      var option = document.createElement('option');
      option.value = String(win.hwnd);
      var label = (win.title || '(无标题窗口)') + ' · ' + (win.process_name || '未知进程') +
        ' · PID ' + (win.pid || '?');
      if (win.minimized) label += ' · 最小化';
      option.textContent = label;
      select.appendChild(option);
    });
    if (selectedHwnd != null && !windows.some(function (win) { return Number(win.hwnd) === selectedHwnd; })) {
      selectedHwnd = null;
    }
    select.value = selectedHwnd == null ? '' : String(selectedHwnd);
  }
  function renderWindowMeta() {
    var meta = $('#windowMeta');
    if (!meta) return;
    var selected = windows.filter(function (win) { return Number(win.hwnd) === selectedHwnd; })[0];
    if (selected) {
      meta.textContent = '已选：' + (selected.title || '(无标题窗口)') +
        ' · ' + (selected.process_name || '未知进程') +
        ' · PID ' + (selected.pid || '?') +
        ' · HWND ' + selected.hwnd +
        (selected.minimized ? ' · 当前最小化' : '');
      return;
    }
    if (captureStatus && captureStatus.window) {
      var win = captureStatus.window;
      meta.textContent = '当前采集目标：' + (win.title || '(无标题窗口)') +
        ' · ' + (win.process_name || '未知进程') +
        ' · PID ' + (win.pid || '?') +
        '（窗口选择不自动绑定，异常后请刷新并手动重选）';
      return;
    }
    meta.textContent = '尚未选择窗口；选择窗口后点击「启动窗口采集」。';
  }
  function setCaptureModeActive(el, active) {
    if (!el) return;
    if (el.classList && typeof el.classList.toggle === 'function') {
      el.classList.toggle('is-active', active);
      return;
    }
    if (typeof el.className === 'string') {
      var classes = el.className.split(/\s+/).filter(function (name) {
        return name && name !== 'is-active';
      });
      if (active) classes.push('is-active');
      el.className = classes.join(' ');
    }
  }
  function renderCaptureStatus() {
    var statusEl = $('#captureStatus');
    var messageEl = $('#captureMessage');
    var available = isApiAvailable();
    if (statusEl) {
      var text = '';
      var cls = 'capture-status';
      if (!captureStatus) {
        text = '采集状态不可用';
        cls += ' is-error';
      } else {
        var modeText = captureStatus.mode === 'window' ? '窗口采集' : '桌面截图';
        var stateText = captureStatus.state === 'ready' ? '可用' :
          captureStatus.state === 'paused' ? '已暂停' :
          captureStatus.state === 'desktop' ? '桌面模式' : (captureStatus.state || '未知状态');
        text = modeText + ' · ' + stateText;
        if (captureStatus.paused) text += ' · ' + captureReasonText(captureStatus);
        if (captureStatus.window) text += ' · ' + (captureStatus.window.title || '(无标题窗口)');
        if (captureStatus.sequence != null) text += ' · 帧 ' + captureStatus.sequence;
        if (captureStatus.paused) cls += ' is-paused';
        else if (captureStatus.mode === 'desktop' || captureStatus.state === 'ready') cls += ' is-ready';
      }
      statusEl.textContent = text;
      statusEl.className = cls;
    }
    if (messageEl) {
      messageEl.textContent = captureNotice || (captureStatus && captureStatus.paused
        ? 'OCR 已暂停：' + captureReasonText(captureStatus)
        : '');
      messageEl.className = 'capture-message' + (captureNoticeError ? ' is-error' : '');
    }
    renderWindowMeta();
    var disabled = !available || captureBusy || captureIsSwitching();
    var busyAll = disabled || busy;
    var ids = ['modeDesktop', 'modeWindow', 'refreshWindows'];
    ids.forEach(function (id) {
      var el = document.getElementById(id);
      if (el) el.disabled = disabled;
    });
    var desktopBtn = $('#modeDesktop');
    var windowBtn = $('#modeWindow');
    if (desktopBtn) setCaptureModeActive(desktopBtn, captureModeChoice === 'desktop');
    if (windowBtn) setCaptureModeActive(windowBtn, captureModeChoice === 'window');
    var select = $('#windowSelect');
    if (select) select.disabled = disabled || !windows.length;
    var apply = $('#applyWindow');
    if (apply) apply.disabled = disabled || captureModeChoice !== 'window' || selectedHwnd == null;
    var desktop = $('#restoreDesktop');
    if (desktop) desktop.disabled = disabled || (!!captureStatus && captureStatus.mode === 'desktop');
    var calibrate = $('#calibrateRoi');
    if (calibrate) calibrate.disabled = disabled || !captureStatus || captureStatus.mode !== 'window' || !screenLoaded || busy;
    var captureBtn = $('#capture');
    if (captureBtn) captureBtn.disabled = busyAll;
    var ocrBtn = $('#ocr');
    if (ocrBtn) ocrBtn.disabled = !captureOcrAvailable() || busy;
    var syncBtn = $('#sync');
    if (syncBtn) syncBtn.disabled = disabled;
    var auto = $('#autoOcr');
    if (auto) auto.disabled = !available;
  }
  function markFormChanged() {
    formRevision++;
  }
  function onStateFormChange(event) {
    var target = event.target;
    if (target && typeof target.matches === 'function' &&
        target.matches('#event, #date, #match, #table, #time, .pcard input, .pcard select, .box-row input, .box-row select')) {
      markFormChanged();
    }
  }

  function collect() {
    if (!state) state = {};
    state.event = val('event');
    state.date = val('date');
    state.match = val('match');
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
    // Capture config is owned exclusively by /api/capture.
    delete state.capture;
    return state;
  }

  function fill(s) {
    markFormChanged();
    state = s;
    ['event', 'date', 'match', 'table', 'time'].forEach(function (k) {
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
    }
    var rect = wrap.getBoundingClientRect();
    var iw = img.clientWidth || rect.width;
    var ih = img.clientHeight || rect.height;
    if (!iw || !ih || !state) return;
    $$('.crop-box').forEach(function (box) {
      var b = (state.ocr_boxes || [])[Number(box.getAttribute('data-b'))];
      if (!b) { box.style.display = 'none'; return; }
      box.style.display = 'block';
      box.style.left = (b.x / screenW * iw) + 'px';
      box.style.top = (b.y / screenH * ih) + 'px';
      box.style.width = Math.max(8, b.w / screenW * iw) + 'px';
      box.style.height = Math.max(8, b.h / screenH * ih) + 'px';
    });
  }

  async function api(path, opts) {
    if (!localMode || !apiToken || sessionExpired) {
      throw new Error('本地安全会话不可用；请从启动脚本打开导播台并刷新页面。');
    }
    var request = Object.assign({ cache: 'no-store' }, opts || {});
    request.headers = Object.assign({}, request.headers || {});
    request.headers['X-Director-Token'] = apiToken;
    var res = await fetch(path, request);
    if (res.status === 401) {
      sessionExpired = true;
      setConnection('SESSION EXPIRED');
      setStatus('本地安全会话已失效；请刷新页面重新连接。', true);
      disableApiControls();
      throw new Error('本地安全会话已失效；请刷新页面重新连接。');
    }
    var raw = await res.text();
    var data;
    try { data = JSON.parse(raw); } catch (_) { throw new Error('服务返回了非 JSON 内容，请确认打开的是 8770 端口'); }
    if (!res.ok) {
      var error = new Error(data.error || ('HTTP ' + res.status));
      error.code = data.code || null;
      error.status = res.status;
      throw error;
    }
    return data;
  }

  async function load() {
    if (!localMode) {
      setConnection('STATIC / LOCAL ONLY');
      setStatus('导播控制仅在本地服务模式可用；静态托管不会连接本机服务。', true);
      disableApiControls();
      return;
    }
    if (!apiToken) {
      setConnection('SESSION MISSING');
      setStatus('未取得本地安全会话；请通过启动脚本重新打开导播台。', true);
      disableApiControls();
      return;
    }
    try {
      var initialState = await api('/api/state');
      fill(initialState);
      setConnection('LOCAL / 8770');
      var captureOk = true;
      if (initialState && initialState.capture) {
        captureOk = await loadCaptureStatus();
      } else {
        captureStatus = null;
        renderCaptureStatus();
      }
      setStatus(captureOk ? '已连接导播服务' : '已连接，但采集状态读取失败', !captureOk);
    } catch (err) {
      if (!sessionExpired) {
        setConnection('DISCONNECTED');
        setStatus('未连接 8770 服务：' + err.message, true);
      }
    }
  }

  async function loadCaptureStatus() {
    try {
      var data = await api('/api/capture');
      captureStatus = data.capture || null;
      if (captureStatus) captureModeChoice = captureStatus.mode === 'window' ? 'window' : 'desktop';
      if (!captureNoticeError) captureNotice = '';
      renderCaptureStatus();
      return true;
    } catch (err) {
      captureStatus = null;
      captureNotice = '读取采集状态失败：' + err.message;
      captureNoticeError = true;
      renderCaptureStatus();
      return false;
    }
  }

  async function refreshWindows() {
    if (!isApiAvailable() || captureBusy || captureIsSwitching()) return;
    captureBusy = true;
    captureNotice = '正在刷新窗口列表…';
    captureNoticeError = false;
    renderCaptureStatus();
    try {
      var data = await api('/api/windows');
      windows = Array.isArray(data.windows) ? data.windows : [];
      if (selectedHwnd != null && !windows.some(function (win) { return Number(win.hwnd) === selectedHwnd; })) {
        selectedHwnd = null;
      }
      renderWindowOptions();
      captureNotice = windows.length ? '窗口列表已刷新；请选择目标窗口。' : '未找到可选择的窗口。';
      captureNoticeError = false;
    } catch (err) {
      windows = [];
      selectedHwnd = null;
      renderWindowOptions();
      captureNotice = '刷新窗口失败：' + err.message;
      captureNoticeError = true;
      setStatus('刷新窗口失败：' + err.message, true);
    } finally {
      captureBusy = false;
      renderCaptureStatus();
    }
  }

  async function applyWindow() {
    if (!isApiAvailable() || captureBusy || busy || captureIsSwitching()) return;
    if (captureModeChoice !== 'window') {
      setCaptureNotice('请先选择「窗口采集」模式。', true);
      return;
    }
    if (selectedHwnd == null) {
      setCaptureNotice('请先刷新窗口列表并选择目标窗口。', true);
      return;
    }
    var sequence = ++captureRequestSequence;
    captureBusy = true;
    captureNotice = '正在启动窗口采集并等待首帧…';
    captureNoticeError = false;
    renderCaptureStatus();
    var started = false;
    try {
      var data = await api('/api/capture', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: 'window', hwnd: selectedHwnd, roi: null })
      });
      if (sequence !== captureRequestSequence) return;
      captureStatus = data.capture || null;
      captureModeChoice = 'window';
      captureNotice = '窗口采集已启动；请刷新当前帧并校准 ROI。';
      captureNoticeError = false;
      started = true;
      setStatus('窗口采集已启动');
    } catch (err) {
      if (sequence !== captureRequestSequence) return;
      captureNotice = '窗口采集失败：' + err.message;
      captureNoticeError = true;
      setStatus('窗口采集失败：' + err.message, true);
      await loadCaptureStatus();
    } finally {
      if (sequence === captureRequestSequence) {
        captureBusy = false;
        renderCaptureStatus();
      }
    }
    if (started) await capture();
  }

  async function restoreDesktop() {
    if (!isApiAvailable() || captureBusy || busy || captureIsSwitching()) return;
    var sequence = ++captureRequestSequence;
    captureBusy = true;
    captureNotice = '正在恢复桌面截图…';
    captureNoticeError = false;
    renderCaptureStatus();
    try {
      var data = await api('/api/capture', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: 'desktop' })
      });
      if (sequence !== captureRequestSequence) return;
      captureStatus = data.capture || null;
      captureModeChoice = 'desktop';
      captureNotice = '已恢复桌面截图；请刷新当前帧。';
      captureNoticeError = false;
      clearPreview();
      setStatus('已恢复桌面采集');
    } catch (err) {
      if (sequence !== captureRequestSequence) return;
      captureNotice = '恢复桌面失败：' + err.message;
      captureNoticeError = true;
      setStatus('恢复桌面失败：' + err.message, true);
      await loadCaptureStatus();
    } finally {
      if (sequence === captureRequestSequence) {
        captureBusy = false;
        renderCaptureStatus();
      }
    }
  }

  async function calibrateRoi() {
    if (!isApiAvailable() || captureBusy || busy || captureIsSwitching()) return;
    if (!captureStatus || captureStatus.mode !== 'window') {
      setCaptureNotice('只有窗口采集模式需要校准 ROI。', true);
      return;
    }
    if (!screenLoaded || !screenW || !screenH) {
      setCaptureNotice('请先刷新当前帧，再校准 ROI。', true);
      return;
    }
    var sequence = ++captureRequestSequence;
    captureBusy = true;
    captureNotice = '正在校准当前帧尺寸…';
    captureNoticeError = false;
    renderCaptureStatus();
    try {
      var data = await api('/api/capture', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: 'window', roi: { width: screenW, height: screenH } })
      });
      if (sequence !== captureRequestSequence) return;
      captureStatus = data.capture || null;
      captureNotice = 'ROI 已按当前帧 ' + screenW + ' × ' + screenH + ' 校准。';
      captureNoticeError = false;
      setStatus('ROI 校准完成');
    } catch (err) {
      if (sequence !== captureRequestSequence) return;
      captureNotice = '校准失败：' + err.message;
      captureNoticeError = true;
      setStatus('校准失败：' + err.message, true);
      await loadCaptureStatus();
    } finally {
      if (sequence === captureRequestSequence) {
        captureBusy = false;
        renderCaptureStatus();
      }
    }
  }

  function clearPreview() {
    screenW = 1920;
    screenH = 1080;
    screenLoaded = false;
    var img = $('#screenImg');
    var wrap = $('#screenWrap');
    if (img) img.removeAttribute('src');
    if (wrap) wrap.classList.add('is-empty');
    renderBoxes();
  }

  async function sync() {
    var requestSequence = ++syncRequestSequence;
    var requestRevision = formRevision;
    try {
      var data = await api('/api/state', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(collect())
      });
      if (requestSequence !== syncRequestSequence || requestRevision !== formRevision) return;
      fill(data.state);
      setStatus('已同步到直播画面 · ' + new Date().toLocaleTimeString());
    } catch (err) {
      if (requestSequence === syncRequestSequence && requestRevision === formRevision) {
        setStatus('同步失败：' + err.message, true);
      }
    }
  }

  async function capture() {
    if (!isApiAvailable() || captureBusy || busy || captureIsSwitching()) return;
    var sequence = ++screenRequestSequence;
    captureBusy = true;
    captureNotice = '正在刷新当前帧…';
    captureNoticeError = false;
    renderCaptureStatus();
    try {
      var data = await api('/api/screen', { method: 'POST' });
      if (sequence !== screenRequestSequence) return;
      var img = $('#screenImg');
      var wrap = $('#screenWrap');
      screenW = data.width;
      screenH = data.height;
      screenLoaded = false;
      if (wrap) wrap.classList.remove('is-empty');
      if (img) {
        img.onload = function () {
          screenLoaded = true;
          renderBoxes();
          renderCaptureStatus();
        };
        img.onerror = function () {
          screenLoaded = false;
          setCaptureNotice('当前帧图片无法显示，请重新刷新。', true);
        };
        img.src = data.image;
      }
      if (!captureStatus) {
        captureStatus = { mode: data.mode || 'desktop', window: null, roi: null,
          paused: false, state: data.mode === 'window' ? 'ready' : 'desktop',
          code: null, reason: null, sequence: null };
      }
      captureStatus.mode = data.mode || captureStatus.mode;
      captureStatus.sequence = data.frame_sequence;
      if (data.ocr_paused) {
        captureStatus.paused = true;
        captureStatus.state = 'paused';
        captureStatus.code = data.ocr_pause_code || captureStatus.code || null;
        captureStatus.reason = data.ocr_pause_reason || captureStatus.reason || 'OCR 已暂停';
        captureNotice = '当前帧已刷新；OCR 暂停：' + captureReasonText(captureStatus);
        captureNoticeError = false;
        setStatus('已刷新当前帧（OCR 暂停）');
      } else {
        captureStatus.paused = false;
        captureStatus.code = null;
        captureStatus.reason = null;
        if (captureStatus.mode === 'desktop') {
          captureStatus.state = 'desktop';
          captureNotice = '当前帧已刷新；可调整四框并读取点数。';
        } else {
          captureStatus.state = 'ready';
          captureNotice = '当前帧已刷新；可调整四框并校准 ROI。';
        }
        captureNoticeError = false;
        setStatus('已刷新当前帧');
      }
      var ocrResult = $('#ocrResult');
      if (ocrResult) {
        ocrResult.textContent = '当前帧 ' + screenW + ' × ' + screenH +
          '。把四个框拖到四家点数的位置' +
          (captureStatus.mode === 'window' ? '，然后点击「以当前帧校准 ROI」。' : '，再点「读取四家点数」。');
      }
    } catch (err) {
      if (sequence !== screenRequestSequence) return;
      captureNotice = '刷新当前帧失败：' + err.message;
      captureNoticeError = true;
      setStatus('刷新当前帧失败：' + err.message, true);
      await loadCaptureStatus();
    } finally {
      if (sequence === screenRequestSequence) {
        captureBusy = false;
        renderCaptureStatus();
      }
    }
  }

  async function ocr(silent) {
    if (busy || captureBusy) return;
    if (!captureOcrAvailable()) {
      if (!silent) {
        var reason = captureStatus ? captureReasonText(captureStatus) : '采集状态尚未读取';
        setStatus('OCR 已暂停：' + reason, true);
        var pausedResult = $('#ocrResult');
        if (pausedResult) pausedResult.textContent = 'OCR 已暂停：' + reason;
      }
      renderCaptureStatus();
      return;
    }
    busy = true;
    renderCaptureStatus();
    if (!silent) setStatus('正在 OCR…');
    try {
      var data = await api('/api/ocr', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ boxes: collect().ocr_boxes, minimize: !silent })
      });
      if (data.paused) {
        if (!captureStatus) captureStatus = { mode: data.mode || null, window: null, roi: null };
        captureStatus.mode = data.mode || captureStatus.mode;
        captureStatus.paused = true;
        captureStatus.state = 'paused';
        captureStatus.code = data.code || null;
        captureStatus.reason = data.reason || 'OCR 已暂停';
        captureStatus.sequence = data.frame_sequence;
        var pausedReason = captureReasonText(captureStatus);
        $('#ocrResult').textContent = 'OCR 已暂停：' + pausedReason;
        setStatus('OCR 已暂停：' + pausedReason, true);
        return;
      }
      if (captureStatus) {
        captureStatus.paused = false;
        captureStatus.code = null;
        captureStatus.reason = null;
        if (captureStatus.mode === 'window') captureStatus.state = 'ready';
      }
      var seats = ['东', '南', '西', '北'];
      var scores = Array.isArray(data.scores) ? data.scores : [];
      var texts = Array.isArray(data.texts) ? data.texts : [];
      var ok = 0;
      var failedSeats = [];
      seats.forEach(function (seat, i) {
        var score = scores[i];
        if (typeof score !== 'number' || !Number.isFinite(score)) {
          failedSeats.push(seat);
          return;
        }
        var card = $$('.pcard')[i];
        if (!card) {
          failedSeats.push(seat);
          return;
        }
        $('[data-f="score"]', card).value = score;
        ok++;
      });
      if (ok) markFormChanged();
      $('#ocrResult').textContent = '识别结果：' + seats.map(function (seat, i) {
        var score = scores[i];
        var text = texts[i] || '';
        return seat + ' ' + (score == null ? '—' : score) + (text ? ' [' + text + ']' : '');
      }).join('\n');
      if (!ok) {
        setStatus('OCR 未读到点数：' + failedSeats.join('、') + '；原点数未修改', true);
        return;
      }

      var blankFailedSeats = failedSeats.filter(function (seat) {
        var card = $$('.pcard')[seats.indexOf(seat)];
        var input = card && $('[data-f="score"]', card);
        return !input || !input.value.trim();
      });
      if (blankFailedSeats.length) {
        setStatus('OCR 更新 ' + ok + ' 家；未识别：' + failedSeats.join('、') +
          '；' + blankFailedSeats.join('、') + ' 点数为空，本次未同步。', true);
        return;
      }

      var failureNote = failedSeats.length
        ? '；' + failedSeats.join('、') + ' 未识别，保留原点数'
        : '';
      setStatus('OCR 更新 ' + ok + ' 家' + failureNote + '，正在同步…');
      await sync();
    } catch (err) {
      setStatus('OCR 失败：' + err.message, true);
    } finally {
      busy = false;
      renderCaptureStatus();
    }
  }

  function initBoxes() {
    $$('.crop-box').forEach(function (box) {
      var i = Number(box.getAttribute('data-b'));
      var mode = null, start = null;

      function currentBox() {
        return state.ocr_boxes ? state.ocr_boxes[i] : null;
      }

      box.addEventListener('pointerdown', function (ev) {
        var current = currentBox();
        if (!current) return;
        if (ev.target.tagName === 'I') mode = 'resize';
        else mode = 'move';
        start = { x: ev.clientX, y: ev.clientY, b: Object.assign({}, current) };
        box.setPointerCapture(ev.pointerId);
        ev.preventDefault();
      });
      box.addEventListener('pointermove', function (ev) {
        if (!start || !state) return;
        var wrap = $('#screenWrap').getBoundingClientRect();
        var dx = (ev.clientX - start.x) / wrap.width * screenW;
        var dy = (ev.clientY - start.y) / wrap.height * screenH;
        var b = currentBox();
        if (!b) return;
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
          markFormChanged();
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
    document.addEventListener('input', onStateFormChange);
    document.addEventListener('change', onStateFormChange);
    $('#sync').addEventListener('click', sync);
    $('#capture').addEventListener('click', capture);
    $('#ocr').addEventListener('click', function () { ocr(false); });
    $('#modeDesktop').addEventListener('click', function () {
      captureModeChoice = 'desktop';
      renderCaptureStatus();
    });
    $('#modeWindow').addEventListener('click', function () {
      captureModeChoice = 'window';
      renderCaptureStatus();
    });
    $('#refreshWindows').addEventListener('click', refreshWindows);
    $('#windowSelect').addEventListener('change', function (e) {
      selectedHwnd = e.target.value ? Number(e.target.value) : null;
      renderCaptureStatus();
    });
    $('#applyWindow').addEventListener('click', applyWindow);
    $('#restoreDesktop').addEventListener('click', restoreDesktop);
    $('#calibrateRoi').addEventListener('click', calibrateRoi);
    $('#reset').addEventListener('click', async function () {
      if (!captureStatus || captureStatus.mode === 'window') {
        setStatus('采集状态尚未确认或在窗口模式下；请先恢复桌面采集再恢复示例。', true);
        return;
      }
      if (!confirm('恢复为示例阵容？会覆盖当前导播状态。')) return;
      markFormChanged();
      try {
        fill(await api('/api/state', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}) }));
        await loadCaptureStatus();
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
      renderCaptureStatus();
    });
    window.addEventListener('resize', function () { fitPreview(); renderBoxes(); });
    window.addEventListener('beforeunload', function () {
      if (autoTimer) clearInterval(autoTimer);
    });
  }

  initBoxes();
  bind();
  fitPreview();
  renderCaptureStatus();
  load();
})();
