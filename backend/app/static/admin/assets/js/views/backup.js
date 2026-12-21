/** 备份：内容 JSON、数据库快照、导入。 */
import { api, download } from '../api.js';
import { confirmAction, pageHead, toast } from '../ui.js';

export async function render(container) {
  container.innerHTML = `
    ${pageHead('备份与恢复', '')}
    <div class="split">
      <div class="card">
        <div class="card__head"><h3>导出</h3></div>
        <p class="small muted">JSON 备份包含设置、文章/页面、标签与评论，不含图片二进制和账号。
          恢复后请重新设置密码。</p>
        <div class="toolbar mt-3">
          <button class="btn" data-action="export">下载 JSON 备份</button>
          <button class="btn btn--ghost" data-action="snapshot">下载数据库快照</button>
          <button class="btn btn--ghost" data-action="previous">下载最近的替换前快照</button>
        </div>
        <p class="card__note">数据库快照是完整 SQLite 文件（含账号哈希），请当作机密文件保管。</p>
      </div>

      <div class="card">
        <div class="card__head"><h3>导入</h3></div>
        <div class="field">
          <label for="import-mode">导入方式</label>
          <select id="import-mode">
            <option value="merge">合并：按 slug 覆盖同名内容，保留其他内容</option>
            <option value="replace">替换：清空现有文章与评论后导入</option>
          </select>
        </div>
        <label class="btn btn--ghost btn--small">
          选择备份文件<input type="file" id="import-file" accept="application/json,.json" hidden>
        </label>
        <p class="field__hint" id="import-name">尚未选择文件</p>
        <div class="toolbar mt-3">
          <button class="btn" data-action="import" disabled>开始导入</button>
        </div>
        <p class="card__note">替换导入前会自动保存一份 SQLite 快照，仅保留最近一份。导入完成后会重建 Hugo 站点。</p>
      </div>
    </div>

    <div class="card mt-4">
      <div class="card__head"><h3>从 blog-l-ui 迁移</h3></div>
      <p class="small muted">如果旧站还在运行，可以在服务器上执行仓库里的
        <span class="mono">python scripts/import-blog-l-ui.py --db /opt/myblog/data/blog.db</span>，
        直接把旧 SQLite 的文章、标签和评论导入当前数据库。</p>
    </div>`;

  const fileInput = container.querySelector('#import-file');
  const importButton = container.querySelector('[data-action="import"]');
  const nameLabel = container.querySelector('#import-name');
  let selected = null;

  fileInput.addEventListener('change', () => {
    selected = fileInput.files[0] || null;
    nameLabel.textContent = selected ? `${selected.name}（${Math.round(selected.size / 1024)} KB）` : '尚未选择文件';
    importButton.disabled = !selected;
  });

  container.addEventListener('click', async (event) => {
    const button = event.target.closest('button[data-action]');
    if (!button) return;
    const action = button.dataset.action;

    if (action === 'export') {
      download('/api/admin/backup/export');
      return;
    }
    if (action === 'snapshot') {
      download('/api/admin/backup/database');
      return;
    }
    if (action === 'previous') {
      download('/api/admin/backup/before-replace');
      return;
    }
    if (action === 'import') {
      if (!selected) return;
      const mode = container.querySelector('#import-mode').value;
      if (
        mode === 'replace' &&
        !(await confirmAction('替换模式会先清空现有文章与评论，确认继续？', '继续导入'))
      ) {
        return;
      }
      const form = new FormData();
      form.append('file', selected, selected.name);
      button.disabled = true;
      try {
        const result = await api.upload(`/api/admin/backup/import?mode=${mode}`, form);
        toast(`导入完成：${result.posts} 篇内容、${result.comments} 条评论`, 'ok');
        await api.post('/api/admin/site/build', {});
        toast('站点已重建', 'ok');
      } catch (error) {
        toast(error.message, 'error');
      } finally {
        button.disabled = false;
      }
    }
  });
}
