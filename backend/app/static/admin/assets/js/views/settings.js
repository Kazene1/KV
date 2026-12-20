/** 站点设置：内容与外观、评论、访问域名、构建。 */
import { api } from '../api.js';
import { delegate, esc, fmtDate, modal, pageHead, toast } from '../ui.js';

const TABS = [
  ['content', '内容与外观'],
  ['domain', '域名与访问'],
  ['build', '站点构建'],
];

export async function render(container, ctx) {
  const [settings, site] = await Promise.all([
    api.get('/api/admin/settings'),
    api.get('/api/admin/site'),
  ]);
  const values = settings.values;

  container.innerHTML = `
    ${pageHead('站点设置', '')}
    <div class="tabs" id="settings-tabs">
      ${TABS.map(
        ([value, label]) =>
          `<button role="tab" data-tab="${value}" aria-selected="${ctx.params[1] === value || (!ctx.params[1] && value === 'content')}">${label}</button>`
      ).join('')}
    </div>
    <div id="settings-panel"></div>`;

  const panel = container.querySelector('#settings-panel');
  const activeTab = () => {
    const selected = container.querySelector('#settings-tabs button[aria-selected="true"]');
    return selected?.dataset.tab || 'content';
  };

  const renderPanel = () => {
    const tab = activeTab();
    if (tab === 'content') renderContent(panel, values);
    else if (tab === 'domain') renderDomain(panel, site);
    else renderBuild(panel, settings.build, ctx);
  };

  container.querySelector('#settings-tabs').addEventListener('click', (event) => {
    const button = event.target.closest('button[data-tab]');
    if (!button) return;
    container.querySelectorAll('#settings-tabs button').forEach((item) => {
      item.setAttribute('aria-selected', String(item === button));
    });
    renderPanel();
  });

  renderPanel();
}

