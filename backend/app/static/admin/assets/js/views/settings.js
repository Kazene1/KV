/** 站点设置仅提供域名与访问。 */
import { api } from '../api.js';
import { busy, esc, modal, pageHead, toast } from '../ui.js';

const TLS_MODES = [
  ['auto', "Let's Encrypt 自动证书（推荐）"],
  ['internal', 'Caddy 自签证书（Cloudflare Full 模式）'],
  ['off', '只用 HTTP（Cloudflare Flexible）'],
];

const ORIGIN_TLS_MODES = [
  ['inherit', '沿用默认配置'],
  ['auto', '自动公共证书 · Full (strict) 或直连'],
  ['origin', 'Cloudflare Origin CA · Full (strict)'],
  ['internal', 'Caddy 内部证书 · Full（非严格）'],
  ['off', 'HTTP 回源 · Flexible（不推荐）'],
];

export async function render(container) {
  const site = await api.get('/api/admin/site');
  container.innerHTML = `${pageHead('域名与访问', '', '管理博客、后台域名与 HTTPS 回源。')}<div id="settings-panel"></div>`;
  renderDomain(container.querySelector('#settings-panel'), site);
}

const field = ({ name, label, value, type = 'text', hint = '', attrs = '' }) => `
  <div class="field">
    <label for="${name}">${label}</label>
    <input id="${name}" name="${name}" type="${type}" value="${esc(value ?? '')}" ${attrs}>
    ${hint ? `<p class="field__hint">${hint}</p>` : ''}
  </div>`;

const select = ({ name, label, value, options, hint = '' }) => `
  <div class="field">
    <label for="${name}">${label}</label>
    <select id="${name}" name="${name}">
      ${options
        .map(
          ([optionValue, optionLabel]) =>
            `<option value="${optionValue}" ${optionValue === value ? 'selected' : ''}>${optionLabel}</option>`
        )
        .join('')}
    </select>
    ${hint ? `<p class="field__hint">${hint}</p>` : ''}
  </div>`;

const section = (title, description, body) => `
  <section class="form-section">
    <header><h3>${title}</h3>${description ? `<p>${description}</p>` : ''}</header>
    ${body}
  </section>`;

function renderDomain(panel, site) {
  panel.innerHTML = `
    <form class="card" id="domain-form" autocomplete="off">
      ${section(
        '访问域名',
        '博客与后台可以分开；后台域名留空时，后台挂在博客域名的 /admin/ 下。',
        `<div class="form-grid">
          ${field({ name: 'blog_host', label: '博客域名', value: site.blog_host, attrs: 'placeholder="blog.example.com"' })}
          ${field({ name: 'admin_host', label: '后台域名（可选）', value: site.admin_host, attrs: 'placeholder="admin.example.com"', hint: '分开后，博客域名下的 /admin 会被应用层直接 404。' })}
        </div>`
      )}

      ${section(
        'HTTPS',
        '分别配置 Caddy 的回源协议和证书。对外 HTTPS 用于生成访问链接，不决定覆盖后的源站协议。',
        `<div class="form-grid">
          ${select({ name: 'tls_mode', label: '默认源站证书方式', value: site.tls_mode, options: TLS_MODES })}
          ${field({ name: 'email', label: '证书通知邮箱', type: 'email', value: site.email, hint: '只在申请 Let’s Encrypt 证书时用到。' })}
          ${select({ name: 'blog_origin_tls', label: '博客回源 TLS', value: site.blog_origin_tls || 'inherit', options: ORIGIN_TLS_MODES })}
          ${select({ name: 'admin_origin_tls', label: '后台回源 TLS', value: site.admin_origin_tls || 'inherit', options: ORIGIN_TLS_MODES })}
          ${field({ name: 'blog_origin_port', label: '博客回源端口（0 = 默认）', type: 'number', value: site.blog_origin_port ?? 0, attrs: 'min="0" max="65535"' })}
          ${field({ name: 'admin_origin_port', label: '后台回源端口（0 = 默认）', type: 'number', value: site.admin_origin_port ?? 0, attrs: 'min="0" max="65535"' })}
        </div>
        <p class="field__hint">未设置独立后台域名时，后台必须沿用默认（与博客共用回源）。Origin CA 证书须先部署到服务器；此处不会修改 Cloudflare 的 DNS 或 SSL/TLS 设置。</p>
        <label class="checkbox mt-2"><input type="checkbox" name="https" ${site.https ? 'checked' : ''}>对外站点使用 HTTPS</label>`
      )}

      <div class="toolbar mt-4">
        <button class="btn" type="submit">保存并应用</button>
        <button class="btn btn--ghost" type="button" data-action="reapply">仅重新应用 Caddy 配置</button>
        <button class="btn btn--ghost" type="button" data-action="caddyfile">查看生成的 Caddyfile</button>
      </div>
      <p class="card__note">保存会写入 config.json，再由 root 助手 <span class="mono">kv-site-apply</span>
        重新生成 /etc/caddy/Caddyfile 后 reload。改域名前请先把 DNS 指过来。</p>
      <p class="small muted mt-3">当前应用端口 <span class="mono">127.0.0.1:${site.app_port}</span>
        · 静态产物 <span class="mono">${esc(site.public_dir)}</span></p>
    </form>`;

  panel.querySelector('#domain-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const data = new FormData(event.target);
    return busy(event.target.querySelector('button[type="submit"]'), async () => {
      try {
        const result = await api.put('/api/admin/site', {
          blog_host: data.get('blog_host'),
          admin_host: data.get('admin_host'),
          tls_mode: data.get('tls_mode'),
          blog_origin_tls: data.get('blog_origin_tls'),
          admin_origin_tls: data.get('admin_origin_tls'),
          blog_origin_port: Number(data.get('blog_origin_port')),
          admin_origin_port: Number(data.get('admin_origin_port')),
          email: data.get('email'),
          https: data.get('https') === 'on',
        });
        const apply = result.apply || {};
        toast(
          apply.ok ? '域名配置已应用' : `应用失败，已保留原配置：${apply.message || '未知原因'}`,
          apply.ok ? 'ok' : 'error'
        );
      } catch (error) {
        toast(error.message, 'error');
      }
    });
  });

  panel.querySelector('[data-action="reapply"]').addEventListener('click', (event) =>
    busy(event.target, async () => {
      try {
        const result = await api.post('/api/admin/site/apply', {});
        toast(result.ok ? 'Caddy 配置已重新应用' : result.message, result.ok ? 'ok' : 'error');
      } catch (error) {
        toast(error.message, 'error');
      }
    })
  );

  panel.querySelector('[data-action="caddyfile"]').addEventListener('click', async () => {
    try {
      const result = await api.get('/api/admin/site/caddyfile');
      await modal({
        title: '生成的 Caddyfile',
        body: `<pre class="pre">${esc(result.text)}</pre>`,
        actions: [{ label: '关闭', value: null }],
      });
    } catch (error) {
      toast(error.message, 'error');
    }
  });
}
