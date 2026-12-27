import { useFeedback } from './Feedback.jsx';
import { useRef, useState } from 'react';
import { api, fmtBytes, fmtDate, PageHead, Pager, qs, ResourceStatus, useResource, useSearch } from './shared.jsx';

export function Media() {
  const { toast, confirmAction } = useFeedback();
  const [page, setPage] = useState(1);
  const [text, q, setText] = useSearch();
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);
  const input = useRef(null);
  const query = qs({ page, q });
  const { data: list, error, refresh } = useResource(() => api.get(`/api/admin/media${query}`), query);
  if (!list) return <ResourceStatus error={error} />;

  async function upload(files) {
    if (busy) return;
    const images = [...files].filter((file) => file.type.startsWith('image/'));
    if (!images.length) { toast('只能上传图片文件', 'error'); return; }
    setBusy(true);
    let uploaded = 0;
    try {
      for (const file of images) {
        const form = new FormData();
        form.append('file', file, file.name);
        try { await api.upload('/api/admin/media', form); uploaded++; }
        catch (err) { toast(`${file.name}：${err.message}`, 'error'); }
      }
      if (uploaded) toast(`已上传 ${uploaded} 张图片`, 'ok');
      setPage(1);
      refresh();
    } finally { setBusy(false); }
  }
  async function remove(id) {
    if (busy) return;
    setBusy(true);
    try {
      if (!await confirmAction('删除这张图片？文章中引用它的地方会变成破图。', '删除')) return;
      await api.del(`/api/admin/media/${id}`);
      toast('已删除', 'ok'); refresh();
    } catch (err) { toast(err.message, 'error'); } finally { setBusy(false); }
  }
  async function copy(id) {
    const text = `![图片](/media/${id})`;
    try { await navigator.clipboard.writeText(text); toast(`已复制：${text}`, 'ok'); }
    catch { toast(text); }
  }
  return <><PageHead title="媒体库"><span className="muted small">{list.total} 个文件</span></PageHead>
    <div className="card"><div className="toolbar">
      <input type="search" id="media-q" aria-label="搜索文件名" placeholder="搜索文件名" value={text} onChange={(e) => { setText(e.target.value); setPage(1); }} />
      <span className="spacer" />
      <button type="button" className="btn btn--ghost btn--small" disabled={busy} onClick={() => input.current.click()}>上传图片</button>
      <input type="file" id="media-input" ref={input} accept="image/*" multiple hidden onChange={(e) => { const files = [...e.target.files]; e.target.value = ''; if (files.length) upload(files); }} />
    </div>
    <button type="button" id="upload-zone" className={drag ? 'upload-zone is-dragover' : 'upload-zone'} disabled={busy} onClick={() => input.current.click()}
      onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
      onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files); }}>
      把图片拖到这里，或点击选择文件<br/><span className="small">支持 JPEG / PNG / GIF / WebP / AVIF，单张不超过 15 MB</span>
    </button>
    <div className="media-grid mt-4" id="media-grid">{list.items.map((item) => <figure className="media-item" key={item.id} title={`${item.filename}\n${item.width || '?'}×${item.height || '?'} · ${fmtBytes(item.size)} · ${fmtDate(item.created_at)}`}>
      <img src={item.thumb_url} alt={item.filename} loading="lazy"/>
      <div className="media-item__bar"><button type="button" className="btn btn--ghost btn--small" onClick={() => copy(item.id)}>复制</button><button type="button" className="btn btn--ghost btn--small" disabled={busy} onClick={() => remove(item.id)}>删除</button></div>
    </figure>)}{!list.items.length && <div className="media-grid__empty"><p className="muted small">没有图片，可以拖入或选择文件上传。</p></div>}</div>
    <Pager list={list} onPage={setPage}/><p className="card__note">在文章中使用 <span className="mono">![描述](/media/12)</span> 引用上传的图片。</p></div>
  </>;
}
