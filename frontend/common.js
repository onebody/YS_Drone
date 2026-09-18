// 公共工具：API 封装 / token / toast / 导航
(function () {
  // 自动探测子路径前缀（部署在 /homework/ 之类）
  const path = location.pathname;
  let base = '';
  if (path.includes('/admin/')) base = ''; // admin 页面根路径下
  window.API_BASE = base + '/api';

  const TOKEN_KEY = 'ys_token';
  const USER_KEY = 'ys_user';

  window.Auth = {
    token: () => localStorage.getItem(TOKEN_KEY),
    user: () => JSON.parse(localStorage.getItem(USER_KEY) || 'null'),
    set(token, user) {
      localStorage.setItem(TOKEN_KEY, token);
      localStorage.setItem(USER_KEY, JSON.stringify(user));
    },
    clear() {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(USER_KEY);
    },
    needLogin() {
      if (!this.token()) {
        location.href = './index.html#login';
        return true;
      }
      return false;
    }
  };

  window.Api = async function (method, path, body) {
    const headers = { 'Content-Type': 'application/json' };
    const t = Auth.token();
    if (t) headers['Authorization'] = 'Bearer ' + t;
    const resp = await fetch(API_BASE + path, {
      method, headers,
      body: body ? JSON.stringify(body) : undefined,
    });
    if (resp.status === 401) {
      Auth.clear();
      location.href = './index.html#login';
      throw new Error('未登录');
    }
    const data = await resp.json().catch(() => ({}));
    if (resp.status >= 400 || data.code !== 0) {
      throw new Error(data.msg || ('错误 ' + resp.status));
    }
    return data.data;
  };

  window.toast = function (msg) {
    let el = document.getElementById('toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'toast';
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.remove('show'), 2200);
  };

  window.fmtTime = function (sec) {
    sec = Math.max(0, Math.floor(sec));
    const m = Math.floor(sec / 60), s = sec % 60;
    return `${m}:${s.toString().padStart(2, '0')}`;
  };

  // 所有拼进 innerHTML 的动态字段都必须先过 esc()
  const ESC_MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  window.esc = function (v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, c => ESC_MAP[c]);
  };
})();
