import { useEffect, useState } from 'react';
export { api, qs } from '../../backend/app/static/admin/assets/js/api.js';
export { fmtBytes, fmtDate, fmtNumber } from '../../backend/app/static/admin/assets/js/ui.js';

export function useResource(load, key) {
  const [result, setResult] = useState({ data: null, error: '' });
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let active = true;
    load().then((data) => { if (active) setResult({ data, error: '' }); },
      (err) => { if (active) setResult({ data: null, error: err.message }); });
    return () => { active = false; };
  }, [key, version]);
  return { ...result, refresh: () => setVersion((value) => value + 1) };
}

export function useSearch() {
  const [text, setText] = useState('');
  const [query, setQuery] = useState('');
  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), 300);
    return () => clearTimeout(timer);
  }, [text]);
  return [text, query, setText];
}

export function PageHead({ title, description, children }) {
  return <div className="page-head"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{children && <div className="page-head__actions">{children}</div>}</div>;
}

export function ResourceStatus({ error }) {
  return error ? <div className="card"><div className="error-box" role="alert">{error}</div></div> : <p role="status">正在加载…</p>;
}

export function Pager({ list: { page, pages, total }, onPage }) {
  return <div className="pagination"><span>共 {total} 条 · 第 {page}/{pages} 页</span>
    <button className="btn btn--ghost btn--small" disabled={page <= 1} onClick={() => onPage(page - 1)}>上一页</button>
    <button className="btn btn--ghost btn--small" disabled={page >= pages} onClick={() => onPage(page + 1)}>下一页</button>
  </div>;
}

export function Field({ name, label, hint, children, ...props }) {
  return <div className="field"><label htmlFor={name}>{label}</label>{children || <input id={name} name={name} {...props} />}{hint && <p className="field__hint">{hint}</p>}</div>;
}
