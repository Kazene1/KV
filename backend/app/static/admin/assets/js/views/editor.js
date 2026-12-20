/**
 * 文章 / 页面编辑器。
 *
 * 左边写 Markdown，右边是元信息（类型、状态、slug、分类、标签、摘要、封面、置顶）。
 * 不做实时预览：Hugo 的渲染结果以站点为准，保存后点「查看线上页面」即可。
 *
 * 状态约定：
 *   - 表单任何改动 → #view 的 data-dirty=1，离开页面前浏览器会拦一下
 *   - 保存成功 → data-dirty=0
 */
import { api } from '../api.js';
import { busy, confirmAction, esc, modal, toast } from '../ui.js';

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

const TOOLS = [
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

const SNIPPETS = {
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

/** 在光标处插入片段，保留选区，并触发表单的 input 事件（这样脏标记与字数统计会更新）。 */
function insertText(textarea, before, after = '', placeholder = '') {
  const start = textarea.selectionStart;
  const end = textarea.selectionEnd;
  const selected = textarea.value.slice(start, end) || placeholder;
  textarea.value = `${textarea.value.slice(0, start)}${before}${selected}${after}${textarea.value.slice(end)}`;
  textarea.focus();
  const cursor = start + before.length;
  textarea.setSelectionRange(cursor, cursor + selected.length);
  textarea.dispatchEvent(new Event('input', { bubbles: true }));
}

async function pickCover() {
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
  return modal({ title: '选择封面', body, actions: [{ label: '取消', value: null, variant: 'ghost' }] });
}

export async function render(container, ctx) {
  const id = Number(ctx.params[1] || 0);
  const post = id ? await api.get(`/api/admin/posts/${id}`) : { ...EMPTY };
  const isExisting = Boolean(post.id);
  const published = post.status === 'published';

  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>${isExisting ? '编辑内容' : '新建内容'}</h2>
        <p>${published ? '已发布：保存后会自动重建站点。' : '草稿不会出现在前台，发布后才会构建进站点。'}</p>
      </div>
      <div class="page-head__actions">
        ${
          isExisting && published
            ? `<a class="btn btn--ghost" href="${esc(ctx.siteUrl)}/posts/${esc(post.slug)}/" target="_blank" rel="noopener">查看线上页面</a>`
            : ''
        }
        ${isExisting ? '<button class="btn btn--quiet" data-action="delete" type="button">删除</button>' : ''}
        <button class="btn btn--ghost" data-action="save" type="button">${published ? '保存' : '存为草稿'}</button>
        <button class="btn" data-action="publish" type="button">${published ? '保存并重建' : '保存并发布'}</button>
      </div>
    </div>

    <form class="editor" id="editor-form" autocomplete="off">
      <div class="editor__main card">
        <input class="editor__title" name="title" placeholder="标题" value="${esc(post.title)}" maxlength="200" required aria-label="标题">
        <div class="md-toolbar">
          ${TOOLS.map(([action, label]) => `<button type="button" data-md="${action}">${label}</button>`).join('')}
        </div>
        <textarea class="editor__body" name="content" spellcheck="false" placeholder="用 Markdown 写作；⌘/Ctrl + S 保存，Tab 缩进两格。" aria-label="正文">${esc(post.content)}</textarea>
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
          <div class="toolbar">
            <input class="input input--narrow" id="cover_media_id" name="cover_media_id" type="number" min="0" value="${post.cover_media_id || 0}">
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

  const view = container;
  const form = container.querySelector('#editor-form');
  const textarea = form.querySelector('textarea[name="content"]');
  const wordCount = container.querySelector('#word-count');

  const markDirty = () => {
    view.dataset.dirty = '1';
    container.querySelector('.editor__main').classList.add('is-dirty');
  };
  const markClean = () => {
    view.dataset.dirty = '0';
    container.querySelector('.editor__main').classList.remove('is-dirty');
  };

  const updateCount = () => {
    const text = textarea.value;
    const cjk = (text.match(/[\u4e00-\u9fff]/g) || []).length;
    const latin = text.split(/\s+/).filter((part) => /[A-Za-z0-9]/.test(part)).length;
    wordCount.textContent = `${cjk + latin} 字 · ${text.length} 字符`;
  };

  form.addEventListener('input', () => {
    updateCount();
    markDirty();
  });
  updateCount();

  // Tab 在正文里缩进而不是跳走；⌘/Ctrl + S 保存
  textarea.addEventListener('keydown', (event) => {
    if (event.key === 'Tab' && !event.shiftKey) {
      event.preventDefault();
      insertText(textarea, '  ');
    }
  });
  form.addEventListener('keydown', (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
      event.preventDefault();
      submit(published);
    }
  });

  container.querySelector('.md-toolbar').addEventListener('click', (event) => {
    const button = event.target.closest('button[data-md]');
    if (!button) return;
    const [before, after, placeholder] = SNIPPETS[button.dataset.md];
    insertText(textarea, before, after, placeholder);
  });

  container.addEventListener('click', async (event) => {
    const button = event.target.closest('button[data-action]');
    if (!button) return;
    const action = button.dataset.action;

    if (action === 'pick-cover') {
      const mediaId = await pickCover();
      if (mediaId) {
        container.querySelector('[name="cover_media_id"]').value = mediaId;
        container.querySelector('#cover-label').textContent = `已选择媒体 #${mediaId}`;
        markDirty();
      }
      return;
    }

    if (action === 'delete') {
      if (!(await confirmAction('删除这篇内容？无法撤销。', '删除'))) return;
      await busy(button, async () => {
        await api.del(`/api/admin/posts/${post.id}`);
        markClean();
        toast('已删除', 'ok');
        ctx.navigate('#/posts');
      });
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

    const button = container.querySelector(publish ? '[data-action="publish"]' : '[data-action="save"]');
    await busy(button, async () => {
      try {
        const saved = isExisting
          ? await api.put(`/api/admin/posts/${post.id}`, payload)
          : await api.post('/api/admin/posts', payload);
        toast(saved.status === 'published' ? '已保存，正在重建站点' : '已保存草稿', 'ok');
        markClean();
        if (saved.status === 'published' || !isExisting) {
          ctx.navigate(`#/editor/${saved.id}`);
        } else {
          form.querySelector('#status').value = saved.status;
        }
      } catch (error) {
        toast(error.message, 'error');
      }
    });
  }
}
