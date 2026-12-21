/** 仪表盘：常用任务、内容概况和发布状态。 */
import { api } from '../api.js';
import { fmtBytes, fmtDate, fmtNumber, pageHead } from '../ui.js';

export async function render(container) {
  const data = await api.get('/api/admin/dashboard');
  const { posts, media, build } = data;

  const buildBadge = build.running
    ? '<span class="badge badge--warn">构建中…</span>'
    : build.ok === true
      ? `<span class="badge badge--ok">构建成功 · ${fmtDate(build.at)}</span>`
      : build.ok === false
        ? '<span class="badge badge--danger">构建失败</span>'
        : '<span class="badge">从未构建</span>';

  container.innerHTML = `
    ${pageHead('仪表盘', '', '在这里管理内容，查看博客发布状态。')}
    <section class="card dashboard-start" aria-labelledby="dashboard-start-title">
      <h3 id="dashboard-start-title">开始创作</h3>
      <p class="muted">写一篇新文章，或回到文章列表继续编辑草稿。</p>
      <div class="row-actions">
        <a class="btn" href="#/editor">写新文章</a>
        <a class="btn btn--ghost" href="#/posts">管理内容</a>
      </div>
    </section>
    <div class="grid-cards mt-4">
      <div class="card stat">
        <span class="stat__label">已发布文章</span>
        <span class="stat__value">${fmtNumber(posts.published)}</span>
        <span class="stat__extra">草稿 ${fmtNumber(posts.drafts)} · 页面 ${fmtNumber(posts.pages)}</span>
      </div>
      <div class="card stat">
        <span class="stat__label">媒体库</span>
        <span class="stat__value">${fmtNumber(media.count)}</span>
        <span class="stat__extra">占用 ${fmtBytes(media.bytes)}</span>
      </div>
    </div>

    <div class="card mt-4">
        <div class="card__head"><h3>站点构建</h3>${buildBadge}</div>
        <p class="muted">发布或修改内容后，系统会自动重新生成博客。</p>
    </div>`;
}
