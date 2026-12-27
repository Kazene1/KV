import { useEffect, useMemo, useRef, useState } from 'react';
import { api, onUnauthorized } from '../../backend/app/static/admin/assets/js/api.js';
import { Account } from './Account.jsx';
import { Domains } from './Domains.jsx';
import { Editor } from './Editor.jsx';
import { Media } from './Media.jsx';
import { Posts } from './Posts.jsx';
import { Auth } from './Auth.jsx';
import { Dashboard } from './Dashboard.jsx';

const routes = {
  dashboard: ['仪表盘', Dashboard], posts: ['文章与页面', Posts], editor: ['编辑内容', Editor],
  media: ['媒体库', Media], settings: ['域名与访问', Domains], account: ['账号与安全', Account],
};
const groups = [['内容', ['dashboard', 'posts', 'media']], ['站点', ['settings']], ['系统', ['account']]];
function routeName(hash) {
  const name = hash.replace(/^#\/?/, '').split('/')[0];
  return Object.hasOwn(routes, name) ? name : 'dashboard';
}
const Icon = ({ name }) => <svg aria-hidden="true"><use href={`#i-${name}`} /></svg>;

export function App() {
  const [status, setStatus] = useState(null);
  const [error, setError] = useState('');
  const [version, setVersion] = useState('');
  const [hash, setHash] = useState(window.location.hash);
  const [revision, setRevision] = useState(0);
  const [drawer, setDrawer] = useState(false);
  const [theme, setTheme] = useState(() => {
    try {
      const saved = window.localStorage.getItem('kv-theme');
      if (saved === 'light' || saved === 'dark') return saved;
    } catch { /* private browsing may deny storage */ }
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  });
  const viewNode = useRef(null);
  const name = routeName(hash);
  const user = status?.user;
  const siteUrl = status?.blog_url || '';
  const context = useMemo(() => ({
    params: hash.replace(/^#\/?/, '').split('/').filter(Boolean), user, siteUrl,
    navigate: (to) => { if (window.location.hash === to) setRevision((n) => n + 1); else window.location.hash = to; },
  }), [hash, user, siteUrl]);

  useEffect(() => {
    let active = true;
    onUnauthorized(() => { if (active) setStatus((prev) => prev && { ...prev, user: null, authenticated: false }); });
    api.get('/api/admin/status').then(
      (result) => { if (active) setStatus(result); },
      (err) => { if (active) setError(err.message); },
    );
    api.get('/api/health').then((result) => { if (active) setVersion(result.version); }).catch(() => {});
    return () => { active = false; onUnauthorized(() => {}); };
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { window.localStorage.setItem('kv-theme', theme); } catch { /* optional */ }
  }, [theme]);
  useEffect(() => {
    const changed = () => { setDrawer(false); setHash(window.location.hash); };
    const leaving = (event) => {
      if (viewNode.current?.querySelector('[data-dirty="1"]')) { event.preventDefault(); event.returnValue = ''; }
    };
    window.addEventListener('hashchange', changed);
    window.addEventListener('beforeunload', leaving);
    return () => { window.removeEventListener('hashchange', changed); window.removeEventListener('beforeunload', leaving); };
  }, []);
  useEffect(() => {
    document.body.classList.toggle('nav-open', drawer);
    if (!drawer) return;
    const outside = (event) => { if (!event.target.closest('#sidebar, #menu-toggle')) setDrawer(false); };
    const escape = (event) => { if (event.key === 'Escape') setDrawer(false); };
    document.addEventListener('click', outside);
    document.addEventListener('keydown', escape);
    return () => {
      document.body.classList.remove('nav-open');
      document.removeEventListener('click', outside);
      document.removeEventListener('keydown', escape);
    };
  }, [drawer]);
  useEffect(() => { if (user) viewNode.current?.focus({ preventScroll: true }); }, [hash, revision, user]);

  if (error) return <div id="boot" className="boot"><div className="card"><div className="error-box" role="alert">无法连接后端：{error}</div></div></div>;
  if (!status) return <div id="boot" className="boot" role="status"><p>正在加载…</p></div>;
  if (!user) return <Auth status={status} onDone={(next) => setStatus({ ...status, user: next, authenticated: true, setup_required: false })} />;

  const pageKey = `${hash}:${revision}`;
  const [title, View] = routes[name];
  const themeLabel = theme === 'dark' ? '切换到浅色模式' : '切换到深色模式';
  async function logout() {
    try { await api.post('/api/admin/logout', {}); } catch { /* clear the current screen even if the session is already gone */ }
    setDrawer(false);
    setStatus((prev) => ({ ...prev, user: null, authenticated: false }));
  }
  return <>
    <a className="skip-link" href="#view" onClick={(event) => { event.preventDefault(); viewNode.current?.focus(); }}>跳到主内容</a>
    <div id="app">
      <aside className="sidebar" id="sidebar">
        <a className="brand" href="#/dashboard"><span className="brand__mark">KV</span><span className="brand__text">管理后台</span></a>
        <nav className="nav" id="nav" aria-label="主导航">
          {groups.map(([label, names]) => <NavGroup key={label} {...{ label, names, name }} />)}
        </nav>
        <div className="sidebar__foot"><span className="muted" id="version">{version ? `v${version}` : ''}</span></div>
      </aside>
      <div className="shell">
        <header className="topbar">
          <button className="icon-btn" id="menu-toggle" type="button" aria-label="打开菜单" aria-controls="sidebar" aria-expanded={drawer} onClick={() => setDrawer(!drawer)}><Icon name="menu" /></button>
          <h1 className="topbar__title" id="page-title">{title}</h1>
          <span className="topbar__sub" id="page-sub">{status.blog_host || '本地开发'}</span>
          <div className="topbar__actions">
            <a className="icon-btn" id="open-site" href={siteUrl || undefined} target="_blank" rel="noopener" aria-label="打开博客" hidden={!siteUrl}><Icon name="external" /></a>
            <button className="icon-btn" id="theme-toggle" type="button" aria-label={themeLabel} title={themeLabel} onClick={() => setTheme((prev) => prev === 'dark' ? 'light' : 'dark')}><Icon name={theme === 'dark' ? 'sun' : 'moon'} /></button>
            <span className="user" id="current-user" data-initial={(user.username || '?').slice(0, 1)}>{user.username}</span>
            <button className="btn btn--ghost btn--small" id="logout" type="button" onClick={logout}>退出</button>
          </div>
        </header>
        <main className="viewport" id="view" tabIndex={-1} ref={viewNode} key={pageKey} data-dirty="0">
          <View {...context} />
        </main>
      </div>
    </div>
  </>;
}

function NavGroup({ label, names, name }) {
  return <><div className="nav__group">{label}</div>{names.map((route) =>
    <a key={route} href={`#/${route}`} data-route={route} aria-current={name === route ? 'page' : undefined}><Icon name={route} />{routes[route][0]}</a>,
  )}</>;
}
