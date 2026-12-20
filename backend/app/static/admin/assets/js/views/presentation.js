/** Public-facing announcement and ordered blogroll. */
import { api } from '../api.js';
import { busy, esc, pageHead, toast } from '../ui.js';

const MAX_LINKS = 50;
const blankLink = { name: '', url: '', description: '', enabled: true };

function linkRow(link) {
  return `<div class="friend-editor" data-friend>
    <div class="form-grid">
      <label class="field">网站名称<input name="friend_name" maxlength="80" required value="${esc(link.name)}"></label>
      <label class="field">链接<input name="friend_url" type="url" maxlength="500" required value="${esc(link.url)}"></label>
      <label class="field field--wide">简介<input name="friend_description" maxlength="200" value="${esc(link.description)}"></label>
    </div>
    <div class="toolbar friend-actions">
      <label class="checkbox"><input type="checkbox" name="friend_enabled" ${link.enabled ? 'checked' : ''}>公开显示</label>
      <button type="button" class="btn btn--ghost btn--small" data-action="up">上移</button>
      <button type="button" class="btn btn--ghost btn--small" data-action="down">下移</button>
      <button type="button" class="btn btn--quiet btn--small" data-action="remove">移除</button>
    </div>
  </div>`;
}

export async function render(container) {
  const { values } = await api.get('/api/admin/settings');
  container.innerHTML = `
    ${pageHead('公告与友链', '', '保存后重新构建，内容会出现在 Chirpy 博客，不需要编辑主题文件。')}
    <form class="card" id="presentation-form">
      <section class="form-section">
        <header><h3>首页公告</h3><p>显示在博客首页的文章列表上方。留空隐藏，仅支持纯文字。</p></header>
        <label class="field">公告内容<textarea name="announcement" maxlength="500">${esc(values.announcement)}</textarea></label>
      </section>
      <section class="form-section">
        <header><h3>友链</h3><p>前台按这里的顺序显示；有公开友链时，侧栏自动出现友链入口。</p></header>
        <p class="muted" id="no-friend-links" hidden>还没有添加友链。</p>
        <div id="friend-links">${values.friend_links.map(linkRow).join('')}</div>
        <button type="button" class="btn btn--ghost mt-3" id="add-friend">添加友链</button>
      </section>
      <button class="btn mt-4" type="submit">保存并重新构建</button>
    </form>`;

  const form = container.querySelector('#presentation-form');
  const list = form.querySelector('#friend-links');
  const empty = form.querySelector('#no-friend-links');
  const add = form.querySelector('#add-friend');
  const refresh = () => {
    empty.hidden = list.children.length > 0;
    add.disabled = list.children.length >= MAX_LINKS;
    Array.from(list.children).forEach((row, index) => {
      row.querySelector('[data-action="up"]').disabled = index === 0;
      row.querySelector('[data-action="down"]').disabled = index === list.children.length - 1;
    });
  };
  refresh();
  add.addEventListener('click', () => {
    list.insertAdjacentHTML('beforeend', linkRow(blankLink));
    list.lastElementChild.querySelector('input').focus();
    refresh();
  });
  list.addEventListener('click', (event) => {
    const button = event.target.closest('[data-action]');
    if (!button) return;
    const row = button.closest('[data-friend]');
    if (button.dataset.action === 'remove') row.remove();
    if (button.dataset.action === 'up' && row.previousElementSibling) list.insertBefore(row, row.previousElementSibling);
    if (button.dataset.action === 'down' && row.nextElementSibling) list.insertBefore(row.nextElementSibling, row);
    refresh();
  });
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const links = Array.from(list.children).map((row) => ({
      name: row.querySelector('[name="friend_name"]').value,
      url: row.querySelector('[name="friend_url"]').value,
      description: row.querySelector('[name="friend_description"]').value,
      enabled: row.querySelector('[name="friend_enabled"]').checked,
    }));
    return busy(form.querySelector('[type="submit"]'), async () => {
      try {
        await api.put('/api/admin/settings', { values: { announcement: form.elements.announcement.value, friend_links: links } });
        toast('已保存，站点正在后台重建', 'ok');
      } catch (error) {
        toast(error.message, 'error');
      }
    });
  });
}
