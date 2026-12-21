/** Cloudflare management, separate from local Caddy settings. */
import { api } from '../api.js';
import { busy, confirmAction, esc, toast } from '../ui.js';

function domain(role, title, host) {
  if (!host) return '';
  return `<section class="form-section" data-domain="${role}">
    <header><h3>${title} · ${esc(host)}</h3></header>
    <label class="checkbox"><input type="checkbox" name="apply_${role}">本次绑定此域名</label>
    <div class="form-grid">
      <label class="field">回源目标<input name="target_${role}" maxlength="253" placeholder="IPv4 / IPv6 / CNAME"></label>
      <label class="field">DNS 代理<select name="proxy_${role}"><option value="on">小黄云 · CDN</option><option value="off">灰云 · 仅 DNS</option></select></label>
      <label class="field">Zone SSL/TLS<select name="ssl_${role}"><option value="">不修改</option><option value="strict">Full (strict)</option><option value="full">Full</option><option value="flexible">Flexible</option><option value="off">Off</option></select></label>
      <label class="field">Zone 始终使用 HTTPS<select name="redirect_${role}"><option value="">不修改</option><option value="on">开启</option><option value="off">关闭</option></select></label>
    </div>
    <button type="button" class="btn btn--ghost mt-3" data-probe="${role}">检测此域名</button>
    <div data-status="${role}" aria-live="polite"></div>
  </section>`;
}

export async function renderCloudflare(panel, site) {
  panel.innerHTML = `<div class="card">
    <form id="cf-token" class="form-section">
      <header><h3>Cloudflare API Token</h3><p>仅授权目标 Zone。需要 Zone Read、DNS Edit；修改全区设置需 Zone Settings Edit，查看回源规则需 Rulesets Read。</p></header>
      <label class="field">Token<input type="password" name="token" maxlength="200" autocomplete="off" required></label>
      <div class="toolbar mt-3"><button class="btn" type="submit">验证并保存</button><button class="btn btn--ghost" type="button" data-delete-token>移除 Token</button></div>
      <p class="muted" data-token-state aria-live="polite"></p>
    </form>
    <form id="cf-bind">
      ${domain('blog', '博客', site.blog_host)}${domain('admin', '后台', site.admin_host)}
      <p class="field__hint">DNS 代理按记录设置；SSL/TLS 与「始终使用 HTTPS」会影响整个 Zone。灰云不修改 Zone 设置。</p>
      <div class="toolbar mt-3">
        <button class="btn" type="submit">应用 DNS 与 CDN 设置</button>
        <button class="btn btn--ghost" type="button" data-detect-ip>探测服务器公网 IP</button>
      </div>
      <p data-ip class="muted" aria-live="polite"></p>
      <div data-bind-result aria-live="polite"></div>
    </form>
  </div>`;
  const tokenForm = panel.querySelector('#cf-token');
  const bindForm = panel.querySelector('#cf-bind');
  const tokenState = tokenForm.querySelector('[data-token-state]');
  const showToken = (data) => { tokenState.textContent = data.token_set ? `已保存 ${data.token_masked}` : '未配置 Token'; };
  const run = (button, action) => busy(button, async () => {
    try { await action(); } catch (error) { toast(error.message, 'error'); }
  });
  tokenForm.addEventListener('submit', (event) => {
    event.preventDefault();
    run(tokenForm.querySelector('[type="submit"]'), async () => {
      showToken(await api.put('/api/admin/cf/token', { token: tokenForm.elements.token.value }));
      tokenForm.reset();
    });
  });
  tokenForm.querySelector('[data-delete-token]').onclick = (event) => run(event.currentTarget, async () => {
    if (await confirmAction('移除本机 Token？现有 Cloudflare 记录不会被删除。')) showToken(await api.del('/api/admin/cf/token'));
  });
  bindForm.querySelector('[data-detect-ip]').onclick = (event) => run(event.currentTarget, async () => {
    const { ip } = await api.get('/api/admin/cf/ip');
    bindForm.querySelector('[data-ip]').textContent = ip ? `公网出口 IP：${ip}。确认它是入站地址后再填入回源目标。` : '探测失败，请手动填写源站地址。';
  });
  for (const button of bindForm.querySelectorAll('[data-probe]')) {
    button.onclick = () => run(button, async () => {
      const data = await api.get(`/api/admin/cf/status?key=${button.dataset.probe}`);
      const result = bindForm.querySelector(`[data-status="${button.dataset.probe}"]`);
      const entry = data.hosts?.[0];
      const zone = entry?.zone;
      result.innerHTML = `<p>${esc(data.error || entry?.detail || '没有可检测的域名')}</p>` + (zone ? `
        <p>Zone：${esc(zone.name)} · SSL/TLS：${esc(zone.ssl || '未知')} · 始终 HTTPS：${esc(zone.always_use_https || '未知')}</p>
        <p>${esc(zone.settings_error || zone.origin_rules_error || '')}</p>
        <ul>${(entry.records || []).map((r) => `<li>${esc(r.type)} → ${esc(r.content)}（${r.proxied ? '小黄云' : '灰云'}）</li>`).join('')}</ul>
        <ul>${(zone.origin_rules || []).map((r) => `<li>回源端口 ${esc(r.port)} · ${esc(r.description || r.expression)}</li>`).join('')}</ul>` : '');
    });
  }
  bindForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const data = new FormData(bindForm);
    const hosts = ['blog', 'admin'].filter((role) => data.has(`apply_${role}`)).map((role) => ({
      role, target: data.get(`target_${role}`).trim(), proxied: data.get(`proxy_${role}`) === 'on',
      ssl_mode: data.get(`ssl_${role}`), always_https: data.get(`redirect_${role}`) === '' ? null : data.get(`redirect_${role}`) === 'on',
    }));
    if (!hosts.length || hosts.some((item) => !item.target)) return toast('请选择至少一个域名并填写回源目标', 'error');
    const changesZone = hosts.some((item) => item.proxied && (item.ssl_mode || item.always_https !== null));
    run(bindForm.querySelector('[type="submit"]'), async () => {
      if (!await confirmAction(changesZone ? '确认写入 DNS 并修改 Cloudflare Zone 全局设置？该 Zone 的其他域名也会受影响。' : '确认写入所选域名的 Cloudflare DNS 记录？')) return;
      const result = await api.post('/api/admin/cf/bind', { hosts, confirm_zone_settings: changesZone });
      bindForm.querySelector('[data-bind-result]').innerHTML = `<p>${result.ok ? '已应用' : '未全部成功，请检查结果后再试'}</p><ul>${[...result.hosts, ...result.zones].map((item) => `<li>${esc(item.host || item.key)}：${esc(item.error || item.action || item.value)}</li>`).join('')}</ul>`;
    });
  });
  try { showToken(await api.get('/api/admin/cf/token')); } catch (error) { tokenState.textContent = error.message; }
}
