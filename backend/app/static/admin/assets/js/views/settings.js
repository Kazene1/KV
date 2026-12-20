/**
 * 站点设置：内容与外观、域名与访问、站点构建。
 *
 * 三个面板互不依赖，各自渲染成独立的 <form>：
 *   renderContent  写 /api/admin/settings（保存后自动重建站点）
 *   renderDomain   写 /api/admin/site（保存后调用 root 助手重新生成 Caddyfile）
 *   renderBuild    只读 + 触发构建（/api/admin/site/build）
 */
import { api } from '../api.js';
import { renderCloudflare } from '../components/cloudflare.js';
import { busy, delegate, esc, fmtDate, modal, pageHead, toast } from '../ui.js';

const TABS = [
  ['content', '内容与外观'],
  ['domain', '域名与访问'],
  ['cloudflare', 'Cloudflare CDN'],
  ['build', '站点构建'],
];

const LANGUAGES = [
  ['zh-CN', '简体中文'],
  ['zh-TW', '繁體中文'],
  ['en', 'English'],
  ['ja', '日本語'],
];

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

export async function render(container, ctx) {
  const [settings, site] = await Promise.all([api.get('/api/admin/settings'), api.get('/api/admin/site')]);
  const activeTab = TABS.some(([value]) => value === ctx.params[1]) ? ctx.params[1] : 'content';

  container.innerHTML = `
    ${pageHead('站点设置', '', '站点内容、访问域名与构建都由这里控制，保存后前台自动生效。')}
    <div class="tabs" id="settings-tabs" role="tablist">
      ${TABS.map(
        ([value, label]) =>
          `<button role="tab" type="button" data-tab="${value}" aria-selected="${value === activeTab}">${label}</button>`
      ).join('')}
    </div>
    <div id="settings-panel" role="tabpanel"></div>`;

  const panel = container.querySelector('#settings-panel');
  const panels = {
    content: () => renderContent(panel, settings.values),
    domain: () => renderDomain(panel, site),
    cloudflare: () => renderCloudflare(panel, site),
    build: () => renderBuild(panel, settings.build),
  };
  const paint = (tab) => {
    container.querySelectorAll('#settings-tabs button').forEach((button) => {
      button.setAttribute('aria-selected', String(button.dataset.tab === tab));
    });
    panels[tab]();
  };

  container.querySelector('#settings-tabs').addEventListener('click', (event) => {
    const button = event.target.closest('button[data-tab]');
    if (!button) return;
    ctx.navigate(`#/settings/${button.dataset.tab}`);
  });

  paint(activeTab);
}

/* ------------------------------------------------------------ 小工具 */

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

/* --------------------------------------------------------- 内容与外观 */

function renderContent(panel, values) {
  const socialRow = (item = { name: '', url: '' }) => `
    <div class="link-row" data-social>
      <input class="input" name="social_name" placeholder="名称，如 GitHub" value="${esc(item.name)}" aria-label="链接名称">
      <input class="input" name="social_url" placeholder="https://…" value="${esc(item.url)}" aria-label="链接地址">
      <button class="btn btn--quiet btn--small" type="button" data-action="remove-social">移除</button>
    </div>`;

  panel.innerHTML = `
    <form class="card" id="site-form" autocomplete="off">
      ${section(
        '基本信息',
        '标题与作者会出现在首页、文章页与搜索结果里。',
        `<div class="form-grid">
          ${field({ name: 'title', label: '站点标题', value: values.title, attrs: 'maxlength="80" required' })}
          ${field({ name: 'subtitle', label: '副标题', value: values.subtitle, attrs: 'maxlength="120"' })}
          <div class="field field--wide">
            <label for="description">站点描述（SEO）</label>
            <textarea id="description" name="description" rows="2" maxlength="300">${esc(values.description)}</textarea>
          </div>
          ${field({ name: 'author', label: '作者', value: values.author, attrs: 'maxlength="80"' })}
          ${field({ name: 'email', label: '联系邮箱（公开）', type: 'email', value: values.email, attrs: 'maxlength="120"' })}
        </div>`
      )}

      ${section(
        '展示与语言',
        '语言与时区影响日期格式和界面文案，保存后会重新构建站点。',
        `<div class="form-grid">
          ${select({ name: 'lang', label: '界面语言', value: values.lang, options: LANGUAGES })}
          ${field({ name: 'timezone', label: '时区', value: values.timezone, hint: 'IANA 名称，例如 Asia/Shanghai。' })}
          ${field({ name: 'page_size', label: '首页每页文章数', type: 'number', value: values.page_size, attrs: 'min="1" max="50"' })}
          ${field({ name: 'avatar_media_id', label: '头像媒体编号', type: 'number', value: values.avatar_media_id, attrs: 'min="0"', hint: '媒体库里图片的编号，0 表示不显示。' })}
          ${field({ name: 'footer_text', label: '页脚文字', value: values.footer_text, attrs: 'maxlength="200"', hint: '纯文字，可用 <span class="mono">:year</span>（按站点时区自动更新）和 <span class="mono">:author</span>（作者）。' })}
          ${field({ name: 'icp', label: '备案号（可选）', value: values.icp, attrs: 'maxlength="60"', hint: '显示在页脚，例如 京ICP备00000000号。' })}
        </div>`
      )}

      ${section(
        '社交链接',
        '显示在左侧头像下方，按添加顺序排列。',
        `<div id="social-list">
          ${(values.social_links || []).map(socialRow).join('') || '<p class="muted small">还没有链接。</p>'}
        </div>
        <button class="btn btn--ghost btn--small" type="button" data-action="add-social">添加链接</button>`
      )}

      ${section(
        '评论',
        '评论数据存在本站数据库里，前台通过 /api/comments 读写。',
        `<div class="form-grid">
          <label class="checkbox"><input type="checkbox" name="comments_enabled" ${values.comments_enabled ? 'checked' : ''}>启用评论</label>
          <label class="checkbox"><input type="checkbox" name="comments_review" ${values.comments_review ? 'checked' : ''}>新评论需要审核后显示</label>
          <div class="field field--wide">
            <label for="comments_page_size">每页评论数</label>
            <input class="input input--narrow" id="comments_page_size" name="comments_page_size" type="number" min="5" max="50" value="${esc(values.comments_page_size)}">
          </div>
        </div>`
      )}

      <div class="toolbar mt-4">
        <button class="btn" type="submit">保存并重新构建</button>
        <span class="muted small">保存后 Hugo 会在后台重建，几秒后前台生效。</span>
      </div>
    </form>`;

  panel.querySelector('[data-action="add-social"]').addEventListener('click', () => {
    const list = panel.querySelector('#social-list');
    list.querySelector('.muted')?.remove();
    list.insertAdjacentHTML('beforeend', socialRow());
  });

  delegate(panel, '[data-action="remove-social"]', 'click', (event, button) => {
    button.closest('[data-social]').remove();
    const list = panel.querySelector('#social-list');
    if (!list.querySelector('[data-social]')) list.innerHTML = '<p class="muted small">还没有链接。</p>';
  });

  panel.querySelector('#site-form').addEventListener('submit', (event) => {
    event.preventDefault();
    const form = event.target;
    const data = new FormData(form);
    const socialLinks = Array.from(panel.querySelectorAll('#social-list [data-social]'))
      .map((row) => ({
        name: String(row.querySelector('[name="social_name"]').value || '').trim(),
        url: String(row.querySelector('[name="social_url"]').value || '').trim(),
      }))
      .filter((item) => item.name && item.url);

    const values = {
      title: data.get('title'),
      subtitle: data.get('subtitle'),
      description: data.get('description'),
      author: data.get('author'),
      email: data.get('email'),
      lang: data.get('lang'),
      timezone: data.get('timezone'),
      page_size: Number(data.get('page_size')) || 10,
      avatar_media_id: Number(data.get('avatar_media_id')) || 0,
      footer_text: data.get('footer_text'),
      icp: data.get('icp'),
      comments_enabled: data.get('comments_enabled') === 'on',
      comments_review: data.get('comments_review') === 'on',
      comments_page_size: Number(data.get('comments_page_size')) || 20,
      social_links: socialLinks,
    };

    return busy(form.querySelector('button[type="submit"]'), async () => {
      try {
        await api.put('/api/admin/settings', { values });
        toast('设置已保存，正在重建站点', 'ok');
      } catch (error) {
        toast(error.message, 'error');
      }
    });
  });
}

