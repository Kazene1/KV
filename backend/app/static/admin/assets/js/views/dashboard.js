/** 仪表盘：常用任务、内容概况、最近评论和发布状态。 */
import { api } from '../api.js';
import { emptyState, esc, fmtBytes, fmtDate, fmtNumber, pageHead } from '../ui.js';

export async function render(container) {
  const data = await api.get('/api/admin/dashboard');
  const { posts, comments, media, build, visits } = data;

  const buildBadge = build.running
    ? '<span class="badge badge--warn">构建中…</span>'
    : build.ok === true
      ? `<span class="badge badge--ok">构建成功 · ${fmtDate(build.at)}</span>`
      : build.ok === false
        ? '<span class="badge badge--danger">构建失败</span>'
        : '<span class="badge">从未构建</span>';

  container.innerHTML = `
    ${pageHead('仪表盘', '', '在这里管理内容、审核评论，查看博客发布状态。')}
    <section class="card dashboard-start" aria-labelledby="dashboard-start-title">
      <h3 id="dashboard-start-title">开始创作</h3>
      <p class="muted">写一篇新文章，或回到文章列表继续编辑草稿。</p>
      <div class="row-actions">
        <a class="btn" href="#/editor">写新文章</a>
        <a class="btn btn--ghost" href="#/posts">管理内容</a>
        <a class="btn btn--ghost" href="#/presentation">编辑首页公告</a>
      </div>
    </section>
    <div class="grid-cards mt-4">
      <div class="card stat">
        <span class="stat__label">已发布文章</span>
        <span class="stat__value">${fmtNumber(posts.published)}</span>
        <span class="stat__extra">草稿 ${fmtNumber(posts.drafts)} · 页面 ${fmtNumber(posts.pages)}</span>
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

    <section class="card mt-4">
      <div class="card__head"><h3>访问概况</h3><a class="muted small" href="#/visitors">查看访问统计</a></div>
      <div class="traffic-summary">
        <div><span class="stat__label">今日浏览</span><strong class="stat__value">${fmtNumber(visits.today)}</strong></div>
        <div><span class="stat__label">近 7 天浏览</span><strong class="stat__value">${fmtNumber(visits.week)}</strong></div>
        <div><span class="stat__label">近 7 天独立 IP</span><strong class="stat__value">${fmtNumber(visits.week_visitors)}</strong></div>
      </div>
    </section>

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
        <p class="muted">发布或修改内容后，系统会自动重新生成博客。</p>
        <a class="btn btn--ghost btn--small mt-3" href="#/settings/build">查看构建详情</a>
      </div>
    </div>`;
}
