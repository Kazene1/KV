import { createContext, useContext, useEffect, useRef, useState } from 'react';

const Feedback = createContext(null);
export const useFeedback = () => useContext(Feedback);

export function FeedbackProvider({ children }) {
  const [dialog, setDialog] = useState(null);
  const [notices, setNotices] = useState([]);
  const pending = useRef(null);
  const timers = useRef(new Map());
  const counter = useRef(0);
  useEffect(() => () => {
    for (const timer of timers.current.values()) clearTimeout(timer);
    pending.current?.resolve(null);
  }, []);

  function toast(message, kind = 'info') {
    const id = ++counter.current;
    setNotices((prev) => [...prev, { id, message, kind }]);
    timers.current.set(id, setTimeout(() => {
      timers.current.delete(id);
      setNotices((prev) => prev.filter((item) => item.id !== id));
    }, kind === 'error' ? 5200 : 3200));
  }
  function close(value) {
    const current = pending.current;
    pending.current = null;
    setDialog(null);
    if (current?.opener?.isConnected) current.opener.focus();
    current?.resolve(value);
  }
  function modal(options) {
    if (pending.current) close(null);
    return new Promise((resolve) => {
      pending.current = { resolve, opener: document.activeElement };
      setDialog(options);
    });
  }
  async function confirmAction(message, label = '确认') {
    return await modal({ title: '请确认', body: <p>{message}</p>, actions: [
      { label: '取消', value: false, variant: 'ghost' }, { label, value: true, variant: 'danger' },
    ] }) === true;
  }
  return <Feedback.Provider value={{ toast, modal, confirmAction }}>
    {children}
    <div id="toasts" role="status" aria-live="polite">{notices.map(({ id, message, kind }) =>
      <div key={id} className={kind === 'error' ? 'toast toast--error' : kind === 'ok' ? 'toast toast--ok' : 'toast'}>{message}</div>,
    )}</div>
    {dialog && <Dialog options={dialog} close={close} />}
  </Feedback.Provider>;
}

function Dialog({ options, close }) {
  const box = useRef(null);
  useEffect(() => { box.current.querySelector('button')?.focus(); }, [options]);
  function keyboard(event) {
    if (event.key === 'Escape') { event.stopPropagation(); close(null); return; }
    if (event.key !== 'Tab') return;
    const items = [...box.current.querySelectorAll('button:not([disabled]), a[href], input:not([disabled]), textarea:not([disabled])')];
    const next = event.shiftKey ? items.at(-1) : items[0];
    if (document.activeElement === (event.shiftKey ? items[0] : items.at(-1))) {
      event.preventDefault(); next?.focus();
    }
  }
  const actions = options.actions ?? [{ label: '关闭', value: null }];
  return <div className="modal-backdrop" onClick={(e) => { if (e.target === e.currentTarget) close(null); }}>
    <div className="modal" ref={box} role="dialog" aria-modal="true" aria-labelledby="modal-title" onKeyDown={keyboard}>
      <h3 id="modal-title">{options.title}</h3>
      <div className="modal__body">{typeof options.body === 'function' ? options.body(close) : options.body}</div>
      <div className="modal__actions">{actions.map(({ label, value, variant }) => <button key={label} type="button" className={variant ? `btn btn--${variant}` : 'btn'} onClick={() => close(value)}>{label}</button>)}</div>
    </div>
  </div>;
}
