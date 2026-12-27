import { useEffect, useState } from 'react';
import { api } from '../../backend/app/static/admin/assets/js/api.js';
import { fmtBytes, fmtDate, fmtNumber } from '../../backend/app/static/admin/assets/js/ui.js';

export function Dashboard() {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    api.get('/api/admin/dashboard').then(
      (result) => { if (active) setData(result); },
      (err) => { if (active) setError(err.message); },
    );
    return () => { active = false; };
  }, []);
  if (error) return <div className="card"><div className="error-box" role="alert">{error}</div></div>;
  if (!data) return <p role="status">正在加载…</p>;
  const { posts, media, build } = data;
  const [tone, label] = build.running ? ['warn', '构建中…'] : build.ok === true
    ? ['ok', `构建成功 · ${fmtDate(build.at)}`] : build.ok === false ? ['danger', '构建失败'] : ['', '从未构建'];
  return <>
    <div className="page-head"><div><h2>仪表盘</h2><p className="muted">在这里管理内容，查看博客发布状态。</p></div></div>
    <section className="card dashboard-start" aria-labelledby="dashboard-start-title">
      <h3 id="dashboard-start-title">开始创作</h3>
      <p className="muted">写一篇新文章，或回到文章列表继续编辑草稿。</p>
      <div className="row-actions"><a className="btn" href="#/editor">写新文章</a><a className="btn btn--ghost" href="#/posts">管理内容</a></div>
    </section>
    <div className="grid-cards mt-4">
      <div className="card stat">
        <span className="stat__label">已发布文章</span><span className="stat__value">{fmtNumber(posts.published)}</span>
        <span className="stat__extra">草稿 {fmtNumber(posts.drafts)} · 页面 {fmtNumber(posts.pages)}</span>
      </div>
      <div className="card stat">
        <span className="stat__label">媒体库</span><span className="stat__value">{fmtNumber(media.count)}</span>
        <span className="stat__extra">占用 {fmtBytes(media.bytes)}</span>
      </div>
    </div>
    <div className="card mt-4">
      <div className="card__head"><h3>站点构建</h3><span className={tone ? `badge badge--${tone}` : 'badge'}>{label}</span></div>
      <p className="muted">发布或修改内容后，系统会自动重新生成博客。</p>
    </div>
  </>;
}
