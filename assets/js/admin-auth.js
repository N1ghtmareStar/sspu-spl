/* ============================================================
   SSPU SP.League — admin gate
   Static-site gate: hides the recorder UI until a valid admin
   session exists. This is not server-side security; see README.
   ============================================================ */
(function () {
  'use strict';

  const SESSION_KEY = 'spl-admin-session-v1';
  const SESSION_TTL = 8 * 60 * 60 * 1000;

  /* Salted SHA-256 hashes. To change a password, replace salt+hash. */
  const ACCOUNTS = [
    {
      user: 'sspu',
      name: '赛事负责人',
      salt: 'e19f745a32058797',
      hash: '577a7576766814708e11d88ed5d3dfb7877b5d9c656ca5ca04c4a1ff55d8ba23'
    },
    {
      user: 'deepseek',
      name: '技术管理员',
      salt: '8d760f1eb8a493a3',
      hash: '3b67120adba839c813af4acae8ac0efc6c7799c2b10aed67f6b5ec3f55ab5871'
    }
  ];

  const enc = new TextEncoder();

  function toHex(buffer) {
    return Array.from(new Uint8Array(buffer)).map(b => b.toString(16).padStart(2, '0')).join('');
  }

  async function sha256(text) {
    if (!(window.crypto && crypto.subtle)) {
      throw new Error('当前浏览器不支持安全登录，请使用最新版 Chrome / Edge / Safari。');
    }
    return toHex(await crypto.subtle.digest('SHA-256', enc.encode(text)));
  }

  function session() {
    try {
      const s = JSON.parse(sessionStorage.getItem(SESSION_KEY) || 'null');
      if (!s || !s.user || !s.exp || Date.now() > s.exp) return null;
      return ACCOUNTS.find(a => a.user === s.user) || null;
    } catch (err) {
      return null;
    }
  }

  function isAuthed() {
    return !!session();
  }

  function saveSession(user) {
    sessionStorage.setItem(SESSION_KEY, JSON.stringify({
      user,
      exp: Date.now() + SESSION_TTL
    }));
  }

  function logout() {
    sessionStorage.removeItem(SESSION_KEY);
    location.href = 'admin.html';
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, c => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));
  }

  function mount() {
    const app = document.getElementById('app');
    if (!app) return;

    app.innerHTML = `
      <div class="auth-screen">
        <div class="auth-card">
          <div class="auth-kicker">RESTRICTED AREA / 管理员入口</div>
          <h1>录分台<span>.</span></h1>
          <p class="auth-sub">本页面仅向赛事管理员开放。登录状态只保存在当前浏览器标签页，关闭后自动失效。</p>
          <form class="auth-form" id="admin-login" autocomplete="on">
            <label class="auth-field">
              <span>管理员账号</span>
              <input name="user" type="text" inputmode="text" autocomplete="username" autocapitalize="none" spellcheck="false" required placeholder="输入管理员账号"/>
            </label>
            <label class="auth-field">
              <span>密码</span>
              <input name="pass" type="password" autocomplete="current-password" required placeholder="输入密码"/>
            </label>
            <p class="auth-error" id="admin-login-error" role="alert"></p>
            <button class="btn btn-primary auth-submit" type="submit">进入录分台</button>
          </form>
          <div class="auth-foot">
            <a href="index.html">← 返回首页</a>
            <span>SSPU SP.League · SEASON 02</span>
          </div>
        </div>
      </div>`;

    const form = document.getElementById('admin-login');
    const error = document.getElementById('admin-login-error');
    const submit = form.querySelector('button[type="submit"]');

    form.addEventListener('submit', async function (event) {
      event.preventDefault();
      error.textContent = '';
      const rawUser = form.elements.user.value.trim().toLowerCase();
      const pass = form.elements.pass.value;
      const account = ACCOUNTS.find(a => a.user === rawUser);

      if (!account || !pass) {
        error.textContent = '账号或密码不正确。';
        return;
      }

      submit.disabled = true;
      submit.textContent = '验证中…';

      try {
        const digest = await sha256(account.salt + ':' + pass);
        await new Promise(resolve => setTimeout(resolve, 220));
        if (digest !== account.hash) {
          error.textContent = '账号或密码不正确。';
          form.elements.pass.value = '';
          form.elements.pass.focus();
          return;
        }
        saveSession(account.user);
        app.innerHTML = '';
        if (window.SPL && SPL.pages && SPL.pages.admin) {
          SPL.pages.admin();
          if (SPL.reveal) SPL.reveal();
        } else {
          location.reload();
        }
      } catch (err) {
        error.textContent = err.message || '登录失败，请稍后重试。';
      } finally {
        submit.disabled = false;
        submit.textContent = '进入录分台';
      }
    });

    const first = form.querySelector('input[name="user"]');
    if (first) first.focus();
  }

  document.addEventListener('click', function (event) {
    const logoutButton = event.target.closest('[data-admin-logout]');
    if (!logoutButton) return;
    event.preventDefault();
    logout();
  });

  window.SPL_ADMIN = {
    accounts: ACCOUNTS.map(a => ({ user: a.user, name: a.name })),
    current: () => {
      const account = session();
      return account ? { user: account.user, name: account.name } : null;
    },
    isAuthed,
    mount,
    logout
  };
})();
