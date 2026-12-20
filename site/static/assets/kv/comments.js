/* Comment board for the Hugo site.
 *
 * The static page only talks to two endpoints of the KV backend:
 *   GET  /api/comments?post=<slug>&page=N
 *   POST /api/comments
 * Everything is rendered with textContent, so a comment can never inject HTML.
 */
(function () {
  'use strict';

  const root = document.getElementById('kv-comments');
  if (!root) return;

  const slug = root.dataset.post || '';
  const listEl = root.querySelector('[data-role="list"]');
  const moreEl = root.querySelector('[data-role="more"]');
  const formEl = root.querySelector('[data-role="form"]');
  const statusEl = root.querySelector('[data-role="status"]');
  const submitEl = formEl.querySelector('button[type="submit"]');

  const PAGE_SIZE = 20;
  let page = 0;
  let loading = false;

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function formatDate(value) {
    const date = new Date(value.endsWith('Z') ? value : value + 'Z');
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleString(undefined, {
      year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit',
    });
  }

  function renderComment(item) {
    const wrap = el('article', 'kv-comment');
    wrap.id = 'kv-comment-' + item.id;
    const meta = el('header', 'kv-comment__meta');
    meta.append(el('span', 'kv-comment__author', item.author));
    meta.append(el('time', '', formatDate(item.created_at)));
    wrap.append(meta);
    wrap.append(el('p', 'kv-comment__body', item.body));
    return wrap;
  }

  function setStatus(text, isError) {
    statusEl.textContent = text || '';
    statusEl.dataset.state = isError ? 'error' : 'ok';
  }

  async function load(reset) {
    if (loading) return;
    loading = true;
    moreEl.disabled = true;
    const next = reset ? 1 : page + 1;
    try {
      const res = await fetch(
        '/api/comments?post=' + encodeURIComponent(slug) +
            '&page=' + next + '&page_size=' + PAGE_SIZE),
        { headers: { Accept: 'application/json' } }
      );
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const data = await res.json();
      if (reset) {
        listEl.textContent = '';
        page = 0;
      }
      if (reset && data.items.length === 0) {
        listEl.append(el('p', 'kv-comments__empty', '还没有评论，来说两句吧。'));
      }
      data.items.forEach((item) => listEl.append(renderComment(item)));
      page = next;
      moreEl.hidden = !data.has_more;
    } catch (err) {
      if (reset) {
        listEl.textContent = '';
        listEl.append(el('p', 'kv-comments__empty', '评论暂时加载失败，请稍后再试。'));
      }
      console.warn('[kv-comments]', err);
    } finally {
      loading = false;
      moreEl.disabled = false;
    }
  }

  moreEl.addEventListener('click', () => load(false));

  formEl.addEventListener('submit', async (event) => {
    event.preventDefault();
    const data = new FormData(formEl);
    const payload = {
      post: slug,
      author: (data.get('author') || '').toString().trim(),
      email: (data.get('email') || '').toString().trim(),
      body: (data.get('body') || '').toString().trim(),
      website: (data.get('website') || '').toString(),
    };
    if (!payload.author || !payload.body) {
      setStatus('昵称和内容都不能为空。', true);
      return;
    }
    submitEl.disabled = true;
    setStatus('提交中…');
    try {
      const res = await fetch('/api/comments', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(payload),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        setStatus(body.detail || '提交失败，请稍后再试。', true);
        return;
      }
      formEl.reset();
      setStatus(body.status === 'pending' ? '已提交，等待站长审核。' : '评论已发布。');
      if (body.status === 'approved') await load(true);
    } catch (err) {
      console.warn('[kv-comments]', err);
      setStatus('网络错误，请稍后再试。', true);
    } finally {
      submitEl.disabled = false;
    }
  });

  load(true);
})();
