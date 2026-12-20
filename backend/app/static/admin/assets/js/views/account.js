/** 账号安全：改密、会话、管理员列表、登录记录。 */
import { api } from '../api.js';
import { confirmAction, delegate, esc, fmtDate, pageHead, toast } from '../ui.js';

export async function render(container, ctx) {
  const [me, accounts, history] = await Promise.all([
    api.get('/api/admin/me'),
    api.get('/api/admin/accounts'),
    api.get('/api/admin/login-history?limit=20'),
  ]);

  container.innerHTML = `
    ${pageHead('账号与安全', '')}
    <div class="split">
      <div class="card">
        <div class="card__head"><h3>修改密码</h3></div>
        <form id="password-form">
          <div class="field"><label for="old">当前密码</label>
            <input id="old" name="old_password" type="password" autocomplete="current-password" required></div>
          <div class="field"><label for="new">新密码</label>
            <input id="new" name="new_password" type="password" autocomplete="new-password" minlength="8" required>
            <p class="field__hint">至少 8 位。修改后其他设备的会话会被注销。</p></div>
          <button class="btn" type="submit">保存新密码</button>
        </form>
      </div>

      <div class="card">
        <div class="card__head"><h3>当前会话</h3></div>
        <ul class="kv-list">
          ${me.sessions
            .map(
              (session) => `<li>
                <span class="mono small">${esc((session.ua || '未知设备').slice(0, 48))}</span>
                <span class="muted">${fmtDate(session.created_at)}</span>
                <button class="btn btn--ghost btn--small" data-revoke="${esc(session.token_hash)}">注销</button>
              </li>`
            )
            .join('')}
        </ul>
        <p class="card__note">会话关联的是令牌哈希，无法从列表反推出登录令牌。</p>
      </div>
    </div>

    <div class="card mt-4">
      <div class="card__head"><h3>管理员账号</h3></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>用户名</th><th>状态</th><th>最近登录</th><th>创建时间</th><th></th></tr></thead>
          <tbody>
            ${accounts.items
              .map(
                (user) => `<tr data-user="${user.id}" data-username="${esc(user.username)}">
                  <td>${esc(user.username)}${user.id === me.user.id ? ' <span class="badge badge--info">当前</span>' : ''}</td>
                  <td>${user.disabled ? '<span class="badge">已停用</span>' : '<span class="badge badge--ok">可用</span>'}</td>
                  <td class="small muted">${user.last_login_at ? fmtDate(user.last_login_at) : '—'}</td>
                  <td class="small muted">${fmtDate(user.created_at)}</td>
                  <td>
                    <div class="row-actions">
                      <button class="btn btn--ghost btn--small" data-action="reset">重置密码</button>
                      ${
                        user.id === me.user.id
                          ? ''
                          : `<button class="btn btn--ghost btn--small" data-action="toggle">${user.disabled ? '启用' : '停用'}</button>
                             <button class="btn btn--ghost btn--small" data-action="delete">删除</button>`
                      }
                    </div>
                  </td>
                </tr>`
              )
              .join('')}
          </tbody>
        </table>
      </div>
      <form class="toolbar mt-4 account-create" id="create-user">
        <div class="field">
          <label for="create-username">新管理员用户名</label>
          <input id="create-username" name="username" autocomplete="off" required minlength="1" maxlength="32">
        </div>
        <div class="field">
          <label for="create-password">初始密码（至少 8 位）</label>
          <input id="create-password" name="password" type="password" autocomplete="new-password" minlength="8" required>
        </div>
        <button class="btn" type="submit">添加管理员</button>
      </form>
    </div>

    <div class="card mt-4">
      <div class="card__head"><h3>登录记录</h3></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>时间</th><th>用户名</th><th>IP</th><th>结果</th></tr></thead>
          <tbody>
            ${history.items
              .map(
                (item) => `<tr>
                  <td class="small muted nowrap">${fmtDate(item.ts)}</td>
                  <td>${esc(item.username || '—')}</td>
                  <td class="mono small">${esc(item.ip || '—')}</td>
                  <td>${
                    item.ok
                      ? '<span class="badge badge--ok">成功</span>'
                      : `<span class="badge badge--danger">失败</span> <span class="small muted">${esc(item.reason)}</span>`
                  }</td>
                </tr>`
              )
              .join('') || '<tr><td colspan="4"><p class="empty">暂无记录</p></td></tr>'}
          </tbody>
        </table>
      </div>
    </div>`;

  container.querySelector('#password-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const data = new FormData(event.target);
    try {
      await api.post('/api/admin/password', {
        old_password: data.get('old_password'),
        new_password: data.get('new_password'),
      });
      toast('密码已更新，其他会话已注销', 'ok');
      event.target.reset();
    } catch (error) {
      toast(error.message, 'error');
    }
  });

  delegate(container, 'button[data-revoke]', 'click', async (event, button) => {
    if (!(await confirmAction('注销这个会话？', '注销'))) return;
    try {
      await api.del(`/api/admin/sessions/${encodeURIComponent(button.dataset.revoke)}`);
      toast('已注销', 'ok');
      await render(container, ctx);
    } catch (error) {
      toast(error.message, 'error');
    }
  });

  container.querySelector('#create-user').addEventListener('submit', async (event) => {
    event.preventDefault();
    const data = new FormData(event.target);
    try {
      await api.post('/api/admin/accounts', {
        username: String(data.get('username') || '').trim(),
        password: String(data.get('password') || ''),
      });
      toast('管理员已添加', 'ok');
      await render(container, ctx);
    } catch (error) {
      toast(error.message, 'error');
    }
  });

  delegate(container, 'button[data-action]', 'click', async (event, button) => {
    const row = button.closest('tr[data-user]');
    if (!row) return;
    const id = row.dataset.user;
    const username = row.dataset.username;
    const action = button.dataset.action;
    try {
      if (action === 'toggle') {
        const disabled = button.textContent.trim() === '停用';
        await api.post(`/api/admin/accounts/${id}/disabled`, { disabled });
        toast(disabled ? '已停用该账号' : '已启用该账号', 'ok');
      } else if (action === 'delete') {
        if (!(await confirmAction(`删除管理员 ${username}？`, '删除'))) return;
        await api.del(`/api/admin/accounts/${id}`);
        toast('已删除', 'ok');
      } else if (action === 'reset') {
        const input = window.prompt(`为 ${username} 设置新密码（至少 8 位）：`);
        if (!input) return;
        await api.post(`/api/admin/accounts/${id}/password`, { password: input });
        toast('密码已重置，该账号的会话已注销', 'ok');
      }
      await render(container, ctx);
    } catch (error) {
      toast(error.message, 'error');
    }
  });
}
