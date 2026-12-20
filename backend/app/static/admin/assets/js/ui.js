/** 纯展示工具：转义、格式化、toast、弹窗、确认框。 */

export function esc(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

export function $(selector, root = document) {
  return root.querySelector(selector);
}

export function $$(selector, root = document) {
  return Array.from(root.querySelectorAll(selector));
}

export function fmtDate(iso, withTime = true) {
  if (!iso) return '—';
  const normalized = /[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`;
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return iso;
  const options = withTime
    ? { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }
    : { year: 'numeric', month: '2-digit', day: '2-digit' };
  return date.toLocaleString('zh-CN', options);
}

export function fmtBytes(bytes) {
  const value = Number(bytes) || 0;
  if (value < 1024) return `${value} B`;
  if (value < 1024 ** 2) return `${(value / 1024).toFixed(1)} KB`;
  if (value < 1024 ** 3) return `${(value / 1024 ** 2).toFixed(1)} MB`;
  return `${(value / 1024 ** 3).toFixed(2)} GB`;
}

export function fmtNumber(value) {
  return new Intl.NumberFormat('zh-CN').format(Number(value) || 0);
}

export function toast(message, kind = 'info') {
  const root = document.getElementById('toasts');
  const node = document.createElement('div');
  node.className = `toast${kind === 'error' ? ' toast--error' : kind === 'ok' ? ' toast--ok' : ''}`;
  node.textContent = message;
  root.append(node);
  setTimeout(() => {
    node.style.opacity = '0';
    node.style.transition = 'opacity .3s ease';
    setTimeout(() => node.remove(), 320);
  }, kind === 'error' ? 5200 : 3200);
}

/** 通用弹窗：返回 Promise，resolve 为点击按钮的 value（关闭为 null）。 */
export function modal({ title, body = '', actions = [{ label: '关闭', value: null }] }) {
  return new Promise((resolve) => {
    const root = document.getElementById('modal-root');
    const opener = document.activeElement;
    const backdrop = document.createElement('div');
    backdrop.className = 'modal-backdrop';
    backdrop.innerHTML = `
      <div class="modal" role="dialog" aria-modal="true">
        <h3>${esc(title)}</h3>
        <div class="modal__body">${body}</div>
        <div class="modal__actions">
          ${actions
            .map(
              (action, index) =>
                `<button type="button" class="btn ${action.variant === 'danger' ? 'btn--danger' : action.variant === 'ghost' ? 'btn--ghost' : ''}" data-index="${index}">${esc(action.label)}</button>`
            )
            .join('')}
        </div>
      </div>`;

    const close = (value) => {
      backdrop.remove();
      document.removeEventListener('keydown', onKey);
      if (opener instanceof HTMLElement) opener.focus();
      resolve(value);
    };
    const onKey = (event) => {
      if (event.key === 'Escape') close(null);
    };

    backdrop.addEventListener('click', (event) => {
      if (event.target === backdrop) close(null);
      // 弹窗内容里任何带 data-value 的元素都可以作为「返回值」按钮。
      const valueTarget = event.target.closest('[data-value]');
      if (valueTarget) {
        close(valueTarget.dataset.value);
        return;
      }
      const button = event.target.closest('button[data-index]');
      if (button) close(actions[Number(button.dataset.index)].value);
    });
    document.addEventListener('keydown', onKey);
    root.append(backdrop);
    const focusable = backdrop.querySelector('input, textarea, button');
    if (focusable) focusable.focus();
  });
}

export async function confirmAction(message, confirmLabel = '确认') {
  const result = await modal({
    title: '请确认',
    body: `<p>${esc(message)}</p>`,
    actions: [
      { label: '取消', value: false, variant: 'ghost' },
      { label: confirmLabel, value: true, variant: 'danger' },
    ],
  });
  return result === true;
}

/**
 * 页面标题条：标题 + 可选说明 + 右侧操作。
 * 说明文字用于解释「这一页在管什么」，别把重要信息只放在按钮 tooltip 里。
 */
export function pageHead(title, actionsHtml = '', subtitle = '') {
  return `<div class="page-head">
    <div>
      <h2>${esc(title)}</h2>
      ${subtitle ? `<p>${esc(subtitle)}</p>` : ''}
    </div>
    ${actionsHtml ? `<div class="page-head__actions">${actionsHtml}</div>` : ''}
  </div>`;
}

/**
 * 给按钮加「进行中」状态并防重复点击：
 *   await busy(button, () => api.post(...))
 * 结束时无论成功失败都会恢复，异常继续向上抛。
 */
export async function busy(button, task) {
  if (!button) return task();
  const hadBusy = button.getAttribute('aria-busy');
  button.setAttribute('aria-busy', 'true');
  button.disabled = true;
  try {
    return await task();
  } finally {
    button.disabled = false;
    if (hadBusy === null) button.removeAttribute('aria-busy');
    else button.setAttribute('aria-busy', hadBusy);
  }
}

/** 空状态：一句标题 + 一句解释 + 可选操作按钮。 */
export function emptyState({ title, text = '', action = '' }) {
  return `<div class="empty">
    <strong>${esc(title)}</strong>
    ${text ? `<p>${esc(text)}</p>` : ''}
    ${action}
  </div>`;
}

export function pagination({ page, pages, total }, onPage) {
  const root = document.createElement('div');
  root.className = 'pagination';
  root.innerHTML = `
    <span>共 ${fmtNumber(total)} 条 · 第 ${page}/${pages} 页</span>
    <button class="btn btn--ghost btn--small" data-page="${page - 1}" ${page <= 1 ? 'disabled' : ''}>上一页</button>
    <button class="btn btn--ghost btn--small" data-page="${page + 1}" ${page >= pages ? 'disabled' : ''}>下一页</button>`;
  root.addEventListener('click', (event) => {
    const button = event.target.closest('button[data-page]');
    if (button) onPage(Number(button.dataset.page));
  });
  return root;
}

export function delegate(root, selector, eventName, handler) {
  root.addEventListener(eventName, (event) => {
    const target = event.target.closest(selector);
    if (target && root.contains(target)) handler(event, target);
  });
}
