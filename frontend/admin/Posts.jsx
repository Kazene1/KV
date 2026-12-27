import { useFeedback } from './Feedback.jsx';
import { useState } from 'react';
import { api, fmtDate, PageHead, Pager, qs, ResourceStatus, useResource, useSearch } from './shared.jsx';

export function Posts() {
  const { toast, confirmAction } = useFeedback();
  const [filters, setFilters] = useState({ kind: '', status: '', tag: '', page: 1 });
  const [text, q, setText] = useSearch();
  const [busy, setBusy] = useState(false);
  const query = qs({ ...filters, q });
  const { data, error, refresh } = useResource(async () => {
    const [list, tags] = await Promise.all([api.get(`/api/admin/posts${query}`), api.get('/api/admin/tags')]);
    return { list, tags };
  }, query);
  const filter = (key, value) => setFilters((prev) => ({ ...prev, [key]: value, page: 1 }));
  if (!data) return <ResourceStatus error={error} />;
  const { list, tags } = data;
  async function act(post, action) {
    if (busy) return;
    setBusy(true);
    try {
      const endpoint = `/api/admin/posts/${post.id}`;
      if (action === 'delete') {
        if (!await confirmAction(`删除《${post.title}》？此操作不可撤销。`, '删除')) return;
        await api.del(endpoint);
      } else if (action === 'pin') {
        await api.post(`${endpoint}/pin`, { pinned: !post.pinned });
      } else {
        await api.post(`${endpoint}/status`, { status: post.status === 'published' ? 'draft' : 'published' });
      }
      toast('已更新，站点将在后台重建', 'ok');
      refresh();
    } catch (err) { toast(err.message, 'error'); } finally { setBusy(false); }
  }
  return <><PageHead title="文章与页面"><a className="btn" href="#/editor">写新文章</a></PageHead>
    <div className="card"><div className="toolbar">
      <select id="filter-kind" aria-label="类型" value={filters.kind} onChange={(e) => filter('kind', e.target.value)}><option value="">全部类型</option><option value="post">文章</option><option value="page">页面</option></select>
      <select id="filter-status" aria-label="状态" value={filters.status} onChange={(e) => filter('status', e.target.value)}><option value="">全部状态</option><option value="published">已发布</option><option value="draft">草稿</option></select>
      <select id="filter-tag" aria-label="标签" value={filters.tag} onChange={(e) => filter('tag', e.target.value)}><option value="">全部标签</option>{tags.items.map((tag) => <option key={tag.name} value={tag.name}>{tag.name}（{tag.count}）</option>)}</select>
      <input type="search" id="filter-q" aria-label="搜索标题或正文" placeholder="搜索标题或正文" value={text} onChange={(e) => { setText(e.target.value); filter('page', 1); }} />
      <span className="spacer"/><span className="muted small">合计 {list.total} 条</span>
    </div><div className="table-wrap"><table>
      <thead><tr><th>标题</th><th>状态</th><th>标签</th><th>更新时间</th><th>操作</th></tr></thead>
      <tbody>{list.items.map((post) => <tr key={post.id}>
        <td><div className="post-title"><a href={`#/editor/${post.id}`}>{post.title}</a><span className="post-meta mono">/{post.slug}/</span></div></td>
        <td><span className={post.status === 'published' ? 'badge badge--ok' : 'badge'}>{post.status === 'published' ? '已发布' : '草稿'}</span>{' '}{post.kind === 'page' && <span className="badge badge--info">页面</span>}{' '}{post.pinned && <span className="badge badge--warn">置顶</span>}</td>
        <td className="small muted nowrap">{post.tags.length ? post.tags.map((tag) => <span className="tag" key={tag}>{tag}</span>) : '—'}</td>
        <td className="small muted nowrap">{fmtDate(post.updated_at, false)}</td>
        <td><div className="row-actions"><a className="btn btn--ghost btn--small" href={`#/editor/${post.id}`}>编辑</a>{[['toggle', post.status === 'published' ? '下架' : '发布'], ['pin', post.pinned ? '取消置顶' : '置顶'], ['delete', '删除']].map(([action, label]) => <button key={action} type="button" className="btn btn--ghost btn--small" disabled={busy} onClick={() => act(post, action)}>{label}</button>)}</div></td>
      </tr>)}{!list.items.length && <tr><td colSpan={5}><p className="empty">没有符合条件的内容。</p></td></tr>}</tbody>
    </table></div><Pager list={list} onPage={(page) => setFilters((prev) => ({ ...prev, page }))} /></div>
  </>;
}
