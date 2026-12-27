#!/usr/bin/env node
/** Mount the production React bundle in jsdom against a running KV backend. */
import { JSDOM, VirtualConsole } from 'jsdom';
import { setTimeout as delay } from 'node:timers/promises';

const base = new URL(process.env.KV_BASE || 'http://127.0.0.1:8080');
const user = process.env.KV_USER || 'demo';
const password = process.env.KV_PASSWORD;
if (!password) throw new Error('Set KV_PASSWORD for the demo account.');

const consoleErrors = [];
const virtualConsole = new VirtualConsole();
virtualConsole.on('jsdomError', (error) => consoleErrors.push(error));
const html = await (await fetch(new URL('/admin/', base))).text();
const dom = new JSDOM(html, { url: new URL('/admin/', base).href, runScripts: 'outside-only', virtualConsole });
const { window } = dom;
const { document } = window;
let cookie = '';
const nativeFetch = globalThis.fetch;
window.matchMedia = () => ({ matches: false });
window.fetch = async (input, init = {}) => {
  const headers = new Headers(init.headers);
  if (cookie) headers.set('Cookie', cookie);
  if (init.method && !['GET', 'HEAD'].includes(init.method)) headers.set('Origin', base.origin);
  const response = await nativeFetch(new URL(input, base), { ...init, headers });
  const setCookies = response.headers.getSetCookie();
  if (setCookies.length) cookie = setCookies.map((item) => item.split(';')[0]).join('; ');
  return response;
};
for (const key of ['document', 'location', 'fetch', 'FormData', 'Node', 'Event', 'HTMLElement', 'HTMLInputElement']) {
  globalThis[key] = window[key];
}
globalThis.window = window;

function assert(value, message) { if (!value) throw new Error(message); }
const select = (query) => document.querySelector(query);
async function waitFor(query) {
  for (let i = 0; i < 100; i++) {
    if (select(query)) return select(query);
    await delay(30);
  }
  throw new Error(`未找到 ${query}：${document.body.textContent.trim().slice(0, 300)}`);
}
async function open(hash, query) {
  window.location.hash = hash;
  return waitFor(query);
}
async function check(name, run) {
  await run();
  console.log(`✓ ${name}`);
}

try {
  const entry = select('script[type="module"]');
  assert(entry?.getAttribute('src') === 'assets/react/admin.js', '未引用 React 入口');
  const served = await nativeFetch(new URL(entry.src));
  assert(served.ok && served.headers.get('content-type').includes('javascript'), 'React 生产包未由后台正确提供');
  await import(`data:text/javascript;base64,${Buffer.from(await served.text()).toString('base64')}`);

  await check('React 登录和仪表盘', async () => {
    const form = await waitFor('#auth-form');
    form.elements.username.value = user;
    form.elements.password.value = password;
    form.dispatchEvent(new window.Event('submit', { cancelable: true, bubbles: true }));
    await waitFor('.dashboard-start');
    assert(select('.grid-cards .stat'), '缺少内容统计');
  });
  await check('React 导航和主题切换', async () => {
    const routes = [...document.querySelectorAll('#nav [data-route]')].map((link) => link.dataset.route);
    assert(routes.join(',') === 'dashboard,posts,media,settings,account', `导航不匹配：${routes}`);
    select('#theme-toggle').click();
    await waitFor('html[data-theme="dark"]');
    assert(window.localStorage.getItem('kv-theme') === 'dark', '未保存主题偏好');
  });
  await check('文章列表', async () => {
    await open('#/posts', 'table tbody .post-title a');
    assert(select('#filter-status'), '缺少状态筛选');
  });
  await check('编辑器字数和未保存保护', async () => {
    const textarea = await open('#/editor', 'textarea[name="content"]');
    textarea.value = '## 标题\n\n这是正文，包含中文与 English。';
    textarea.dispatchEvent(new window.Event('input', { bubbles: true }));
    await waitFor('.editor__main.is-dirty');
    assert(select('.editor__main.is-dirty'), '输入后没有标记为未保存');
    assert(/\d+ 字/.test(select('#word-count').textContent), '字数没有更新');
    const event = new window.Event('beforeunload', { cancelable: true });
    window.dispatchEvent(event);
    assert(event.defaultPrevented, '未保存内容没有浏览器保护');
  });
  await check('草稿保存与确认删除', async () => {
    const title = `UI smoke ${Date.now()}`;
    select('[name="title"]').value = title;
    select('[data-action="save"]').click();
    await waitFor('#view [name="slug"][value]');
    const deadline = Date.now() + 5000;
    while (!/^#\/editor\/\d+$/.test(window.location.hash) && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 20));
    }
    assert(/^#\/editor\/\d+$/.test(window.location.hash), '保存后未打开草稿');
    const remove = await waitFor('#view .page-head__actions .btn--quiet');
    assert(select('[name="title"]').value === title, '草稿标题没有保存');
    remove.click();
    const confirm = await waitFor('[role="dialog"] .btn--danger');
    confirm.click();
    await waitFor('#filter-status');
    assert(!select('#view').textContent.includes(title), '草稿没有删除');
  });
  await check('媒体库', async () => {
    await open('#/media', '#upload-zone');
    assert(select('#media-grid'), '缺少媒体网格');
  });
  await check('域名与访问', async () => {
    await open('#/settings', '#domain-form');
    for (const key of ['tls_mode', 'blog_origin_tls', 'admin_origin_tls', 'blog_public_scheme', 'admin_public_scheme', 'blog_origin_port', 'admin_origin_port']) {
      assert(select(`#${key}`), `缺少配置：${key}`);
    }
    assert(!select('[role=tablist]'), '域名页不应有其他设置标签');
  });
  await check('账号与退出', async () => {
    await open('#/account', '#create-user');
    assert(select('#view').textContent.includes('管理员'), '缺少管理员区域');
    select('#logout').click();
    await waitFor('#auth-form');
  });
  assert(!consoleErrors.length, consoleErrors.join('\n'));
} finally {
  window.close();
}
