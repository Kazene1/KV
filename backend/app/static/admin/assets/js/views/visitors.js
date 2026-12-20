/** 访客记录与 IP 封禁。 */
import { api, qs } from '../api.js';
import { confirmAction, delegate, esc, fmtDate, fmtNumber, pageHead, pagination, toast } from '../ui.js';

const state = { day: '', q: '', page: 1 };

function seriesChart(series) {
  const max = Math.max(1, ...series.map((item) => item.views));
  return `<div class="chart">${series
    .map(
      (item) => `<div class="chart__bar" title="${esc(item.day)}：${item.views} 次浏览 / ${item.visitors} 位访客">
        <div class="chart__fill" style="height:${Math.round((item.views / max) * 100)}%"></div>
        <div class="chart__label">${esc(item.day.slice(5))}</div>
      </div>`
    )
    .join('')}</div>`;
}

export async function render(container, ctx) {
  const [list, bans, series] = await Promise.all([
    api.get(`/api/admin/visits${qs(state)}`),
    api.get('/api/admin/bans'),
    api.get('/api/admin/visits/series?days=30'),
  ]);

  const rows = list.items
    .map(
      (item) => `<tr>
        <td class="small muted nowrap">${fmtDate(item.ts)}</td>
        <td class="mono">${esc(item.ip_mask)}</td>
        <td class="mono small">${esc(item.path)}</td>
        <td class="small muted">${esc(item.ua || '—')}</td>
      </tr>`
    )
    .join('');

  container.innerHTML = `
    ${pageHead('访客与封禁', '')}
    <div class="split">
      <div class="card">
        <div class="card__head"><h3>最近 30 天浏览</h3></div>
        ${seriesChart(series.series)}
        <div class="card__note">数据来自前台打点脚本；关闭页面统计后不再增长。</div>
      </div>
      <div class="card">
        <div class="card__head"><h3>热门页面</h3></div>
        ${
          series.top_paths.length
            ? `<ul class="kv-list">${series.top_paths
                .map(
                  (item) =>
                    `<li><span class="mono">${esc(item.path)}</span><span class="muted">${fmtNumber(item.views)}</span></li>`
                )
                .join('')}</ul>`
            : '<p class="muted small">暂无数据</p>'
        }
      </div>
    </div>

    <div class="card" style="margin-top:1rem">
      <div class="card__head"><h3>IP 封禁</h3></div>
      <form class="toolbar" id="ban-form">
        <input name="cidr" placeholder="IP 或网段，例如 1.2.3.4 或 1.2.3.0/24" required>
        <input name="reason" placeholder="备注（可选）">
        <button class="btn btn--small" type="submit">加入封禁</button>
      </form>
      ${
        bans.items.length
          ? `<table><thead><tr><th>网段</th><th>备注</th><th>加入时间</th><th></th></tr></thead><tbody>
            ${bans.items
              .map(
                (ban) => `<tr data-ban="${ban.id}">
                  <td class="mono">${esc(ban.cidr)}</td>
                  <td class="small">${esc(ban.reason || '—')}</td>
                  <td class="small muted">${fmtDate(ban.created_at)}</td>
                  <td><button class="btn btn--ghost btn--small" data-action="unban">解除</button></td>
                </tr>`
              )
              .join('')}
          </tbody></table>`
          : '<p class="muted small">还没有封禁任何地址。</p>'
      }
    </div>

    <div class="card" style="margin-top:1rem">
      <div class="card__head"><h3>访客明细</h3><span class="muted small">共 ${fmtNumber(list.total)} 条</span></div>
      <div class="toolbar">
        <input type="date" id="visit-day" value="${esc(state.day)}">
        <input type="search" id="visit-q" placeholder="按 IP、路径或 UA 搜索" value="${esc(state.q)}">
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>时间</th><th>IP（脱敏）</th><th>路径</th><th>UA</th></tr></thead>
          <tbody>${rows || '<tr><td colspan="4"><p class="empty">还没有访客记录。</p></td></tr>'}</tbody>
        </table>
      </div>
      <div id="pager"></div>
    </div>`;

  container.querySelector('#pager').append(
    pagination(list, (page) => {
      state.page = page;
      render(container, ctx);
    })
  );

  container.querySelector('#visit-day').addEventListener('change', (event) => {
    state.day = event.target.value;
    state.page = 1;
    render(container, ctx);
  });

  const search = container.querySelector('#visit-q');
  let timer;
  search.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      state.q = search.value.trim();
      state.page = 1;
      render(container, ctx);
    }, 300);
  });

  container.querySelector('#ban-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    const data = new FormData(form);
    try {
      await api.post('/api/admin/bans', {
        cidr: String(data.get('cidr') || '').trim(),
        reason: String(data.get('reason') || '').trim(),
      });
      toast('已加入封禁', 'ok');
      form.reset();
      await render(container, ctx);
    } catch (error) {
      toast(error.message, 'error');
    }
  });

  delegate(container, 'button[data-action="unban"]', 'click', async (event, button) => {
    const id = button.closest('tr')?.dataset.ban;
    if (!id) return;
    if (!(await confirmAction('解除这条封禁？', '解除'))) return;
    try {
      await api.del(`/api/admin/bans/${id}`);
      toast('已解除', 'ok');
      await render(container, ctx);
    } catch (error) {
      toast(error.message, 'error');
    }
  });
}
