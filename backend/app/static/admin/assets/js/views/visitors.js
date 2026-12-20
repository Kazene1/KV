/** First-party visit reporting and the existing IP/CIDR ban rules. */
import { api, qs } from '../api.js';
import { busy, confirmAction, emptyState, esc, fmtDate, fmtNumber, pageHead, pagination, toast } from '../ui.js';

function traffic(series, topPaths) {
  const peak = Math.max(1, ...series.map((item) => item.views));
  const rows = series.map((item) => `<li>
    <time datetime="${esc(item.day)}">${esc(item.day.slice(5))}</time>
    <meter min="0" max="${peak}" value="${item.views}" aria-label="${esc(item.day)} 浏览量"></meter>
    <span>${fmtNumber(item.views)} 次 / ${fmtNumber(item.visitors)} 人</span>
  </li>`).join('');
  return `<div class="split mt-4">
    <section class="card"><div class="card__head"><h3>近 14 天</h3><span class="muted small">按 UTC 日期</span></div>
      <ul class="traffic-series">${rows}</ul></section>
    <section class="card"><div class="card__head"><h3>热门页面</h3></div>
      ${topPaths.length ? `<ul class="kv-list">${topPaths.map((item) =>
        `<li><span class="mono small visitor-path">${esc(item.path)}</span><span>${fmtNumber(item.views)} 次</span></li>`).join('')}</ul>` : emptyState({ title: '暂无访问数据' })}
    </section>
  </div>`;
}

export async function render(container) {
  const [settings, trend, bans] = await Promise.all([
    api.get('/api/admin/settings'), api.get('/api/admin/visits/series'), api.get('/api/admin/bans'),
  ]);
  const { visits_enabled: enabled, visits_retention_days: retention } = settings.values;
  container.innerHTML = `
    ${pageHead('访问统计与 IP', '', '启用后统计博客公开页面的浏览；IP 封禁独立于统计开关。')}
    <section class="card">
      <div class="card__head"><h3>访问采集</h3><span class="badge">${enabled ? '已启用' : '已关闭'}</span></div>
      <form id="visit-settings">
        <div class="form-grid">
          <label class="checkbox"><input type="checkbox" name="enabled" ${enabled ? 'checked' : ''}>启用本站访问统计</label>
          <label class="field">保留天数<input type="number" name="retention" min="7" max="730" value="${retention}" required></label>
        </div>
        <p class="card__note">默认关闭。本站数据库按保留周期处理 IP 和浏览记录；后台列表展示脱敏 IP。不使用第三方统计，不记录查询参数。</p>
        <button class="btn mt-3" type="submit">保存设置</button>
      </form>
    </section>
    ${traffic(trend.series, trend.top_paths)}
    <section class="card mt-4">
      <div class="card__head"><h3>访问记录</h3></div>
      <form class="toolbar" id="visit-filter">
        <input type="search" name="q" placeholder="搜索路径或浏览器" aria-label="搜索访问记录" maxlength="80">
        <input type="date" name="day" aria-label="UTC 日期">
        <button class="btn btn--ghost" type="submit">筛选</button>
      </form>
      <div id="visit-results" aria-live="polite"></div>
    </section>
    <section class="card mt-4">
      <div class="card__head"><h3>IP 封禁</h3></div>
      <form class="toolbar" id="ban-form">
        <input name="cidr" placeholder="IP 或 CIDR" aria-label="IP 或 CIDR" maxlength="64" required>
        <input name="reason" placeholder="原因（可选）" aria-label="封禁原因" maxlength="120">
        <button class="btn" type="submit">添加封禁</button>
      </form>
      <div id="ban-results"></div>
    </section>`;
  const visitResults = container.querySelector('#visit-results');
  const filter = container.querySelector('#visit-filter');
  const banResults = container.querySelector('#ban-results');
  const banForm = container.querySelector('#ban-form');
  const prefs = container.querySelector('#visit-settings');
  let requestId = 0;

  function showBans(items) {
    banResults.innerHTML = items.length ? `<ul class="kv-list">${items.map((item) => `<li>
      <span class="mono small visitor-path">${esc(item.cidr)}</span>
      <span class="muted small">${esc(item.reason || '未填写原因')} · ${item.expires_at ? fmtDate(item.expires_at) : '长期'}</span>
      <button class="btn btn--ghost btn--small" type="button" data-unban="${item.id}">解除</button>
    </li>`).join('')}</ul>` : emptyState({ title: '还没有封禁规则' });
  }

  async function loadVisits(page = 1) {
    const id = ++requestId;
    const params = new FormData(filter);
    try {
      const data = await api.get(`/api/admin/visits${qs({ page, day: params.get('day'), q: params.get('q') })}`);
      if (id !== requestId) return;
      visitResults.innerHTML = data.items.length ? `<div class="table-wrap"><table>
        <thead><tr><th>时间</th><th>IP（脱敏）</th><th>页面</th><th>浏览器</th></tr></thead>
        <tbody>${data.items.map((item) => `<tr><td>${fmtDate(item.ts)}</td><td>${esc(item.ip_mask)}</td><td>${esc(item.path)}</td><td>${esc(item.ua)}</td></tr>`).join('')}</tbody>
        </table></div>` : emptyState({ title: '没有符合条件的访问记录' });
      if (data.total) visitResults.append(pagination(data, loadVisits));
    } catch (error) {
      if (id === requestId) visitResults.innerHTML = `<p class="error-box">${esc(error.message)}</p>`;
    }
  }

  filter.addEventListener('submit', (event) => { event.preventDefault(); loadVisits(); });
  prefs.addEventListener('submit', (event) => {
    event.preventDefault();
    return busy(prefs.querySelector('button'), async () => {
      try {
        await api.put('/api/admin/settings', { values: {
          visits_enabled: prefs.elements.enabled.checked,
          visits_retention_days: Number(prefs.elements.retention.value),
        } });
        toast('已保存，博客正在重建', 'ok');
        const status = prefs.closest('.card').querySelector('.badge');
        status.textContent = prefs.elements.enabled.checked ? '已启用' : '已关闭';
      } catch (error) { toast(error.message, 'error'); }
    });
  });
  banForm.addEventListener('submit', (event) => {
    event.preventDefault();
    return busy(banForm.querySelector('button'), async () => {
      try {
        await api.post('/api/admin/bans', Object.fromEntries(new FormData(banForm)));
        banForm.reset();
        showBans((await api.get('/api/admin/bans')).items);
        toast('已保存封禁规则', 'ok');
      } catch (error) { toast(error.message, 'error'); }
    });
  });
  banResults.addEventListener('click', async (event) => {
    const button = event.target.closest('[data-unban]');
    if (!button || !(await confirmAction('解除这条封禁规则？', '解除'))) return;
    return busy(button, async () => {
      try {
        await api.del(`/api/admin/bans/${button.dataset.unban}`);
        showBans((await api.get('/api/admin/bans')).items);
        toast('已解除封禁', 'ok');
      } catch (error) { toast(error.message, 'error'); }
    });
  });
  showBans(bans.items);
  await loadVisits();
}
