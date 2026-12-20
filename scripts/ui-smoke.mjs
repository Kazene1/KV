#!/usr/bin/env node
/**
 * 后台 SPA 的无浏览器冒烟测试。
 *
 * 目的：在没有 Chromium 的环境（CI、沙箱、纯终端）里，也能验证每个视图能渲染、
 * 能跟真实后端对话、常用的 DOM 交互不报错。它不替代真人点一遍，但能挡住
 * 「改完 CSS/JS 页面直接白屏」这类最贵的错误。
 *
 * 用法：
 *   # 1. 起后端（任意 KV_HOME）
 *   cd backend && KV_HOME=.. ../.venv/bin/uvicorn app.main:app --port 8080
 *   # 2. 安装依赖并运行
 *   npm install            # 只有 jsdom 一个依赖
 *   KV_USER=admin KV_PASSWORD=… npm run ui:smoke
 *
 * 环境变量：KV_BASE（默认 http://127.0.0.1:8080）、KV_USER、KV_PASSWORD。
 *
 * 依赖 jsdom 而不是 Playwright：不需要下载浏览器，几十秒跑完。
 */
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';
import { JSDOM } from 'jsdom';

const require = createRequire(import.meta.url);
const jsdomVersion = require('jsdom/package.json').version;

const BASE = process.env.KV_BASE || 'http://127.0.0.1:8080';
const USER = process.env.KV_USER || 'demo';
const PASSWORD = process.env.KV_PASSWORD || '';
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const JS_DIR = path.join(ROOT, 'backend/app/static/admin/assets/js');

let cookie = '';

async function callApi(pathname, init = {}) {
  const response = await fetch(new URL(pathname, BASE), {
    ...init,
    headers: { Accept: 'application/json', ...(cookie ? { Cookie: cookie } : {}), ...(init.headers || {}) },
  });
  const setCookie = response.headers.getSetCookie?.() || [];
  if (setCookie.length) cookie = setCookie.map((item) => item.split(';')[0]).join('; ');
  return response;
}

async function login() {
  const response = await callApi('/api/admin/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Origin: BASE },
    body: JSON.stringify({ username: USER, password: PASSWORD }),
  });
  if (!response.ok) {
    throw new Error(`登录失败（HTTP ${response.status}）：检查 KV_USER / KV_PASSWORD`);
  }
}

/** 搭一个尽量接近浏览器的全局环境，然后把真实页面 HTML 装进去。 */
async function makeDom() {
  const html = await (await fetch(new URL('/admin/', BASE))).text();
  const dom = new JSDOM(html, { url: new URL('/admin/', BASE).href, runScripts: 'outside-only' });
  const { window } = dom;

  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });

  const nativeFetch = globalThis.fetch;
  window.fetch = (input, init = {}) => {
    const url = new URL(typeof input === 'string' ? input : input.url, BASE);
    return nativeFetch(url, {
      ...init,
      headers: { ...(init.headers || {}), ...(cookie ? { Cookie: cookie } : {}) },
    }).then((response) => {
      const setCookie = response.headers.getSetCookie?.() || [];
      if (setCookie.length) cookie = setCookie.map((item) => item.split(';')[0]).join('; ');
      return response;
    });
  };

  globalThis.window = window;
  globalThis.document = window.document;
  globalThis.fetch = window.fetch;
  globalThis.localStorage = window.localStorage;
  globalThis.HTMLElement = window.HTMLElement;
  globalThis.HTMLInputElement = window.HTMLInputElement;
  globalThis.Event = window.Event;
  globalThis.FormData = window.FormData;
  globalThis.Node = window.Node;
  globalThis.location = window.location;
  return dom;
}

const load = (name) => import(pathToFileURL(path.join(JS_DIR, name)).href);

const results = [];
function check(name, fn) {
  return async () => {
    const started = Date.now();
    document.body.replaceChildren();
    try {
      await fn();
      results.push({ name, ok: true, ms: Date.now() - started });
    } catch (error) {
      results.push({ name, ok: false, ms: Date.now() - started, error });
    }
  };
}

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

let currentNode = null;

