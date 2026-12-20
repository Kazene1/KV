/** 媒体库：拖拽/点击上传、复制 Markdown、删除。 */
import { api, qs } from '../api.js';
import { confirmAction, delegate, esc, fmtBytes, fmtDate, pageHead, pagination, toast } from '../ui.js';

const state = { page: 1, q: '' };

async function uploadFiles(files, container, ctx) {
  const list = Array.from(files).filter((file) => file.type.startsWith('image/'));
  if (!list.length) {
    toast('只能上传图片文件', 'error');
    return;
  }
  let done = 0;
  for (const file of list) {
    const form = new FormData();
    form.append('file', file, file.name);
    try {
      await api.upload('/api/admin/media', form);
      done += 1;
    } catch (error) {
      toast(`${file.name}：${error.message}`, 'error');
    }
  }
  if (done) toast(`已上传 ${done} 张图片`, 'ok');
  state.page = 1;
  await render(container, ctx);
}

export async function render(container, ctx) {
  const list = await api.get(`/api/admin/media${qs(state)}`);

  const grid = list.items
    .map(
      (item) => `<figure class="media-item" data-id="${item.id}">
        <img src="${esc(item.thumb_url)}" alt="${esc(item.filename)}" loading="lazy">
        <div class="media-item__bar">
          <button class="btn btn--ghost btn--small" data-action="copy">复制</button>
          <button class="btn btn--ghost btn--small" data-action="delete">删除</button>
        </div>
      </figure>`
    )
    .join('');

  container.innerHTML = `
    ${pageHead('媒体库', `<span class="muted small">${list.total} 个文件</span>`)}
    <div class="card">
      <div class="toolbar">
        <input type="search" id="media-q" placeholder="搜索文件名" value="${esc(state.q)}">
        <span class="spacer"></span>
        <label class="btn btn--ghost btn--small" style="cursor:pointer">
          上传图片<input type="file" id="media-input" accept="image/*" multiple hidden>
        </label>
      </div>
      <div class="upload-zone" id="upload-zone">把图片拖到这里，或点击选择文件<br>
        <span class="small">支持 JPEG / PNG / GIF / WebP / AVIF，单张不超过 15 MB</span>
      </div>
      <div class="media-grid" id="media-grid" style="margin-top:1rem">
        ${grid || '<p class="empty" style="grid-column:1/-1">媒体库是空的，上传第一张图片吧。</p>'}
      </div>
      <div id="pager"></div>
      <p class="card__note">图片地址形如 <span class="mono">/media/12</span>，在文章里写
        <span class="mono">![描述](/media/12)</span> 即可显示；分享卡片和缩略图会自动使用同一份文件。</p>
    </div>`;

  container.querySelector('#pager').append(
    pagination(list, (page) => {
      state.page = page;
      render(container, ctx);
    })
  );

  const search = container.querySelector('#media-q');
  let timer;
  search.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      state.q = search.value.trim();
      state.page = 1;
      render(container, ctx);
    }, 300);
  });

  const input = container.querySelector('#media-input');
  input.addEventListener('change', () => uploadFiles(input.files, container, ctx));

  const zone = container.querySelector('#upload-zone');
  zone.addEventListener('click', () => input.click());
  ['dragenter', 'dragover'].forEach((name) =>
    zone.addEventListener(name, (event) => {
      event.preventDefault();
      zone.classList.add('is-dragover');
    })
  );
  ['dragleave', 'drop'].forEach((name) =>
    zone.addEventListener(name, (event) => {
      event.preventDefault();
      zone.classList.remove('is-dragover');
    })
  );
  zone.addEventListener('drop', (event) => uploadFiles(event.dataTransfer.files, container, ctx));

  delegate(container, 'button[data-action]', 'click', async (event, button) => {
    const figure = button.closest('.media-item');
    const id = figure?.dataset.id;
    if (!id) return;
    if (button.dataset.action === 'copy') {
      const markdown = `![图片](/media/${id})`;
      try {
        await navigator.clipboard.writeText(markdown);
        toast(`已复制：${markdown}`, 'ok');
      } catch {
        toast(markdown, 'info');
      }
      return;
    }
    if (button.dataset.action === 'delete') {
      if (!(await confirmAction('删除这张图片？文章中引用它的地方会变成破图。', '删除'))) return;
      try {
        await api.del(`/api/admin/media/${id}`);
        toast('已删除', 'ok');
        await render(container, ctx);
      } catch (error) {
        toast(error.message, 'error');
      }
    }
  });

  // 图片右下角显示尺寸信息（可选增强，不阻塞渲染）。
  list.items.forEach((item) => {
    const figure = container.querySelector(`.media-item[data-id="${item.id}"]`);
    if (!figure) return;
    figure.title = `${item.filename}\n${item.width || '?'}×${item.height || '?'} · ${fmtBytes(item.size)} · ${fmtDate(item.created_at)}`;
  });
}
