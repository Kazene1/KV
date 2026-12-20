/** 登录 / 首次初始化。 */
import { api } from '../api.js';
import { $, esc, toast } from '../ui.js';

export function render(container, { setupRequired, onDone, blogHost }) {
  const isSetup = Boolean(setupRequired);
  container.innerHTML = `
    <div class="auth">
      <form class="auth__card" id="auth-form">
        <div class="auth__brand">
          <span class="brand__mark">KV</span>
          <div>
            <div class="auth__title">${isSetup ? '初始化管理员' : '登录管理后台'}</div>
            <p class="auth__hint">${
              isSetup
                ? '输入安装脚本输出的一次性授权码，然后设置管理员账号。'
                : blogHost
                  ? `站点：${esc(blogHost)}`
                  : '输入管理员账号继续。'
            }</p>
          </div>
        </div>
        ${
          isSetup
            ? `<div class="field">
                 <label for="setup-token">安装授权码</label>
                 <input id="setup-token" name="setup_token" inputmode="numeric" autocomplete="one-time-code" required>
                 <p class="field__hint">8 位数字，安装完成后只显示一次；也可在服务器 config.json 里查看。</p>
               </div>`
            : ''
        }
        <div class="field">
          <label for="username">用户名</label>
          <input id="username" name="username" autocomplete="username" required autofocus>
        </div>
        <div class="field">
          <label for="password">密码</label>
          <input id="password" name="password" type="password" autocomplete="${isSetup ? 'new-password' : 'current-password'}" required>
          ${isSetup ? '<p class="field__hint">至少 8 位，建议使用密码管理器生成的随机密码。</p>' : ''}
        </div>
        <div id="auth-error" hidden class="error-box"></div>
        <button class="btn btn--block" type="submit" id="auth-submit">${isSetup ? '创建管理员并登录' : '登录'}</button>
      </form>
    </div>`;

  const form = $('#auth-form', container);
  const errorBox = $('#auth-error', container);
  const submit = $('#auth-submit', container);

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    errorBox.hidden = true;
    submit.disabled = true;
    const data = new FormData(form);
    try {
      const path = isSetup ? '/api/admin/setup' : '/api/admin/login';
      const payload = isSetup
        ? {
            setup_token: String(data.get('setup_token') || '').trim(),
            username: String(data.get('username') || '').trim(),
            password: String(data.get('password') || ''),
          }
        : {
            username: String(data.get('username') || '').trim(),
            password: String(data.get('password') || ''),
          };
      const result = await api.post(path, payload);
      toast(isSetup ? '管理员已创建' : '登录成功', 'ok');
      onDone(result.user);
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
    } finally {
      submit.disabled = false;
    }
  });
}