function mount() {
  // 每个用例从「干净的 body + 全新的容器」开始：视图之间不会互相污染，
  // 也不会因为上一个用例残留的事件监听/定时器影响判断。
  const node = document.createElement('div');
  node.className = 'viewport';
  document.body.replaceChildren(node);
  currentNode = node;
  return node;
}

/** 失败时贴一份最小的 DOM 现场，方便在没有日志下载权限时定位。 */
function domSnapshot() {
  const node = currentNode;
  if (!node) return 'dom: 没有挂载节点';
  const html = node.innerHTML.replace(/\s+/g, " ");
  return `dom: connected=${node.isConnected} children=${node.childElementCount} html=${html.length}B head="${html.slice(0, 180)}"`;
}

function context(params = [], overrides = {}) {
  return {
    params,
    navigate() {},
    siteUrl: BASE,
    user: { username: USER },
    ...overrides,
  };
}

const CASES = [
  check('仪表盘渲染', async () => {
    const view = await load('views/dashboard.js');
    const node = mount();
    await view.render(node, context(['dashboard']));
    assert(node.querySelector('.grid-cards .stat'), '缺少统计卡片');
    assert(node.querySelector('.dashboard-start .btn[href="#/editor"]'), '缺少写新文章入口');
    assert(node.querySelector('a[href="#/settings/build"]'), '缺少构建详情入口');
    assert(!node.querySelector('.chart, [data-action="build"]'), '保留了重复构建按钮或访客图表');
  }),

  check('文章列表 + 筛选器', async () => {
    const view = await load('views/posts.js');
    const node = mount();
    await view.render(node, context(['posts']));
    assert(node.querySelector('table tbody tr'), '没有文章行（演示数据为空？）');
    assert(node.querySelector('#filter-status'), '缺少状态筛选');
    assert(node.querySelector('.post-title a'), '缺少标题链接');
  }),

  check('编辑器：新建 + 脏标记 + 字数', async () => {
    const view = await load('views/editor.js');
    const node = mount();
    await view.render(node, context(['editor']));
    assert(node.querySelector('.editor__main'), '缺少正文区');
    assert(node.querySelector('.md-toolbar button'), '缺少 Markdown 工具栏');

    const textarea = node.querySelector('textarea[name="content"]');
    textarea.value = '## 标题\n\n这是正文，包含中文与 English。';
    textarea.dispatchEvent(new window.Event('input', { bubbles: true }));
    assert(node.querySelector('.editor__main.is-dirty'), '输入后没有标记为未保存');
    assert(/\d+ 字/.test(node.querySelector('#word-count').textContent), '字数没有更新');
  }),

  check('媒体库渲染', async () => {
    const view = await load('views/media.js');
    const node = mount();
    await view.render(node, context(['media']));
    assert(node.querySelector('#upload-zone'), '缺少上传区');
    assert(node.querySelector('#media-grid'), '缺少媒体网格');
  }),

  check('评论列表', async () => {
    const view = await load('views/comments.js');
    const node = mount();
    await view.render(node, context(['comments']));
    assert(node.querySelector('.card'), '页面没有渲染出卡片');
  }),

  check('后台导航包含已接通的模块', async () => {
    const response = await fetch(`${BASE}/admin/`);
    assert(response.ok, '后台入口不可访问');
    const { document: page } = new JSDOM(await response.text()).window;
    const routes = [...page.querySelectorAll('#nav [data-route]')].map((link) => link.dataset.route);
    assert(routes.join(',') === 'dashboard,posts,media,comments,presentation,settings,visitors,backup,account', `导航不匹配：${routes}`);
    assert(page.querySelectorAll('a[aria-label="打开博客"]').length === 1, '打开博客入口重复');
  }),

  check('公告与友链表单及排序', async () => {
    const view = await load('views/presentation.js');
    const node = mount();
    await view.render(node, context(['presentation']));
    assert(node.querySelector('[name="announcement"]'), '缺少公告输入框');
    const list = node.querySelector('#friend-links');
    const add = node.querySelector('#add-friend');
    const initialLength = list.children.length;
    add.click();
    add.click();
    assert(list.children.length === initialLength + 2, '友链没有添加到表单');
    const last = list.lastElementChild;
    last.querySelector('[data-action="up"]').click();
    assert(last.nextElementSibling === list.lastElementChild, '友链没有上移');
    last.querySelector('[data-action="remove"]').click();
    assert(!list.contains(last), '友链没有移除');
  }),

  check('访问统计、记录筛选与封禁表单', async () => {
    const view = await load('views/visitors.js');
    const node = mount();
    await view.render(node, context(['visitors']));
    assert(node.querySelector('#visit-settings [name="enabled"]'), '缺少统计开关');
    assert(node.querySelectorAll('.traffic-series meter').length === 14, '缺少统计序列');
    assert(node.querySelector('#visit-results').textContent.trim(), '未渲染访问记录');
    assert(node.querySelector('#ban-form [name="cidr"]'), '缺少封禁表单');
  }),

  check('设置：内容面板 + Tab 切换', async () => {
    const view = await load('views/settings.js');
    const node = mount();
    let navigated = '';
    await view.render(node, context(['settings'], { navigate: (hash) => (navigated = hash) }));
    assert(node.querySelector('#site-form'), '缺少站点表单');
    assert(node.querySelector('.form-section'), '表单没有分组');
    node.querySelector('[data-tab="domain"]').click();
    assert(navigated === '#/settings/domain', `Tab 没触发路由：${navigated}`);
  }),

  check('设置：域名面板', async () => {
    const view = await load('views/settings.js');
    const node = mount();
    await view.render(node, context(['settings', 'domain']));
    assert(node.querySelector('#domain-form'), '缺少域名表单');
    assert(node.querySelector('#tls_mode'), '缺少 TLS 选项');
    assert(node.querySelector('#blog_origin_tls'), '缺少博客回源 TLS');
    assert(node.querySelector('#admin_origin_tls'), '缺少后台回源 TLS');
  }),

  check('设置：Cloudflare CDN 面板', async () => {
    const view = await load('views/settings.js');
    const node = mount();
    await view.render(node, context(['settings', 'cloudflare']));
    assert(node.querySelector('#cf-token [type="password"]'), '缺少 Token 输入');
    assert(node.querySelector('#cf-bind [data-detect-ip]'), '缺少公网 IP 探测入口');
  }),

  check('设置：构建面板 + 触发构建', async () => {
    const view = await load('views/settings.js');
    const node = mount();
    await view.render(node, context(['settings', 'build']));
    assert(node.querySelector('[data-action="build"]'), '缺少构建按钮');
  }),

  check('备份与恢复', async () => {
    const view = await load('views/backup.js');
    const node = mount();
    await view.render(node, context(['backup']));
    assert(node.querySelector('[data-action="export"]'), '缺少导出按钮');
  }),

  check('账号与安全', async () => {
    const view = await load('views/account.js');
    const node = mount();
    await view.render(node, context(['account']));
    assert(node.textContent.includes('管理员'), '缺少管理员区域');
  }),
];

