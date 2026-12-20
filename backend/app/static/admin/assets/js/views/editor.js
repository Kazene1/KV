/** 文章编辑器：Markdown 源码 + 元信息侧栏（不做实时预览，预览请打开站点）。 */
import { api } from '../api.js';
import { confirmAction, esc, modal, toast } from '../ui.js';

const EMPTY = {
  id: 0,
  kind: 'post',
  title: '',
  slug: '',
  summary: '',
  content: '',
  category: '',
  status: 'draft',
  tags: [],
  cover_media_id: null,
  pinned: false,
};

function insertText(textarea, before, after = '', placeholder = '') {
  const start = textarea.selectionStart;
  const end = textarea.selectionEnd;
  const selected = textarea.value.slice(start, end) || placeholder;
  const next = `${textarea.value.slice(0, start)}${before}${selected}${after}${textarea.value.slice(end)}`;
  textarea.value = next;
  textarea.focus();
  const cursor = start + before.length;
  textarea.setSelectionRange(cursor, cursor + selected.length);
  textarea.dispatchEvent(new Event('input'));
}

async function pickMedia() {
  const list = await api.get('/api/admin/media?page_size=24');
  const body = list.items.length
    ? `<div class="media-grid">${list.items
        .map(
          (item) => `<button type="button" class="media-item" data-value="${item.id}" title="${esc(item.filename)}">
            <img src="${esc(item.thumb_url)}" alt="${esc(item.filename)}" loading="lazy">
          </button>`
        )
        .join('')}</div>`
    : '<p class="empty">媒体库还是空的，先到「媒体库」上传图片。</p>';
  return modal({
    title: '选择封面',
    body,
    actions: [{ label: '取消', value: null, variant: 'ghost' }],
  });
}

function toolbarHtml() {
  const buttons = [
    ['bold', '加粗'],
    ['italic', '斜体'],
    ['heading', '标题'],
    ['quote', '引用'],
    ['ul', '列表'],
    ['code', '代码'],
    ['link', '链接'],
    ['image', '图片'],
    ['table', '表格'],
  ];
  return `<div class="md-toolbar">${buttons
    .map(([action, label]) => `<button type="button" data-md="${action}">${label}</button>`)
    .join('')}</div>`;
}