function renderContent(panel, values) {
  const social = (values.social_links || [])
    .map(
      (item) => `<div class="toolbar" data-social>
        <input name="social_name" placeholder="名称，如 GitHub" value="${esc(item.name)}">
        <input name="social_url" placeholder="https://…" value="${esc(item.url)}">
        <button class="btn btn--ghost btn--small" type="button" data-action="remove-social">移除</button>
      </div>`
    )
    .join('');

  panel.innerHTML = `
    <form class="card" id="site-form">
      <div class="grid-2">
        <div class="field"><label for="title">站点标题</label>
          <input id="title" name="title" value="${esc(values.title)}" maxlength="80" required></div>
        <div class="field"><label for="subtitle">副标题</label>
          <input id="subtitle" name="subtitle" value="${esc(values.subtitle)}" maxlength="120"></div>
      </div>
      <div class="field"><label for="description">站点描述（SEO）</label>
        <textarea id="description" name="description" rows="2" maxlength="300">${esc(values.description)}</textarea></div>
      <div class="grid-2">
        <div class="field"><label for="author">作者</label>
          <input id="author" name="author" value="${esc(values.author)}" maxlength="80"></div>
        <div class="field"><label for="email">联系邮箱（公开）</label>
          <input id="email" name="email" type="email" value="${esc(values.email)}" maxlength="120"></div>
      </div>
      <div class="grid-2">
        <div class="field"><label for="lang">界面语言</label>
          <select id="lang" name="lang">
            <option value="zh-CN" ${values.lang === 'zh-CN' ? 'selected' : ''}>简体中文</option>
            <option value="zh-TW" ${values.lang === 'zh-TW' ? 'selected' : ''}>繁體中文</option>
            <option value="en" ${values.lang === 'en' ? 'selected' : ''}>English</option>
            <option value="ja" ${values.lang === 'ja' ? 'selected' : ''}>日本語</option>
          </select></div>
        <div class="field"><label for="timezone">时区</label>
          <input id="timezone" name="timezone" value="${esc(values.timezone)}" placeholder="Asia/Shanghai"></div>
      </div>
      <div class="grid-2">
        <div class="field"><label for="page_size">首页每页文章数</label>
          <input id="page_size" name="page_size" type="number" min="1" max="50" value="${esc(values.page_size)}"></div>
        <div class="field"><label for="avatar_media_id">头像媒体编号</label>
          <input id="avatar_media_id" name="avatar_media_id" type="number" min="0" value="${esc(values.avatar_media_id)}">
          <p class="field__hint">填媒体库里图片的编号（地址 /media/编号），0 表示不显示。</p></div>
      </div>
      <div class="grid-2">
        <div class="field"><label for="footer_text">页脚文字</label>
          <input id="footer_text" name="footer_text" value="${esc(values.footer_text)}" maxlength="200" placeholder="© :year :author"></div>
        <div class="field"><label for="icp">备案号（可选）</label>
          <input id="icp" name="icp" value="${esc(values.icp)}" maxlength="60" placeholder="京ICP备00000000号"></div>
      </div>

      <div class="section">
        <div class="section__title">社交链接</div>
        <div id="social-list">${social || '<p class="muted small">还没有链接。</p>'}</div>
        <button class="btn btn--ghost btn--small" type="button" data-action="add-social">添加链接</button>
      </div>

      <div class="section">
        <div class="section__title">评论</div>
        <label class="checkbox"><input type="checkbox" name="comments_enabled" ${values.comments_enabled ? 'checked' : ''}>启用评论</label>
        <label class="checkbox" style="margin-top:.4rem">
          <input type="checkbox" name="comments_review" ${values.comments_review ? 'checked' : ''}>新评论需要审核后显示
        </label>
        <div class="field" style="margin-top:.8rem;max-width:12rem">
          <label for="comments_page_size">每页评论数</label>
          <input id="comments_page_size" name="comments_page_size" type="number" min="5" max="50" value="${esc(values.comments_page_size)}">
        </div>
      </div>

      <div class="toolbar" style="margin-top:1.2rem">
        <button class="btn" type="submit">保存并重新构建</button>
        <span class="muted small">保存后 Hugo 站点会在后台重建，几秒后前台生效。</span>
      </div>
    </form>`;

  panel.querySelector('[data-action="add-social"]').addEventListener('click', () => {
    const list = panel.querySelector('#social-list');
    if (list.querySelector('.muted')) list.innerHTML = '';
    const row = document.createElement('div');
    row.className = 'toolbar';
    row.dataset.social = '';
    row.innerHTML = `
      <input name="social_name" placeholder="名称，如 GitHub">
      <input name="social_url" placeholder="https://…">
      <button class="btn btn--ghost btn--small" type="button" data-action="remove-social">移除</button>`;
    list.append(row);
  });

  delegate(panel, '[data-action="remove-social"]', 'click', (event, button) => {
    button.closest('[data-social]').remove();
    if (!panel.querySelector('#social-list [data-social]')) {
      panel.querySelector('#social-list').innerHTML = '<p class="muted small">还没有链接。</p>';
    }
  });

  panel.querySelector('#site-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    const data = new FormData(form);
    const socialLinks = Array.from(panel.querySelectorAll('#social-list [data-social]'))
      .map((row) => ({
        name: String(row.querySelector('[name="social_name"]').value || '').trim(),
        url: String(row.querySelector('[name="social_url"]').value || '').trim(),
      }))
      .filter((item) => item.name && item.url);

    const payload = {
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
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    try {
      await api.put('/api/admin/settings', { values: payload });
      toast('设置已保存，正在重建站点', 'ok');
    } catch (error) {
      toast(error.message, 'error');
    } finally {
      button.disabled = false;
    }
  });
}

