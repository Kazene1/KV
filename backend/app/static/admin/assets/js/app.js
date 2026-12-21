/** 后台入口：主题、登录态、hash 路由。 */
import { api, onUnauthorized } from './api.js';
import { $, $$, esc, toast } from './ui.js';
import * as account from './views/account.js';
import * as backup from './views/backup.js';
import * as comments from './views/comments.js';
import * as dashboard from './views/dashboard.js';
import * as editor from './views/editor.js';
import * as login from './views/login.js';
import * as media from './views/media.js';
import * as posts from './views/posts.js';
import * as presentation from './views/presentation.js';
import * as settings from './views/settings.js';
import * as visitors from './views/visitors.js';

const ROUTES = {
  dashboard: { title: '仪表盘', view: dashboard },
  posts: { title: '文章与页面', view: posts },
  editor: { title: '编辑内容', view: editor },
  media: { title: '媒体库', view: media },
  comments: { title: '评论', view: comments },
  presentation: { title: '公告与友链', view: presentation },
  settings: { title: '站点设置', view: settings },
  visitors: { title: '访问统计与 IP', view: visitors },
  backup: { title: '备份与恢复', view: backup },
  account: { title: '账号与安全', view: account },
};

const state = {
  user: null,
  status: null,
  siteUrl: '',
  version: '',
};

const appEl = $('#app');
const viewEl = $('#view');
const bootEl = $('#boot');
const titleEl = $('#page-title');

// ---------------------------------------------------------------- 主题
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem('kv-theme', theme);
  const toggle = $('#theme-toggle');
  const nextIsLight = theme === 'dark';
  const label = nextIsLight ? '切换到浅色模式' : '切换到深色模式';
  toggle.querySelector('use').setAttribute('href', nextIsLight ? '#i-sun' : '#i-moon');
  toggle.setAttribute('aria-label', label);
  toggle.title = label;
}

function initTheme() {
  const saved = localStorage.getItem('kv-theme');
  const preferred = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  applyTheme(saved || preferred);
  $('#theme-toggle').addEventListener('click', () => {
    applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  });
}

// ---------------------------------------------------------------- 路由
function parseHash() {
  const raw = location.hash.replace(/^#\/?/, '');
  const parts = raw.split('/').filter(Boolean);
  const name = parts[0] || 'dashboard';
  return { name: ROUTES[name] ? name : 'dashboard', params: parts };
}

async function route() {
  const { name, params } = parseHash();
  const entry = ROUTES[name];
  titleEl.textContent = entry.title;
  $('#page-sub').textContent = state.status?.blog_host || '本地开发';
  $$('#nav a').forEach((link) => {
    link.setAttribute('aria-current', String(link.dataset.route === name));
  });
  document.body.classList.remove('nav-open');
  $('#menu-toggle').setAttribute('aria-expanded', 'false');
  viewEl.dataset.dirty = '0';

  const ctx = {
    params,
    navigate: (hash) => {
      if (location.hash === hash) route();
      else location.hash = hash;
    },
    siteUrl: state.siteUrl,
    user: state.user,
  };

  try {
    await entry.view.render(viewEl, ctx);
    viewEl.focus({ preventScroll: true });
    window.scrollTo({ top: 0 });
  } catch (error) {
    if (error.status === 401) return showAuth(state.status);
    viewEl.innerHTML = `<div class="card"><div class="error-box">${esc(error.message)}</div></div>`;
  }
}

// ---------------------------------------------------------------- 登录 / 初始化
function showAuth(status) {
  appEl.hidden = true;
  bootEl.hidden = true;
  login.render($('#auth-root'), {
    setupRequired: status?.setup_required,
    blogHost: status?.blog_host || '',
    onDone: async (user) => {
      state.user = user;
      state.status = { ...status, authenticated: true, setup_required: false };
      await startApp();
    },
  });
}

function showApp() {
  document.querySelector('.auth')?.remove();
  bootEl.hidden = true;
  appEl.hidden = false;
  const userEl = $('#current-user');
  userEl.textContent = state.user?.username || '';
  userEl.dataset.initial = (state.user?.username || '?').slice(0, 1);
  $('#version').textContent = state.version ? `v${state.version}` : '';
  const link = $('#open-site');
  link.hidden = !state.siteUrl;
  if (state.siteUrl) link.href = state.siteUrl;
}

// ---------------------------------------------------------------- 启动
async function startApp() {
  if (!state.user) {
    const me = await api.get('/api/admin/me');
    state.user = me.user;
  }
  try {
    const health = await api.get('/api/health');
    state.version = health.version;
  } catch {
    state.version = '';
  }
  showApp();
  if (!location.hash) location.hash = '#/dashboard';
  await route();
}

async function boot() {
  initTheme();
  const drawer = {
    toggle(open = !document.body.classList.contains('nav-open')) {
      document.body.classList.toggle('nav-open', open);
      $('#menu-toggle').setAttribute('aria-expanded', String(open));
    },
  };
  $('#menu-toggle').addEventListener('click', () => drawer.toggle());
  document.addEventListener('click', (event) => {
    if (!document.body.classList.contains('nav-open')) return;
    if (event.target.closest('#sidebar') || event.target.closest('#menu-toggle')) return;
    drawer.toggle(false);
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') drawer.toggle(false);
  });
  window.addEventListener('beforeunload', (event) => {
    if (viewEl.dataset.dirty === '1') event.preventDefault();
  });
  $('#logout').addEventListener('click', async () => {
    try {
      await api.post('/api/admin/logout', {});
    } catch {
      /* 忽略：本地清理更重要 */
    }
    location.reload();
  });
  window.addEventListener('hashchange', () => {
    if (!appEl.hidden) route();
  });
  onUnauthorized(() => showAuth(state.status));

  try {
    const status = await api.get('/api/admin/status');
    state.status = status;
    state.siteUrl = status.blog_host
      ? `${location.protocol}//${status.blog_host}`
      : '';
    if (status.setup_required || !status.authenticated) {
      showAuth(status);
      return;
    }
    state.user = status.user;
    await startApp();
  } catch (error) {
    bootEl.innerHTML = `<div class="card"><div class="error-box">无法连接后端：${esc(error.message)}</div></div>`;
    toast(error.message, 'error');
  }
}

boot();