export async function render(container, ctx) {
  const id = Number(ctx.params[1] || 0);
  const post = id ? await api.get(`/api/admin/posts/${id}`) : { ...EMPTY };
  const isExisting = Boolean(post.id);

  container.innerHTML = `
    <div class="page-head">
      <h2>${isExisting ? '编辑内容' : '新建内容'}</h2>
      <div class="page-head__actions">
        ${
          isExisting && post.status === 'published'
            ? `<a class="btn btn--ghost" href="${esc(ctx.siteUrl)}/posts/${esc(post.slug)}/" target="_blank" rel="noopener">查看线上页面</a>`
            : ''
        }
        ${isExisting ? '<button class="btn btn--ghost" data-action="delete" type="button">删除</button>' : ''}
        <button class="btn btn--ghost" data-action="save" type="button">保存${post.status === 'published' ? '并重建' : ''}</button>
        <button class="btn" data-action="publish" type="button">${post.status === 'published' ? '保存修改' : '保存并发布'}</button>
      </div>
    </div>

    <form class="editor" id="editor-form" autocomplete="off">
      <div class="editor__main card">
        <input class="editor__title" name="title" placeholder="标题" value="${esc(post.title)}" maxlength="200" required>
        ${toolbarHtml()}
        <textarea name="content" spellcheck="false" placeholder="用 Markdown 写作，图片可以直接从媒体库插入。">${esc(post.content)}</textarea>
        <div class="editor__status">
          <span id="word-count"></span>
          <span>Markdown · 由 Hugo 渲染</span>
        </div>
      </div>

      <aside class="card">
        <div class="field">
          <label for="kind">类型</label>
          <select id="kind" name="kind">
            <option value="post" ${post.kind === 'post' ? 'selected' : ''}>文章（出现在首页列表）</option>
            <option value="page" ${post.kind === 'page' ? 'selected' : ''}>独立页面（如关于、友链）</option>
          </select>
        </div>
        <div class="field">
          <label for="status">状态</label>
          <select id="status" name="status">
            <option value="draft" ${post.status === 'draft' ? 'selected' : ''}>草稿</option>
            <option value="published" ${post.status === 'published' ? 'selected' : ''}>已发布</option>
          </select>
        </div>
        <div class="field">
          <label for="slug">固定链接（slug）</label>
          <input id="slug" name="slug" value="${esc(post.slug)}" placeholder="留空则按标题生成">
          <p class="field__hint">支持中文；只允许小写字母、数字、中文与连字符。</p>
        </div>
        <div class="field">
          <label for="category">分类</label>
          <input id="category" name="category" value="${esc(post.category)}" placeholder="例如：随笔">
        </div>
        <div class="field">
          <label for="tags">标签</label>
          <input id="tags" name="tags" value="${esc(post.tags.join(', '))}" placeholder="用英文逗号分隔">
        </div>
        <div class="field">
          <label for="summary">摘要</label>
          <textarea id="summary" name="summary" rows="3" maxlength="300" placeholder="列表页和搜索结果里显示的简介">${esc(post.summary)}</textarea>
        </div>
        <div class="field">
          <label for="cover_media_id">封面图</label>
          <div class="toolbar" style="margin-bottom:.3rem">
            <input id="cover_media_id" name="cover_media_id" type="number" min="0" value="${post.cover_media_id || 0}" style="width:7rem">
            <button class="btn btn--ghost btn--small" type="button" data-action="pick-cover">从媒体库选择</button>
          </div>
          <p class="field__hint" id="cover-label">0 表示不使用封面。</p>
        </div>
        <label class="checkbox">
          <input type="checkbox" name="pinned" ${post.pinned ? 'checked' : ''}>
          置顶到首页
        </label>
      </aside>
    </form>`;

  const form = container.querySelector('#editor-form');
  const textarea = form.querySelector('textarea[name="content"]');
  const wordCount = container.querySelector('#word-count');

  const updateCount = () => {
    const text = textarea.value;
    const words = (text.match(/[\u4e00-\u9fff]/g) || []).length +
      text.split(/\s+/).filter((part) => /[A-Za-z0-9]/.test(part)).length;
    wordCount.textContent = `${words} 字 · ${text.length} 字符`;
  };
  textarea.addEventListener('input', updateCount);
  updateCount();

  container.querySelector('.md-toolbar').addEventListener('click', (event) => {
    const button = event.target.closest('button[data-md]');
    if (!button) return;
    const action = button.dataset.md;
    const map = {
      bold: ['**', '**', '粗体'],
      italic: ['*', '*', '斜体'],
      heading: ['## ', '', '小标题'],
      quote: ['> ', '', '引用'],
      ul: ['- ', '', '列表项'],
      code: ['```\n', '\n```', 'code'],
      link: ['[', '](https://)', '链接文字'],
      image: ['![', '](/media/1)', '图片描述'],
      table: ['\n| 列 1 | 列 2 |\n| --- | --- |\n| a | b |\n', '', ''],
    };
    const [before, after, placeholder] = map[action];
    insertText(textarea, before, after, placeholder);
  });

  container.addEventListener('click', async (event) => {
    const button = event.target.closest('button[data-action]');
    if (!button) return;
    const action = button.dataset.action;
    if (action === 'pick-cover') {
      const mediaId = await pickMedia();
      if (mediaId) {
        container.querySelector('[name="cover_media_id"]').value = mediaId;
        container.querySelector('#cover-label').textContent = `已选择 媒体 #${mediaId}`;
      }
      return;
    }
    if (action === 'delete') {
      if (!(await confirmAction('删除这篇内容？无法撤销。', '删除'))) return;
      await api.del(`/api/admin/posts/${post.id}`);
      toast('已删除', 'ok');
      ctx.navigate('#/posts');
      return;
    }
    if (action === 'save' || action === 'publish') {
      await submit(action === 'publish');
    }
  });

  async function submit(publish) {
    const data = new FormData(form);
    const tags = String(data.get('tags') || '')
      .split(',')
      .map((tag) => tag.trim())
      .filter(Boolean);
    const payload = {
      kind: String(data.get('kind')),
      title: String(data.get('title') || '').trim(),
      slug: String(data.get('slug') || '').trim(),
      summary: String(data.get('summary') || '').trim(),
      content: String(data.get('content') || ''),
      category: String(data.get('category') || '').trim(),
      status: publish ? 'published' : String(data.get('status')),
      tags,
      cover_media_id: Number(data.get('cover_media_id')) || 0,
      pinned: data.get('pinned') === 'on',
    };
    if (!payload.title) {
      toast('标题不能为空', 'error');
      return;
    }
    const buttons = container.querySelectorAll('button[data-action]');
    buttons.forEach((button) => {
      button.disabled = true;
    });
    try {
      const saved = isExisting
        ? await api.put(`/api/admin/posts/${post.id}`, payload)
        : await api.post('/api/admin/posts', payload);
      toast(saved.status === 'published' ? '已保存，正在重建站点' : '已保存草稿', 'ok');
      if (saved.status === 'published') {
        ctx.navigate(`#/editor/${saved.id}`);
      } else if (!isExisting) {
        ctx.navigate(`#/editor/${saved.id}`);
      } else {
        form.querySelector('#status').value = saved.status;
      }
    } catch (error) {
      toast(error.message, 'error');
    } finally {
      buttons.forEach((button) => {
        button.disabled = false;
      });
    }
  }
}
