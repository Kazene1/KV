import { useFeedback } from './Feedback.jsx';
import { useRef, useState } from 'react';
import { api, Field, PageHead, ResourceStatus, useResource } from './shared.jsx';

const EMPTY = { id: 0, kind: 'post', title: '', slug: '', summary: '', content: '', category: '', status: 'draft', tags: [], cover_media_id: 0, pinned: false };
const TOOLS = [
  ['加粗', '**', '**', '粗体'], ['斜体', '*', '*', '斜体'], ['标题', '## ', '', '小标题'],
  ['引用', '> ', '', '引用'], ['列表', '- ', '', '列表项'], ['代码', '```\n', '\n```', 'code'],
  ['链接', '[', '](https://)', '链接文字'], ['图片', '![', '](/media/1)', '图片描述'],
  ['表格', '\n| 列 1 | 列 2 |\n| --- | --- |\n| a | b |\n', '', ''],
];

export function Editor({ params, navigate, siteUrl }) {
  const id = Number(params[1] || 0);
  const { data: post, error } = useResource(() => id ? api.get(`/api/admin/posts/${id}`) : Promise.resolve(EMPTY), id);
  return post ? <EditorForm {...{ post, navigate, siteUrl }} /> : <ResourceStatus error={error} />;
}

function EditorForm({ post, navigate, siteUrl }) {
  const { toast, modal, confirmAction } = useFeedback();
  const [text, setText] = useState(post.content);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [cover, setCover] = useState(post.cover_media_id || 0);
  const form = useRef(null);
  const textarea = useRef(null);
  const published = post.status === 'published';
  const cjk = (text.match(/[\u4e00-\u9fff]/g) || []).length;
  const latin = text.split(/\s+/).filter((part) => /[A-Za-z0-9]/.test(part)).length;

  function insert(before, after = '', placeholder = '') {
    const input = textarea.current;
    const { selectionStart: start, selectionEnd: end } = input;
    const selected = input.value.slice(start, end) || placeholder;
    input.setRangeText(`${before}${selected}${after}`, start, end);
    input.focus();
    input.setSelectionRange(start + before.length, start + before.length + selected.length);
    setText(input.value); setDirty(true);
  }
  async function run(fn) {
    if (busy) return;
    setBusy(true);
    try { await fn(); } catch (err) { toast(err.message, 'error'); } finally { setBusy(false); }
  }
  function save(publish) {
    const data = Object.fromEntries(new FormData(form.current));
    for (const key of ['title', 'slug', 'summary', 'category']) data[key] = data[key].trim();
    if (!data.title) { toast('标题不能为空', 'error'); return; }
    data.tags = data.tags.split(',').map((tag) => tag.trim()).filter(Boolean);
    data.status = publish ? 'published' : data.status;
    data.cover_media_id = Number(cover) || 0;
    data.pinned = data.pinned === 'on';
    run(async () => {
      const saved = post.id ? await api.put(`/api/admin/posts/${post.id}`, data) : await api.post('/api/admin/posts', data);
      setDirty(false);
      toast(saved.status === 'published' ? '已保存，正在重建站点' : '已保存草稿', 'ok');
      navigate(`#/editor/${saved.id}`);
    });
  }
  function selectCover() {
    run(async () => {
      const { items } = await api.get('/api/admin/media?page_size=24');
      const body = (close) => items.length ? <div className="media-grid">{items.map((item) =>
        <button key={item.id} type="button" className="media-item" title={item.filename} onClick={() => close(item.id)}>
          <img src={item.thumb_url} alt={item.filename} loading="lazy" />
        </button>)}</div> : <p className="empty">媒体库还是空的，先到「媒体库」上传图片。</p>;
      const selected = await modal({ title: '选择封面', body, actions: [{ label: '取消', value: null }] });
      if (selected) { setCover(Number(selected)); setDirty(true); }
    });
  }
  const publicPath = post.kind === 'page' ? `/${encodeURIComponent(post.slug)}/` : `/posts/${encodeURIComponent(post.slug)}/`;
  return <>
    <PageHead title={post.id ? '编辑内容' : '新建内容'} description={published ? '已发布：保存后会自动重建站点。' : '草稿不会出现在前台，发布后才会构建进站点。'}>
      {post.id && published && <a className="btn btn--ghost" href={`${siteUrl}${publicPath}`} target="_blank" rel="noopener">查看线上页面</a>}
      {post.id !== 0 && <button className="btn btn--quiet" type="button" disabled={busy} onClick={() => run(async () => {
        if (!await confirmAction('删除这篇内容？无法撤销。', '删除')) return;
        await api.del(`/api/admin/posts/${post.id}`); setDirty(false); toast('已删除', 'ok'); navigate('#/posts');
      })}>删除</button>}
      <button className="btn btn--ghost" type="button" data-action="save" disabled={busy} onClick={() => save(false)}>{published ? '保存' : '存为草稿'}</button>
      <button className="btn" type="button" data-action="publish" disabled={busy} onClick={() => save(true)}>{published ? '保存并重建' : '保存并发布'}</button>
    </PageHead>
    <form ref={form} className="editor" id="editor-form" autoComplete="off" data-dirty={dirty ? '1' : '0'} onInput={() => setDirty(true)}
      onSubmit={(e) => { e.preventDefault(); save(false); }} onKeyDown={(e) => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); save(published); }
      }}>
      <div className={dirty ? 'editor__main card is-dirty' : 'editor__main card'}>
        <input className="editor__title" name="title" aria-label="标题" placeholder="标题" defaultValue={post.title} maxLength={200} required />
        <div className="md-toolbar">{TOOLS.map(([label, ...snippet]) => <button type="button" key={label} onClick={() => insert(...snippet)}>{label}</button>)}</div>
        <textarea className="editor__body" ref={textarea} name="content" spellCheck={false} aria-label="正文" defaultValue={post.content}
          placeholder="用 Markdown 写作；⌘/Ctrl + S 保存，Tab 缩进两格。" onInput={(e) => setText(e.currentTarget.value)}
          onKeyDown={(e) => { if (e.key === 'Tab' && !e.shiftKey) { e.preventDefault(); insert('  '); } }} />
        <div className="editor__status"><span id="word-count">{cjk + latin} 字 · {text.length} 字符</span><span>Markdown · 由 Hugo 渲染</span></div>
      </div>
      <aside className="card">
        <Field name="kind" label="类型"><select name="kind" id="kind" defaultValue={post.kind}><option value="post">文章（出现在首页列表）</option><option value="page">独立页面</option></select></Field>
        <Field name="status" label="状态"><select name="status" id="status" defaultValue={post.status}><option value="draft">草稿</option><option value="published">已发布</option></select></Field>
        <Field name="slug" label="固定链接（slug）" defaultValue={post.slug} placeholder="留空则按标题生成" hint="只允许小写字母、数字、中文与连字符。" />
        <Field name="category" label="分类" defaultValue={post.category} placeholder="例如：随笔" />
        <Field name="tags" label="标签" defaultValue={post.tags.join(', ')} placeholder="用英文逗号分隔" />
        <Field name="summary" label="摘要"><textarea id="summary" name="summary" rows={3} maxLength={300} defaultValue={post.summary} /></Field>
        <Field name="cover_media_id" label="封面图" hint="0 表示不使用封面。"><div className="toolbar">
          <input id="cover_media_id" className="input input--narrow" name="cover_media_id" type="number" min={0} value={cover} onChange={(e) => setCover(e.target.value)} />
          <button type="button" className="btn btn--ghost btn--small" disabled={busy} onClick={selectCover}>从媒体库选择</button>
        </div></Field>
        <label className="checkbox"><input type="checkbox" name="pinned" defaultChecked={post.pinned} />置顶到首页</label>
      </aside>
    </form>
  </>;
}
