/** 站点设置仅提供域名与访问。 */
import { api } from '../api.js';
import { busy, esc, modal, pageHead, toast } from '../ui.js';

const TLS_MODES = [
  ['auto', "Let's Encrypt 自动证书（推荐）"],
  ['internal', 'Caddy 自签证书（Cloudflare Full 模式）'],
  ['off', '只用 HTTP（Off 或 Flexible 回源）'],
];

const ORIGIN_TLS_MODES = [
  ['inherit', '沿用默认配置'],
  ['auto', '自动公共证书 · Full (strict) 或直连'],
  ['origin', '自备源站证书 · Cloudflare Origin CA 或第三方 CDN'],
  ['internal', 'Caddy 内部证书 · Full（非严格）'],
  ['off', 'HTTP 回源 · Off 或 Flexible'],
];

const PUBLIC_SCHEMES = [
  ['inherit', '沿用默认配置'],
  ['https', 'HTTPS（推荐）'],
  ['http', 'HTTP（不加密）'],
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

function domainFields(role, site) {
  const admin = role === 'admin';
  const title = admin ? '后台' : '博客';
  return section(`${title}域名`, admin ? '留空时共用博客域名的 /admin/；独立域名可有自己的访问协议、证书和回源端口。' : '此域名由 Caddy 提供 Hugo 静态站点。', `
    <div class="form-grid">
      ${field({ name: `${role}_host`, label: `${title}域名`, value: site[`${role}_host`], attrs: `placeholder="${role}.example.com"` })}
      ${select({ name: `${role}_public_scheme`, label: `${title}公开访问协议`, value: site[`${role}_public_scheme`] || 'inherit', options: PUBLIC_SCHEMES })}
      ${select({ name: `${role}_origin_tls`, label: `${title}回源 TLS`, value: site[`${role}_origin_tls`] || 'inherit', options: ORIGIN_TLS_MODES })}
      ${field({ name: `${role}_origin_port`, label: `${title}回源端口（0 = 默认）`, type: 'number', value: site[`${role}_origin_port`] ?? 0, attrs: 'min="0" max="65535"' })}
    </div>`);
}

function renderDomain(panel, site) {
  panel.innerHTML = `
    <form class="card" id="domain-form" autocomplete="off">
      ${domainFields('blog', site)}
      ${domainFields('admin', site)}
      ${section('CDN 回源与兼容默认值', 'KV 只配置本机 Caddy。Cloudflare 和第三方 CDN 的回源端口、Host/SNI 与 TLS 策略应在对应控制台设置。', `
        <p class="field__hint">Cloudflare 对照：Off = HTTP 访问 + HTTP 回源；Flexible = HTTPS 访问 + HTTP 回源；Full = HTTPS 访问 + HTTPS 回源；Full (strict) = HTTPS 访问 + CDN 信任的源站证书。后台登录推荐 Full (strict)。</p>
        <div class="form-grid">
          ${select({ name: 'tls_mode', label: '默认源站证书方式', value: site.tls_mode, options: TLS_MODES })}
          ${field({ name: 'email', label: '证书通知邮箱', type: 'email', value: site.email })}
        </div>
        <label class="checkbox mt-2"><input type="checkbox" name="https" ${site.https ? 'checked' : ''}>沿用默认时使用 HTTPS</label>`)}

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
          blog_public_scheme: data.get('blog_public_scheme'),
          admin_public_scheme: data.get('admin_host').trim() ? data.get('admin_public_scheme') : 'inherit',
          blog_origin_tls: data.get('blog_origin_tls'),
          admin_origin_tls: data.get('admin_host').trim() ? data.get('admin_origin_tls') : 'inherit',
          blog_origin_port: Number(data.get('blog_origin_port')),
          admin_origin_port: data.get('admin_host').trim() ? Number(data.get('admin_origin_port')) : 0,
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
