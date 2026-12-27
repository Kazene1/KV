import { useFeedback } from './Feedback.jsx';
import { useState } from 'react';
import { api } from '../../backend/app/static/admin/assets/js/api.js';

export function Auth({ status, onDone }) {
  const { toast } = useFeedback();
  const setup = Boolean(status.setup_required);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    const data = new FormData(event.currentTarget);
    const payload = { username: data.get('username').trim(), password: data.get('password') };
    if (setup) payload.setup_token = data.get('setup_token').trim();
    setError('');
    setBusy(true);
    try {
      const { user } = await api.post(setup ? '/api/admin/setup' : '/api/admin/login', payload);
      toast(setup ? '管理员已创建' : '登录成功', 'ok');
      onDone(user);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="auth">
    <form className="auth__card" id="auth-form" onSubmit={submit}>
      <div className="auth__brand">
        <span className="brand__mark">KV</span>
        <div>
          <div className="auth__title">{setup ? '初始化管理员' : '登录管理后台'}</div>
          <p className="auth__hint">{setup ? '输入安装脚本输出的一次性授权码，然后设置管理员账号。' : status.blog_host ? `站点：${status.blog_host}` : '输入管理员账号继续。'}</p>
        </div>
      </div>
      {setup && <div className="field">
        <label htmlFor="setup-token">安装授权码</label>
        <input id="setup-token" name="setup_token" inputMode="numeric" autoComplete="one-time-code" required />
        <p className="field__hint">8 位数字，也可在服务器使用 kv setup-token 查看。</p>
      </div>}
      <div className="field">
        <label htmlFor="username">用户名</label>
        <input id="username" name="username" autoComplete="username" required autoFocus />
      </div>
      <div className="field">
        <label htmlFor="password">密码</label>
        <input id="password" name="password" type="password" autoComplete={setup ? 'new-password' : 'current-password'} required minLength={setup ? 8 : undefined} />
        {setup && <p className="field__hint">至少 8 位，建议使用密码管理器生成的随机密码。</p>}
      </div>
      {error && <div id="auth-error" role="alert" className="error-box">{error}</div>}
      <button className="btn btn--block" type="submit" id="auth-submit" disabled={busy}>{setup ? '创建管理员并登录' : '登录'}</button>
    </form>
  </div>;
}
