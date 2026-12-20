/** 文章与页面列表。 */
import { api, qs } from '../api.js';
import {
  confirmAction,
  delegate,
  esc,
  fmtDate,
  pageHead,
  pagination,
  toast,
} from '../ui.js';

const filters = { kind: '', status: '', q: '', tag: '', page: 1 };

export async function render(container, ctx) {
  const [list, tags] = await Promise.all([
    api.get(`/api/admin/posts${qs(filters)}`),
    api.get('/api/admin/tags'),
  ]);

  const rows = list.items
    .map((post) => {
      const statusBadge =
        post.status === 'published'
          ? '<span class="badge badge--ok">已发布</span>'
          : '<span class="badge">草稿</span>';
      const kindBadge = post.kind === 'page' ? '<span class="badge badge--info">页面</span>' : '';
      const pinBadge = post.pinned ? '<span class="badge badge--warn">置顶</span>' : '';
      return `<tr data-id="${post.id}">
        <td>
          <div class="post-title">
            <a href="#/editor/${post.id}">${esc(post.title)}</a>
            <span class="post-meta mono">/${esc(post.slug)}/</span>
          </div>
        </td>
        <td>${statusBadge} ${kindBadge} ${pinBadge}</td>
        <td class="small muted nowrap">${post.tags.map((tag) => `<span class="tag">${esc(tag)}</span>`).join(' ') || '—'}</td>
        <td class="small muted nowrap">${fmtDate(post.updated_at, false)}</td>
        <td>
          <div class="row-actions">
            <a class="btn btn--ghost btn--small" href="#/editor/${post.id}">编辑</a>
            <button class="btn btn--ghost btn--small" data-action="toggle">${post.status === 'published' ? '下架' : '发布'}</button>
            <button class="btn btn--ghost btn--small" data-action="pin">${post.pinned ? '取消置顶' : '置顶'}</button>
            <button class="btn btn--ghost btn--small" data-action="delete">删除</button>
          </div>
        </td>
      </tr>`;
    })
    .join('');

  container.innerHTML = `
    ${pageHead('文章与页面', '<a class="btn" href="#/editor">写新文章</a>')}
    <div class="card">
      <div class="toolbar">
        <select id="filter-kind" aria-label="类型">
          <option value="">全部类型</option>
          <option value="post" ${filters.kind === 'post' ? 'selected' : ''}>文章</option>
          <option value="page" ${filters.kind === 'page' ? 'selected' : ''}>页面</option>
        </select>
        <select id="filter-status" aria-label="状态">
          <option value="">全部状态</option>
          <option value="published" ${filters.status === 'published' ? 'selected' : ''}>已发布</option>
          <option value="draft" ${filters.status === 'draft' ? 'selected' : ''}>草稿</option>
        </select>
        <select id="filter-tag" aria-label="标签">
          <option value="">全部标签</option>
          ${tags.items
            .map(
              (tag) =>
                `<option value="${esc(tag.name)}" ${filters.tag === tag.name ? 'selected' : ''}>${esc(tag.name)}（${tag.count}）</option>`
            )
            .join('')}
        </select>
        <input type="search" id="filter-q" placeholder="搜索标题或正文" value="${esc(filters.q)}">
        <span class="spacer"></span>
        <span class="muted small">合计 ${list.total} 条</span>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>标题</th><th>状态</th><th>标签</th><th>更新时间</th><th></th></tr></thead>
          <tbody>${rows || '<tr><td colspan="5"><p class="empty">还没有内容，点击右上角开始写第一篇。</p></td></tr>'}</tbody>
        </table>
      </div>
      <div id="pager"></div>
    </div>`;

  const pager = pagination(list, (page) => {
    filters.page = page;
    render(container, ctx);
  });
  container.querySelector('#pager').append(pager);

  const applyFilters = () => {
    filters.page = 1;
    render(container, ctx);
  };
  container.querySelector('#filter-kind').addEventListener('change', (event) => {
    filters.kind = event.target.value;
    applyFilters();
  });
  container.querySelector('#filter-status').addEventListener('change', (event) => {
    filters.status = event.target.value;
    applyFilters();
  });
  container.querySelector('#filter-tag').addEventListener('change', (event) => {
    filters.tag = event.target.value;
    applyFilters();
  });
  const search = container.querySelector('#filter-q');
  let timer;
  search.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      filters.q = search.value.trim();
      applyFilters();
    }, 300);
  });

  delegate(container, 'button[data-action]', 'click', async (event, button) => {
    const row = button.closest('tr');
    const id = row?.dataset.id;
    if (!id) return;
    const action = button.dataset.action;
    try {
      if (action === 'toggle') {
        const nowPublished = button.textContent.trim() === '下架';
        await api.post(`/api/admin/posts/${id}/status`, {
          status: nowPublished ? 'draft' : 'published',
        });
        toast(nowPublished ? '已下架，正在重建站点' : '已发布，正在重建站点', 'ok');
      } else if (action === 'pin') {
        const pin = button.textContent.trim() === '置顶';
        await api.post(`/api/admin/posts/${id}/pin`, { pinned: pin });
        toast(pin ? '已置顶' : '已取消置顶', 'ok');
      } else if (action === 'delete') {
        const title = row.querySelector('.post-title a').textContent;
        if (!(await confirmAction(`删除《${title}》？此操作不可撤销。`, '删除'))) return;
        await api.del(`/api/admin/posts/${id}`);
        toast('已删除，正在重建站点', 'ok');
      }
      await render(container, ctx);
    } catch (error) {
      toast(error.message, 'error');
    }
  });
}
