import { useFeedback } from './Feedback.jsx';
import { useState } from 'react';
import { api, Field, PageHead, ResourceStatus, useResource } from './shared.jsx';

const SCHEMES = [['inherit', '沿用默认配置'], ['https', 'HTTPS（推荐）'], ['http', 'HTTP（不加密）']];
const MODES = [['auto', '自动公共证书 · Full (strict) 或直连'], ['internal', 'Caddy 内部证书 · Full'], ['off', 'HTTP 回源 · Off 或 Flexible']];
const ORIGINS = [['inherit', '沿用默认配置'], ...MODES, ['origin', '自备源站证书 · Cloudflare Origin CA 或第三方 CDN']];

function Select({ name, label, options, value }) {
  return <Field name={name} label={label}><select id={name} name={name} defaultValue={value}>
    {options.map(([key, title]) => <option value={key} key={key}>{title}</option>)}
  </select></Field>;
}
function Section({ title, description, children }) {
  return <section className="form-section"><header><h3>{title}</h3><p>{description}</p></header>{children}</section>;
}
function DomainFields({ role, site }) {
  const title = role === 'admin' ? '后台' : '博客';
  return <Section title={`${title}域名`} description={role === 'admin' ? '留空时共用博客域名的 /admin/。' : '此域名由 Caddy 提供 Hugo 静态站点。'}>
    <div className="form-grid">
      <Field name={`${role}_host`} label={`${title}域名`} defaultValue={site[`${role}_host`]} placeholder={`${role}.example.com`} />
      <Select name={`${role}_public_scheme`} label={`${title}公开访问协议`} value={site[`${role}_public_scheme`]} options={SCHEMES} />
      <Select name={`${role}_origin_tls`} label={`${title}回源 TLS`} value={site[`${role}_origin_tls`]} options={ORIGINS} />
      <Field name={`${role}_origin_port`} label={`${title}回源端口（0 = 默认）`} type="number" min={0} max={65535} defaultValue={site[`${role}_origin_port`]} />
    </div>
  </Section>;
}
export function Domains() {
  const { toast, modal } = useFeedback();
  const { data: site, error } = useResource(() => api.get('/api/admin/site'), 'site');
  const [busy, setBusy] = useState(false);
  if (!site) return <ResourceStatus error={error} />;
  async function action(fn) {
    if (busy) return;
    setBusy(true);
    try { await fn(); } catch (err) { toast(err.message, 'error'); } finally { setBusy(false); }
  }
  function save(event) {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    const separate = Boolean(data.admin_host.trim());
    action(async () => {
      const { apply } = await api.put('/api/admin/site', {
        ...data, https: data.https === 'on', blog_origin_port: Number(data.blog_origin_port),
        admin_origin_port: separate ? Number(data.admin_origin_port) : 0,
        admin_public_scheme: separate ? data.admin_public_scheme : 'inherit',
        admin_origin_tls: separate ? data.admin_origin_tls : 'inherit',
      });
      toast(apply.ok ? '域名配置已应用' : `应用失败，已保留原配置：${apply.message || '未知原因'}`, apply.ok ? 'ok' : 'error');
    });
  }
  return <><PageHead title="域名与访问" description="管理博客、后台域名与 HTTPS 回源。" />
    <form className="card" id="domain-form" autoComplete="off" onSubmit={save}>
      <DomainFields role="blog" site={site} /><DomainFields role="admin" site={site} />
      <Section title="CDN 回源与兼容默认值" description="KV 只配置本机 Caddy。CDN 回源端口、Host/SNI 与 TLS 策略应在对应控制台设置。">
        <p className="field__hint">Off：HTTP 访问和回源；Flexible：HTTPS 访问、HTTP 回源；Full：HTTPS 访问和回源；Full (strict)：回源证书还须被 CDN 信任。后台登录推荐 Full (strict)。</p>
        <div className="form-grid"><Select name="tls_mode" label="默认源站证书方式" value={site.tls_mode} options={MODES} />
          <Field name="email" label="证书通知邮箱" type="email" defaultValue={site.email} /></div>
        <label className="checkbox mt-2"><input type="checkbox" name="https" defaultChecked={site.https} />沿用默认时使用 HTTPS</label>
      </Section>
      <div className="toolbar mt-4"><button className="btn" type="submit" disabled={busy}>保存并应用</button>
        <button className="btn btn--ghost" type="button" disabled={busy} onClick={() => action(async () => {
          const result = await api.post('/api/admin/site/apply', {});
          toast(result.ok ? 'Caddy 配置已重新应用' : result.message, result.ok ? 'ok' : 'error');
        })}>仅重新应用 Caddy 配置</button>
        <button className="btn btn--ghost" type="button" disabled={busy} onClick={() => action(async () => {
          const { text } = await api.get('/api/admin/site/caddyfile');
          await modal({ title: '生成的 Caddyfile', body: <pre className="pre">{text}</pre> });
        })}>查看生成的 Caddyfile</button></div>
      <p className="card__note">保存后由 kv-site-apply 生成配置并重载 Caddy。改域名前请先把 DNS 指过来。</p>
      <p className="small muted mt-3">当前应用端口 <span className="mono">127.0.0.1:{site.app_port}</span> · 静态产物 <span className="mono">{site.public_dir}</span></p>
    </form></>;
}