/** 在 Actions 里以 annotation 形式输出，方便没有日志下载权限时定位问题。 */
function annotate(kind, message) {
  const text = String(message).replaceAll('\n', ' ');
  if (process.env.GITHUB_ACTIONS) console.log(`::${kind}::${text}`);
}

async function main() {
  console.log(`node ${process.version} · jsdom ${jsdomVersion} · base ${BASE} · user ${USER}`);
  annotate('notice', `ui-smoke 环境：node ${process.version} / jsdom ${jsdomVersion}`);
  await login();
  await makeDom();
  for (const run of CASES) await run();

  let failed = 0;
  for (const item of results) {
    const label = item.ok ? '✓' : '✗';
    console.log(`${label} ${item.name} (${item.ms} ms)`);
    if (!item.ok) {
      failed += 1;
      const detail = item.error?.stack?.split('\n').slice(0, 4).join(' | ') || item.error;
      console.log(`    ${detail}`);
      annotate('error', `ui-smoke ${item.name}: ${detail} | ${domSnapshot()}`);
    }
  }
  console.log(`\n${results.length - failed}/${results.length} 通过`);
  process.exit(failed ? 1 : 0);
}

main().catch((error) => {
  console.error(error);
  annotate('error', `ui-smoke 启动失败：${error?.message || error}`);
  process.exit(1);
});