/* --------------------------------------------------------- 域名与访问 */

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
          apply.ok ? '域名配置已应用' : `配置已保存，但应用失败：${apply.message || '未知原因'}`,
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

/* ----------------------------------------------------------- 站点构建 */

function renderBuild(panel, build) {
  const status = build.running
    ? '<span class="badge badge--warn">构建中…</span>'
    : build.ok === true
      ? '<span class="badge badge--ok">上次构建成功</span>'
      : build.ok === false
        ? '<span class="badge badge--danger">上次构建失败</span>'
        : '<span class="badge">还没有构建过</span>';

  panel.innerHTML = `
    <div class="card">
      <div class="card__head"><h3>Hugo 站点构建</h3>${status}</div>
      <ul class="kv-list">
        <li>Hugo 可执行文件<span class="spacer"></span><span class="mono">${esc(build.hugo || '未找到')}</span></li>
        <li>工程目录<span class="spacer"></span><span class="mono">${esc(build.site_dir || '')}</span></li>
        <li>产物目录<span class="spacer"></span><span class="mono">${esc(build.public_dir || '')}</span></li>
        <li>上次运行<span class="spacer"></span><span>${build.at ? `${fmtDate(build.at)} · ${build.duration_ms} ms` : '—'}</span></li>
      </ul>
      <div class="toolbar mt-4">
        <button class="btn" type="button" data-action="build">重新构建</button>
        <button class="btn btn--ghost" type="button" data-action="refresh">刷新状态</button>
      </div>
      ${build.output ? `<pre class="pre mt-4">${esc(build.output)}</pre>` : ''}
      <p class="card__note">站点内容由后台生成：文章 → <span class="mono">site/content/posts/*.md</span>，
        页面 → <span class="mono">site/content/pages/*.md</span>，<span class="mono">hugo.yaml</span> 也是生成文件。
        手工修改会在下次构建时被覆盖；要改模板或样式，请改 <span class="mono">site/layouts/</span> 与 <span class="mono">site/assets/</span>。</p>
    </div>`;

  const reload = async () => {
    const [next] = await Promise.all([api.get('/api/admin/settings')]);
    renderBuild(panel, next.build);
  };

  panel.querySelector('[data-action="build"]').addEventListener('click', (event) =>
    busy(event.target, async () => {
      toast('正在构建…');
      try {
        const result = await api.post('/api/admin/site/build', {});
        toast(
          result.ok ? `构建成功（${result.duration_ms} ms）` : `构建失败：${result.message}`,
          result.ok ? 'ok' : 'error'
        );
        await reload();
      } catch (error) {
        toast(error.message, 'error');
      }
    })
  );

  panel.querySelector('[data-action="refresh"]').addEventListener('click', (event) =>
    busy(event.target, async () => {
      try {
        renderBuild(panel, await api.get('/api/admin/site/build/status'));
      } catch (error) {
        toast(error.message, 'error');
      }
    })
  );
}
