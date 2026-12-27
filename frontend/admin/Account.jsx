import { useFeedback } from './Feedback.jsx';
import { useState } from 'react';
import { api, Field, fmtDate, PageHead, ResourceStatus, useResource } from './shared.jsx';

export function Account() {
  const { toast, confirmAction } = useFeedback();
  const [busy, setBusy] = useState(false);
  const { data, error, refresh } = useResource(async () => Promise.all([
    api.get('/api/admin/me'), api.get('/api/admin/accounts'), api.get('/api/admin/login-history?limit=20'),
  ]), 'accounts');
  if (!data) return <ResourceStatus error={error} />;
  const [me, accounts, history] = data;
  function run(fn) {
    if (busy) return;
    setBusy(true);
    return Promise.resolve().then(fn).catch((err) => toast(err.message, 'error')).finally(() => setBusy(false));
  }
  function submit(event, path, message) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = Object.fromEntries(new FormData(form));
    if (fields.username) fields.username = fields.username.trim();
    run(async () => { await api.post(path, fields); form.reset(); toast(message, 'ok'); refresh(); });
  }
  function change(user, action) {
    run(async () => {
      const endpoint = `/api/admin/accounts/${user.id}`;
      if (action === 'delete') {
        if (!await confirmAction(`删除管理员 ${user.username}？`, '删除')) return;
        await api.del(endpoint);
        toast('已删除', 'ok');
      } else if (action === 'reset') {
        const password = window.prompt(`为 ${user.username} 设置新密码（至少 8 位）：`);
        if (!password) return;
        await api.post(`${endpoint}/password`, { password });
        toast('密码已重置，该账号的会话已注销', 'ok');
      } else {
        await api.post(`${endpoint}/disabled`, { disabled: !user.disabled });
        toast(user.disabled ? '已启用该账号' : '已停用该账号', 'ok');
      }
      refresh();
    });
  }
  return <><PageHead title="账号与安全" />
    <div className="split"><div className="card"><div className="card__head"><h3>修改密码</h3></div>
      <form id="password-form" onSubmit={(e) => submit(e, '/api/admin/password', '密码已更新，其他会话已注销')}>
        <Field name="old_password" label="当前密码" type="password" autoComplete="current-password" required />
        <Field name="new_password" label="新密码" type="password" autoComplete="new-password" minLength={8} required hint="至少 8 位。修改后其他设备的会话会被注销。" />
        <button className="btn" type="submit" disabled={busy}>保存新密码</button>
      </form></div>
      <div className="card"><div className="card__head"><h3>当前会话</h3></div><ul className="kv-list">
        {me.sessions.map((session) => <li key={session.token_hash}><span className="mono small">{(session.ua || '未知设备').slice(0, 48)}</span><span className="muted">{fmtDate(session.created_at)}</span>
          <button className="btn btn--ghost btn--small" disabled={busy} onClick={() => run(async () => {
            if (!await confirmAction('注销这个会话？', '注销')) return;
            await api.del(`/api/admin/sessions/${encodeURIComponent(session.token_hash)}`); toast('已注销', 'ok'); refresh();
          })}>注销</button></li>)}
      </ul></div></div>
    <div className="card mt-4"><div className="card__head"><h3>管理员账号</h3></div><div className="table-wrap"><table>
      <thead><tr><th>用户名</th><th>状态</th><th>最近登录</th><th>创建时间</th><th>操作</th></tr></thead><tbody>
      {accounts.items.map((user) => <tr key={user.id}><td>{user.username} {user.id === me.user.id && <span className="badge badge--info">当前</span>}</td>
        <td><span className={user.disabled ? 'badge' : 'badge badge--ok'}>{user.disabled ? '已停用' : '可用'}</span></td>
        <td className="small muted">{fmtDate(user.last_login_at)}</td><td className="small muted">{fmtDate(user.created_at)}</td><td><div className="row-actions">
          {(user.id === me.user.id ? [['reset', '重置密码']] : [['reset', '重置密码'], ['toggle', user.disabled ? '启用' : '停用'], ['delete', '删除']]).map(([action, label]) =>
            <button type="button" className="btn btn--ghost btn--small" key={action} disabled={busy} onClick={() => change(user, action)}>{label}</button>)}
        </div></td></tr>)}
      </tbody></table></div>
      <form className="toolbar mt-4 account-create" id="create-user" onSubmit={(e) => submit(e, '/api/admin/accounts', '管理员已添加')}>
        <Field name="username" label="新管理员用户名" autoComplete="off" required maxLength={32} />
        <Field name="password" label="初始密码（至少 8 位）" type="password" autoComplete="new-password" minLength={8} required />
        <button className="btn" type="submit" disabled={busy}>添加管理员</button>
      </form></div>
    <div className="card mt-4"><div className="card__head"><h3>登录记录</h3></div><div className="table-wrap"><table>
      <thead><tr><th>时间</th><th>用户名</th><th>IP</th><th>结果</th></tr></thead><tbody>
      {history.items.map((item, i) => <tr key={`${item.ts}-${i}`}><td className="small muted nowrap">{fmtDate(item.ts)}</td><td>{item.username || '—'}</td><td className="mono small">{item.ip || '—'}</td>
        <td><span className={item.ok ? 'badge badge--ok' : 'badge badge--danger'}>{item.ok ? '成功' : '失败'}</span> {!item.ok && <span className="small muted">{item.reason}</span>}</td></tr>)}
      {!history.items.length && <tr><td colSpan={4}><p className="empty">暂无记录</p></td></tr>}
      </tbody></table></div></div>
  </>;
}
