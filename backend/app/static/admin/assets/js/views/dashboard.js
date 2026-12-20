/** 仪表盘：站点概况、访客趋势、构建状态、最近评论。 */
import { api } from '../api.js';
import { busy, delegate, emptyState, esc, fmtBytes, fmtDate, fmtNumber, pageHead, toast } from '../ui.js';

function chart(series) {
  const max = Math.max(1, ...series.map((item) => item.views));
  const bars = series
    .map((item) => {
      const height = Math.round((item.views / max) * 100);
      return `<div class="chart__bar" title="${esc(item.day)}：${item.views} 次浏览 / ${item.visitors} 位访客">
        <div class="chart__fill" style="height:${height}%"></div>
        <div class="chart__label">${esc(item.day.slice(5))}</div>
      </div>`;
    })
    .join('');
  return `<div class="chart">${bars}</div>`;
}

function barList(items, emptyText) {
  if (!items.length) return `<p class="muted small">${esc(emptyText)}</p>`;
  const max = Math.max(...items.map((item) => item.views));
  return `<div class="bar-list">${items
    .map(
      (item) => `<div class="bar-row">
        <div class="bar-row__meta"><span class="mono">${esc(item.path)}</span><span>${fmtNumber(item.views)}</span></div>
        <div class="bar-row__track"><div class="bar-row__fill" style="width:${Math.max(4, Math.round((item.views / max) * 100))}%"></div></div>
      </div>`
    )
    .join('')}</div>`;
}

export async function render(container, ctx) {
  const data = await api.get('/api/admin/dashboard');
  const { posts, comments, media, visits, build } = data;
  const blogUrl = ctx.siteUrl || '';

  const buildBadge = build.running
    ? '<span class="badge badge--warn">构建中…</span>'
    : build.ok === true
      ? `<span class="badge badge--ok">构建成功 · ${fmtDate(build.at)}</span>`
      : build.ok === false
        ? '<span class="badge badge--danger">构建失败</span>'
        : '<span class="badge">从未构建</span>';

  container.innerHTML = `
    ${pageHead(
      '仪表盘',
      `<button class="btn btn--ghost" data-action="build">重新构建站点</button>
       ${blogUrl ? `<a class="btn" href="${esc(blogUrl)}" target="_blank" rel="noopener">打开博客</a>` : ''}`,
      '发布、评论、访客与站点构建的当前状态。'
    )}
    <div class="grid-cards">
      <div class="card stat">
        <span class="stat__label">已发布文章</span>
        <span class="stat__value">${fmtNumber(posts.published)}</span>
        <span class="stat__extra">草稿 ${fmtNumber(posts.drafts)} · 页面 ${fmtNumber(posts.pages)}</span>
      </div>
      <div class="card stat">
        <span class="stat__label">今日浏览 / 访客</span>
        <span class="stat__value">${fmtNumber(visits.today)}</span>
        <span class="stat__extra">7 天 ${fmtNumber(visits.week)} 次 · ${fmtNumber(visits.week_visitors)} 位访客</span>
      </div>
      <div class="card stat">
        <span class="stat__label">待审核评论</span>
        <span class="stat__value">${fmtNumber(comments.pending)}</span>
        <span class="stat__extra">已通过 ${fmtNumber(comments.approved)} · 垃圾 ${fmtNumber(comments.spam)}</span>
      </div>
      <div class="card stat">
        <span class="stat__label">媒体库</span>
        <span class="stat__value">${fmtNumber(media.count)}</span>
        <span class="stat__extra">占用 ${fmtBytes(media.bytes)}</span>
      </div>
    </div>

    <div class="split mt-4">
      <div class="card">
        <div class="card__head"><h3>最近 14 天浏览</h3><span class="badge">${esc(data.version)}</span></div>
        ${chart(visits.series)}
        <div class="card__note">页面浏览来自站点上的轻量打点脚本，不含后台与管理接口请求。</div>
      </div>
      <div class="card">
        <div class="card__head"><h3>热门页面</h3></div>
        ${barList(visits.top_paths, '还没有访客数据')}
      </div>
    </div>

    <div class="split mt-4">
      <div class="card">
        <div class="card__head"><h3>最近评论</h3><a class="muted small" href="#/comments">全部评论</a></div>
        ${
          data.recent_comments.length
            ? `<ul class="kv-list">${data.recent_comments
                .map(
                  (item) => `<li><strong>${esc(item.author)}</strong>
                    <span class="muted small">${esc(item.post_slug)}</span>
                    <span class="muted">${fmtDate(item.created_at)}</span></li>`
                )
                .join('')}</ul>`
            : emptyState({
                title: '还没有评论',
                text: '前台文章页的评论提交后会出现在这里，取决于是否需要审核。',
              })
        }
      </div>
      <div class="card">
        <div class="card__head"><h3>站点构建</h3>${buildBadge}</div>
        <p class="small muted">Hugo：${build.hugo ? `<span class="mono">${esc(build.hugo)}</span>` : '未找到，站点无法构建'}</p>
        <p class="small muted">产物目录：<span class="mono">${esc(build.public_dir || '')}</span></p>
        ${
          build.output
            ? `<details><summary class="small muted">查看上次构建日志</summary><pre class="pre">${esc(build.output)}</pre></details>`
            : ''
        }
        <div class="card__note">发布、修改或删除文章时会自动重建；也可以在页面顶部手动触发。</div>
      </div>
    </div>`;

  delegate(container, '[data-action="build"]', 'click', (event, button) =>
    busy(button, async () => {
      toast('正在构建，请稍候…');
      try {
        const result = await api.post('/api/admin/site/build', {});
        toast(
          result.ok ? `构建成功（${result.duration_ms} ms）` : `构建失败：${result.message}`,
          result.ok ? 'ok' : 'error'
        );
        await render(container, ctx);
      } catch (error) {
        toast(error.message, 'error');
      }
    })
  );
}