function renderDomain(panel, site) {
  panel.innerHTML = `
    <form class="card" id="domain-form">
      <div class="grid-2">
        <div class="field"><label for="blog_host">博客域名</label>
          <input id="blog_host" name="blog_host" value="${esc(site.blog_host)}" placeholder="blog.example.com"></div>
        <div class="field"><label for="admin_host">后台域名（可选）</label>
          <input id="admin_host" name="admin_host" value="${esc(site.admin_host)}" placeholder="admin.example.com">
          <p class="field__hint">留空表示后台挂在博客域名的 /admin/ 下。</p></div>
      </div>
      <div class="grid-2">
        <div class="field"><label for="tls_mode">HTTPS 方式</label>
          <select id="tls_mode" name="tls_mode">
            <option value="auto" ${site.tls_mode === 'auto' ? 'selected' : ''}>Let's Encrypt 自动证书（推荐）</option>
            <option value="internal" ${site.tls_mode === 'internal' ? 'selected' : ''}>Caddy 自签证书（Cloudflare Full 模式）</option>
            <option value="off" ${site.tls_mode === 'off' ? 'selected' : ''}>只用 HTTP（Cloudflare Flexible）</option>
          </select></div>
        <div class="field"><label for="email">证书通知邮箱</label>
          <input id="email" name="email" type="email" value="${esc(site.email)}"></div>
      </div>
      <label class="checkbox"><input type="checkbox" name="https" ${site.https ? 'checked' : ''}>对外站点使用 HTTPS</label>
      <div class="toolbar" style="margin-top:1.2rem">
        <button class="btn" type="submit">保存并应用</button>
        <button class="btn btn--ghost" type="button" data-action="reapply">仅重新应用 Caddy 配置</button>
        <button class="btn btn--ghost" type="button" data-action="caddyfile">查看生成的 Caddyfile</button>
      </div>
      <p class="card__note">保存会写入 config.json，并调用 root 助手 <span class="mono">kv-site-apply</span>
        重新生成 /etc/caddy/Caddyfile 后 reload。需要先按安装脚本配置好 sudo 规则。</p>
      <p class="small muted" style="margin-top:.6rem">当前应用端口：<span class="mono">127.0.0.1:${site.app_port}</span> ·
        静态产物：<span class="mono">${esc(site.public_dir)}</span></p>
    </form>`;

  panel.querySelector('#domain-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const data = new FormData(event.target);
    try {
      const result = await api.put('/api/admin/site', {
        blog_host: data.get('blog_host'),
        admin_host: data.get('admin_host'),
        tls_mode: data.get('tls_mode'),
        email: data.get('email'),
        https: data.get('https') === 'on',
      });
      const apply = result.apply || {};
      toast(apply.ok ? '域名配置已应用' : `配置已保存，但应用失败：${apply.message || '未知原因'}`, apply.ok ? 'ok' : 'error');
    } catch (error) {
      toast(error.message, 'error');
    }
  });

  panel.querySelector('[data-action="reapply"]').addEventListener('click', async () => {
    try {
      const result = await api.post('/api/admin/site/apply', {});
      toast(result.ok ? 'Caddy 配置已重新应用' : result.message, result.ok ? 'ok' : 'error');
    } catch (error) {
      toast(error.message, 'error');
    }
  });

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

function renderBuild(panel, build, ctx) {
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
        <li>Hugo 可执行文件<span class="muted mono">${esc(build.hugo || '未找到')}</span></li>
        <li>工程目录<span class="muted mono">${esc(build.site_dir || '')}</span></li>
        <li>产物目录<span class="muted mono">${esc(build.public_dir || '')}</span></li>
        <li>上次运行<span class="muted">${build.at ? `${fmtDate(build.at)} · ${build.duration_ms} ms` : '—'}</span></li>
      </ul>
      <div class="toolbar" style="margin-top:1rem">
        <button class="btn" type="button" data-action="build">重新构建</button>
        <button class="btn btn--ghost" type="button" data-action="refresh">刷新状态</button>
      </div>
      ${build.output ? `<pre class="pre" style="margin-top:1rem">${esc(build.output)}</pre>` : ''}
      <p class="card__note">站点内容由后台生成：文章 → site/content/posts/*.md，页面 → site/content/pages/*.md，
        hugo.yaml 亦是生成文件。手工修改这些文件会在下次构建时被覆盖。</p>
    </div>`;

  panel.querySelector('[data-action="build"]').addEventListener('click', async (event) => {
    const button = event.target;
    button.disabled = true;
    toast('正在构建…');
    try {
      const result = await api.post('/api/admin/site/build', {});
      toast(result.ok ? `构建成功（${result.duration_ms} ms）` : `构建失败：${result.message}`, result.ok ? 'ok' : 'error');
      const settings = await api.get('/api/admin/settings');
      renderBuild(panel, settings.build, ctx);
    } catch (error) {
      toast(error.message, 'error');
      button.disabled = false;
    }
  });

  panel.querySelector('[data-action="refresh"]').addEventListener('click', async () => {
    const status = await api.get('/api/admin/site/build/status');
    renderBuild(panel, status, ctx);
  });
}
