/** 评论审核。 */
import { api, qs } from '../api.js';
import { confirmAction, delegate, esc, fmtDate, pageHead, pagination, toast } from '../ui.js';

const state = { status: 'pending', q: '', page: 1 };

const TABS = [
  ['pending', '待审核'],
  ['approved', '已通过'],
  ['spam', '垃圾'],
  ['', '全部'],
];

export async function render(container, ctx) {
  const list = await api.get(`/api/admin/comments${qs(state)}`);

  const items = list.items
    .map(
      (item) => `<article class="comment-item" data-id="${item.id}">
        <div class="comment-item__head">
          <input type="checkbox" data-role="select" aria-label="选择评论">
          <span class="comment-item__author">${esc(item.author)}</span>
          ${item.email ? `<span class="muted small">${esc(item.email)}</span>` : ''}
          <span class="muted small mono">${esc(item.post_slug)}</span>
          <span class="muted small">${fmtDate(item.created_at)}</span>
          <span class="badge ${item.status === 'approved' ? 'badge--ok' : item.status === 'spam' ? 'badge--danger' : 'badge--warn'}">
            ${item.status === 'approved' ? '已通过' : item.status === 'spam' ? '垃圾' : '待审核'}
          </span>
        </div>
        <p class="comment-item__body">${esc(item.body)}</p>
        <div class="comment-item__actions">
          <button class="btn btn--ghost btn--small" data-action="approve">通过</button>
          <button class="btn btn--ghost btn--small" data-action="pending">转待审</button>
          <button class="btn btn--ghost btn--small" data-action="spam">标记垃圾</button>
          <button class="btn btn--ghost btn--small" data-action="delete">删除</button>
        </div>
      </article>`
    )
    .join('');

  container.innerHTML = `
    ${pageHead('评论', `<span class="muted small">共 ${list.total} 条</span>`)}
    <div class="card">
      <div class="tabs" id="comment-tabs">
        ${TABS.map(
          ([value, label]) =>
            `<button role="tab" data-tab="${value}" aria-selected="${state.status === value}">${label}</button>`
        ).join('')}
      </div>
      <div class="toolbar">
        <input type="search" id="comment-q" placeholder="搜索昵称或内容" value="${esc(state.q)}">
        <span class="spacer"></span>
        <button class="btn btn--ghost btn--small" data-bulk="approve">批量通过</button>
        <button class="btn btn--ghost btn--small" data-bulk="spam">批量标记垃圾</button>
        <button class="btn btn--ghost btn--small" data-bulk="delete">批量删除</button>
      </div>
      <div id="comment-list">${items || '<p class="empty">这里还没有评论。</p>'}</div>
      <div id="pager"></div>
    </div>`;

  container.querySelector('#pager').append(
    pagination(list, (page) => {
      state.page = page;
      render(container, ctx);
    })
  );

  container.querySelector('#comment-tabs').addEventListener('click', (event) => {
    const button = event.target.closest('button[data-tab]');
    if (!button) return;
    state.status = button.dataset.tab;
    state.page = 1;
    render(container, ctx);
  });

  const search = container.querySelector('#comment-q');
  let timer;
  search.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      state.q = search.value.trim();
      state.page = 1;
      render(container, ctx);
    }, 300);
  });

  const selectedIds = () =>
    Array.from(container.querySelectorAll('.comment-item'))
      .filter((item) => item.querySelector('[data-role="select"]').checked)
      .map((item) => Number(item.dataset.id));

  delegate(container, 'button[data-action]', 'click', async (event, button) => {
    const article = button.closest('.comment-item');
    const id = Number(article?.dataset.id);
    if (!id) return;
    const action = button.dataset.action;
    try {
      if (action === 'delete') {
        if (!(await confirmAction('删除这条评论？', '删除'))) return;
        await api.del(`/api/admin/comments/${id}`);
      } else {
        const status = action === 'approve' ? 'approved' : action === 'spam' ? 'spam' : 'pending';
        await api.post(`/api/admin/comments/${id}/status`, { status });
      }
      toast('已更新', 'ok');
      await render(container, ctx);
    } catch (error) {
      toast(error.message, 'error');
    }
  });

  delegate(container, 'button[data-bulk]', 'click', async (event, button) => {
    const ids = selectedIds();
    if (!ids.length) {
      toast('先勾选评论', 'error');
      return;
    }
    const action = button.dataset.bulk;
    if (action === 'delete' && !(await confirmAction(`删除选中的 ${ids.length} 条评论？`, '删除'))) {
      return;
    }
    try {
      const result = await api.post('/api/admin/comments/bulk', { action, ids });
      toast(`已处理 ${result.affected} 条`, 'ok');
      await render(container, ctx);
    } catch (error) {
      toast(error.message, 'error');
    }
  });
}
