/**
 * Beyond upstream (opt-in, `params.search.backend = "remote"`): the search
 * box asks a search service instead of downloading search.json.
 *
 * Contract of the API (GET `<api>?q=…&limit=…`, JSON):
 *   { total, more_url?, results: [{ title, title_html?, url, snippet_html?,
 *     date?, category?, tags?, kind? }] }
 * `title_html` and `snippet_html` must already be HTML-escaped by the service
 * (only <mark> is expected); everything else is inserted as text.
 *
 * - Topbar box (#search-input): instant results in #search-results with the
 *   upstream result markup; Enter opens the full results page. With
 *   `params.search.remote.topbar = "page"`, the magnifier and the box open
 *   the results page instead, with its search box focused.
 * - Panel box (#panel-search): a GET form to the results page; instant
 *   results listed under it.
 */
const cfg = document.getElementById('search-remote');
const API = cfg.dataset.api;
const PAGE = cfg.dataset.page;
const LIMIT = parseInt(cfg.dataset.limit || '8', 10);
const T = {
  more: cfg.dataset.more || 'See all results',
  none: cfg.dataset.none || 'No results found.'
};

window.plausible = window.plausible || function () { (window.plausible.q = window.plausible.q || []).push(arguments); };

/** "2026-11-11" in the page language ("11 nov 2026"); the input if unparsable. */
function fmtDate(iso) {
  if (!iso) return '';
  const d = new Date(`${iso}T12:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  try {
    return d.toLocaleDateString(document.documentElement.lang || undefined, { day: 'numeric', month: 'short', year: 'numeric' });
  } catch {
    return iso;
  }
}

const pageURL = (q) => `${PAGE}?q=${encodeURIComponent(q)}&from=blog`;

function el(tag, attrs = {}, text) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text !== undefined) e.textContent = text;
  return e;
}

/** Allow only <mark> from the service's pre-escaped HTML. */
function marked(html) {
  const tpl = document.createElement('template');
  tpl.innerHTML = html || '';
  const out = document.createDocumentFragment();
  const walk = (node, into) => {
    for (const c of node.childNodes) {
      if (c.nodeType === Node.TEXT_NODE) into.append(c.textContent);
      else if (c.nodeType === Node.ELEMENT_NODE) {
        if (c.tagName === 'MARK') {
          const m = el('mark');
          walk(c, m);
          into.append(m);
        } else {
          walk(c, into);
        }
      }
    }
  };
  walk(tpl.content, out);
  return out;
}

const cache = new Map();
let ctrl = null;

async function query(q, limit) {
  const key = `${limit}|${q}`;
  if (cache.has(key)) return cache.get(key);
  if (ctrl) ctrl.abort();
  ctrl = new AbortController();
  const r = await fetch(`${API}?q=${encodeURIComponent(q)}&limit=${limit}`, { signal: ctrl.signal });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  const data = await r.json();
  cache.set(key, data);
  return data;
}

// Record a query once the reader stops typing, and clicks on results.
let trackTimer = 0;
function trackQuery(q, total, where) {
  clearTimeout(trackTimer);
  trackTimer = setTimeout(() => {
    plausible('Search', { props: { query: q.toLowerCase().slice(0, 100), results: String(total), page: '1', source: where } });
  }, 1500);
}
function trackClick(q, pos, url, where) {
  plausible('Search click', { props: { query: q.toLowerCase().slice(0, 100), position: String(pos), url, source: where } });
}

function debounce(fn, ms) {
  let t = 0;
  return (...a) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...a), ms);
  };
}

/* ── Topbar box: upstream result markup in #search-results ── */
const topInput = document.getElementById('search-input');
const topResults = document.getElementById('search-results');

function renderTop(data, q) {
  topResults.textContent = '';
  if (!data.results.length) {
    topResults.append(el('p', { class: 'mt-5' }, T.none));
    return;
  }
  data.results.forEach((h, i) => {
    const art = el('article', { class: 'px-1 px-sm-2 px-lg-4 px-xl-0' });
    const header = el('header');
    const h2 = el('h2');
    const a = el('a', { href: h.url });
    a.append(h.title_html ? marked(h.title_html) : h.title);
    a.addEventListener('click', () => trackClick(q, i + 1, h.url, 'blog'));
    h2.append(a);
    header.append(h2);
    const meta = el('div', { class: 'post-meta d-flex flex-column flex-sm-row text-muted mt-1 mb-1' });
    if (h.category) {
      const c = el('div', { class: 'me-sm-4' });
      c.append(el('i', { class: 'far fa-folder fa-fw' }), h.category);
      meta.append(c);
    }
    if (h.tags && h.tags.length) {
      const t = el('div');
      t.append(el('i', { class: 'fa fa-tag fa-fw' }), h.tags.join(', '));
      meta.append(t);
    }
    header.append(meta);
    art.append(header);
    const p = el('p');
    p.append(marked(h.snippet_html));
    art.append(p);
    topResults.append(art);
  });
  if (data.total > data.results.length) {
    const more = el('div', { class: 'search-more' });
    more.append(el('a', { href: pageURL(q) }, `${T.more} (${data.total})`));
    topResults.append(more);
  }
}

/* topbar = "page": the magnifier (#search-trigger, mobile) and the topbar box
   go to the results page, so every entry point shows the same search. The
   listener is on window in the capture phase, ahead of the theme's own
   handler that opens the in-page search mode. */
const FOCUS_KEY = 'search-remote:focus';
const toPage = cfg.dataset.topbar === 'page';
if (toPage) {
  const go = (e) => {
    e.preventDefault();
    e.stopImmediatePropagation();
    const here = document.getElementById('search-page');
    if (here) {
      const box = here.querySelector('.search-page-form input[name="q"]');
      scrollTo(0, 0);
      box?.focus();
      return;
    }
    const typed = topInput ? topInput.value.trim() : '';
    try { sessionStorage.setItem(FOCUS_KEY, '1'); } catch { /* storage blocked */ }
    location.href = typed ? pageURL(typed) : PAGE;
  };
  addEventListener('click', (e) => {
    if (e.target instanceof Element && e.target.closest('#search-trigger')) go(e);
  }, true);
  if (topInput) {
    topInput.setAttribute('readonly', '');
    addEventListener('focusin', (e) => { if (e.target === topInput) { topInput.blur(); go(e); } }, true);
  }
}

if (topInput && topResults && !toPage) {
  const run = debounce(async () => {
    const q = topInput.value.trim();
    if (q.length < 2) {
      topResults.textContent = '';
      return;
    }
    try {
      const data = await query(q, LIMIT);
      if (topInput.value.trim() !== q) return;
      renderTop(data, q);
      trackQuery(q, data.total, 'blog');
    } catch (e) {
      if (e.name !== 'AbortError') {
        topResults.textContent = '';
        const p = el('p', { class: 'mt-5' });
        p.append(el('a', { href: pageURL(q) }, `${T.more} →`));
        topResults.append(p);
      }
    }
  }, 180);
  topInput.addEventListener('input', run);
  topInput.addEventListener('keydown', (e) => {
    const q = topInput.value.trim();
    if (e.key === 'Enter' && q) {
      e.preventDefault();
      location.href = pageURL(q);
    }
  });
}

/* ── Panel box: list under the form ── */
const panel = document.getElementById('panel-search');
if (panel) {
  const input = panel.querySelector('input[name="q"]');
  const box = document.getElementById('panel-search-results');
  let items = [];
  let active = -1;

  const close = () => {
    box.hidden = true;
    box.textContent = '';
    items = [];
    active = -1;
    input.setAttribute('aria-expanded', 'false');
  };
  const select = (i) => {
    items.forEach((a, j) => a.setAttribute('aria-selected', j === i ? 'true' : 'false'));
    active = i;
  };

  const render = (data, q) => {
    box.textContent = '';
    items = [];
    if (!data.results.length) {
      box.append(el('p', { class: 'empty' }, T.none));
    } else {
      const ol = el('ol', { role: 'listbox' });
      data.results.slice(0, 5).forEach((h, i) => {
        const li = el('li');
        const a = el('a', { href: h.url, role: 'option', 'aria-selected': 'false' });
        const t = el('span', { class: 't' });
        t.append(h.title_html ? marked(h.title_html) : h.title);
        a.append(t);
        if (h.date || h.category) a.append(el('span', { class: 'd' }, [fmtDate(h.date), h.category].filter(Boolean).join(' · ')));
        a.addEventListener('click', () => trackClick(q, i + 1, h.url, 'blog-panel'));
        li.append(a);
        ol.append(li);
        items.push(a);
      });
      box.append(ol);
    }
    box.append(el('a', { class: 'more', href: pageURL(q) }, data.total ? `${T.more} (${data.total}) →` : `${T.more} →`));
    box.hidden = false;
    input.setAttribute('aria-expanded', 'true');
  };

  const run = debounce(async () => {
    const q = input.value.trim();
    if (q.length < 2) return close();
    try {
      const data = await query(q, LIMIT);
      if (input.value.trim() !== q) return;
      render(data, q);
      trackQuery(q, data.total, 'blog-panel');
    } catch (e) {
      if (e.name !== 'AbortError') close();
    }
  }, 180);

  input.addEventListener('input', run);
  input.addEventListener('keydown', (e) => {
    if (!items.length) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      select((active + 1) % items.length);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      select(active <= 0 ? items.length - 1 : active - 1);
    } else if (e.key === 'Enter' && active >= 0) {
      e.preventDefault();
      items[active].click();
      location.href = items[active].href;
    } else if (e.key === 'Escape') {
      close();
    }
  });
  document.addEventListener('click', (e) => {
    if (!panel.contains(e.target)) close();
  });
}

/* ── Search page (layout "search", B32) ──────────────────────────────────
   Reads q, page and the filters from the URL and asks the API with facets.
   Before a search it shows example queries and the size of the index; with
   one, the results as "hits": address, title, meta, snippet, an excerpt of
   the code or terminal recording that matched, and the cover. Filters and
   pages are plain links: the back button and shared URLs just work. */
const searchPage = document.getElementById('search-page');
if (searchPage) {
  const L = Object.assign({
    results: 'results', result: 'result', all: 'All', posts: 'Posts', newsletters: 'Newsletters',
    relevance: 'Relevance', recent: 'Most recent', category: 'Category', year: 'Year', tags: 'Tags',
    showing: 'Showing results for', only: 'Search only for', nothing: 'Nothing found for',
    nothinghint: 'Try fewer words, or the name of the tool or command as it is written.',
    didyoumean: 'Did you mean', relaxed: 'No post has every word: these have at least one.',
    alsoin: 'also in', code: 'Code', terminal: 'Terminal recording', image: 'Image', updated: 'updated',
    minutes: 'min', newsletter: 'newsletter', error: 'The search is not answering right now. Try again in a minute.',
    examples: 'Try', stat_articles: 'posts', stat_newsletters: 'newsletters', stat_words: 'words',
    stat_code: 'code blocks', stat_casts: 'terminal recordings', previous: 'Previous', next: 'Next',
    loadmore: 'Load more results', loading: 'Loading…', end: 'No more results',
    where_code: 'code', where_terminal: 'terminal', where_images: 'images'
  }, JSON.parse(cfg.dataset.labels || '{}'));

  const params = new URLSearchParams(location.search);
  const q = (params.get('q') || '').trim();
  const page = Math.max(1, parseInt(params.get('page') || '1', 10) || 1);
  const form = searchPage.querySelector('.search-page-form');
  const input = form.querySelector('input[name="q"]');
  const status = document.getElementById('search-page-status');
  const filters = document.getElementById('search-page-filters');
  const list = document.getElementById('search-page-results');
  const pager = document.getElementById('search-page-pager');
  const lang = document.documentElement.lang || undefined;
  const fmtN = (n) => Number(n).toLocaleString(lang);

  input.value = q;
  for (const k of ['kind', 'sort']) {
    if (params.get(k)) form.append(el('input', { type: 'hidden', name: k, value: params.get(k) }));
  }
  let asked = false;
  try {
    asked = sessionStorage.getItem(FOCUS_KEY) === '1';
    sessionStorage.removeItem(FOCUS_KEY);
  } catch { /* storage blocked */ }
  if (asked || (!q && matchMedia('(pointer: fine)').matches)) input.focus();

  /** URL of this page with some parameters changed ('' removes one). */
  const link = (changes) => {
    const p = new URLSearchParams(params);
    p.delete('from');
    if (!('page' in changes)) p.delete('page');
    for (const [k, v] of Object.entries(changes)) {
      if (v === '' || v === null) p.delete(k);
      else p.set(k, v);
    }
    return `${location.pathname}?${p}`;
  };
  const queryURL = (text) => `${location.pathname}?q=${encodeURIComponent(text)}`;

  const examples = () => {
    const words = (searchPage.dataset.examples || '').split('|').filter(Boolean);
    if (!words.length) return null;
    const box = el('div', { class: 'search-page-examples' });
    box.append(el('span', {}, L.examples));
    for (const w of words) box.append(el('a', { class: 'search-chip', href: queryURL(w) }, w));
    return box;
  };

  const notice = (text, a, small) => {
    const p = el('p', { class: 'search-page-notice' });
    p.append(text);
    if (a) p.append(' ', a);
    if (small) {
      const sm = el('small');
      sm.append(small);
      p.append(sm);
    }
    status.append(p);
  };

  function chip(label, count, href, active) {
    const a = el('a', { class: `search-chip${active ? ' active' : ''}`, href });
    if (active) a.setAttribute('aria-current', 'true');
    a.append(label);
    if (count !== undefined) a.append(el('span', { class: 'count' }, String(count)));
    return a;
  }

  function renderFilters(data) {
    filters.textContent = '';
    const f = data.facets || {};
    const kinds = f.kinds || {};
    const total = Object.values(kinds).reduce((a, b) => a + b, 0);
    const kind = params.get('kind') || '';
    const tabs = el('div', { class: 'search-page-tabs' });
    const tab = (label, value, n) => {
      const a = el('a', { href: link({ kind: value }) }, label);
      if (n !== undefined && !kind) a.append(el('span', { class: 'count' }, fmtN(n)));
      if (kind === value) a.setAttribute('aria-current', 'page');
      return a;
    };
    tabs.append(tab(L.all, '', total), tab(L.posts, 'post', kinds.post || 0), tab(L.newsletters, 'newsletter', kinds.newsletter || 0));
    const sort = params.get('sort') || '';
    const sorts = el('span', { class: 'sorts' });
    for (const [label, value] of [[L.relevance, ''], [L.recent, 'date']]) {
      const a = el('a', { href: link({ sort: value }) }, label);
      if (sort === value) a.setAttribute('aria-current', 'page');
      sorts.append(a);
    }
    tabs.append(sorts);
    filters.append(tabs);
    const group = (title, key, values, max) => {
      const current = params.get(key) || '';
      if (!values || (!values.length && !current)) return;
      const row = el('div', { class: 'search-page-facet' });
      row.append(el('span', { class: 'facet-title' }, title));
      const seen = new Set();
      for (const v of values.slice(0, max)) {
        seen.add(v.value);
        row.append(chip(v.value, v.count, link({ [key]: current === v.value ? '' : v.value }), current === v.value));
      }
      if (current && !seen.has(current)) row.append(chip(current, undefined, link({ [key]: '' }), true));
      filters.append(row);
    };
    group(L.category, 'cat', f.categories, 8);
    group(L.year, 'year', f.years, 8);
    group(L.tags, 'tag', f.tags, 12);
    filters.hidden = false;
  }

  function hit(h, pos) { // pos: 1-based position among all results
    const li = el('li', { class: 'search-hit' });
    const body = el('div', { class: 'search-hit__body' });
    const crumb = el('div', { class: 'search-hit__crumb' });
    crumb.append(el('b', {}, location.host), ` › ${h.url.replace(/^\/|\/$/g, '')}`);
    body.append(crumb);
    const h2 = el('h2', { class: 'search-hit__title' });
    const a = el('a', { href: h.url });
    a.append(h.title_html ? marked(h.title_html) : h.title);
    a.addEventListener('click', () => {
      trackClick(q, pos, h.url, 'buscador');
      remember();
    });
    h2.append(a);
    body.append(h2);
    const meta = el('div', { class: 'search-hit__meta' });
    meta.append(el('time', { datetime: h.date }, fmtDate(h.date)));
    if (h.modified) meta.append(el('span', {}, `${L.updated} ${fmtDate(h.modified)}`));
    if (h.category) meta.append(el('span', {}, h.category));
    meta.append(el('span', {}, `${h.minutes} ${L.minutes}`));
    if (h.kind === 'newsletter') meta.append(el('span', { class: 'search-badge' }, L.newsletter));
    if (h.where && h.where.length) meta.append(el('span', { class: 'search-badge' }, `${L.alsoin} ${h.where.map((w) => L[`where_${w}`] || w).join(' · ')}`));
    body.append(meta);
    const p = el('p', { class: 'search-hit__snippet' });
    p.append(marked(h.snippet_html));
    body.append(p);
    const excerpt = h.code_html ? [L.code, h.code_html, 'code'] : h.terminal_html ? [L.terminal, h.terminal_html, 'terminal'] : null;
    if (excerpt) {
      const fig = el('figure', { class: `search-excerpt ${excerpt[2]}` });
      fig.append(el('figcaption', {}, excerpt[0]));
      const pre = el('pre');
      pre.append(marked(excerpt[1]));
      fig.append(pre);
      body.append(fig);
    } else if (h.image_html) {
      const pi = el('p', { class: 'search-excerpt-image' });
      pi.append(el('span', {}, L.image), marked(h.image_html));
      body.append(pi);
    }
    li.append(body);
    if (h.cover) {
      const t = el('a', { class: 'search-hit__thumb', href: h.url, tabindex: '-1', 'aria-hidden': 'true' });
      t.append(el('img', { src: h.cover, alt: '', width: '480', height: '270', loading: 'lazy', decoding: 'async' }));
      li.append(t);
    }
    return li;
  }

  function renderPager(data) {
    pager.textContent = '';
    if (data.pages < 2) return;
    const nav = el('nav', { 'aria-label': 'Page Navigation' });
    if (page > 1) nav.append(el('a', { class: 'wide', href: link({ page: page > 2 ? String(page - 1) : '' }), rel: 'prev' }, `← ${L.previous}`));
    let gap = false;
    for (let i = 1; i <= data.pages; i++) {
      if (i === 1 || i === data.pages || Math.abs(i - page) <= 2) {
        if (i === page) nav.append(el('span', { 'aria-current': 'page' }, String(i)));
        else nav.append(el('a', { href: link({ page: i > 1 ? String(i) : '' }) }, String(i)));
        gap = false;
      } else if (!gap) {
        nav.append(el('span', { class: 'gap' }, '…'));
        gap = true;
      }
    }
    if (page < data.pages) nav.append(el('a', { class: 'wide', href: link({ page: String(page + 1) }), rel: 'next' }, `${L.next} →`));
    pager.append(nav);
  }

  async function home() {
    const ex = examples();
    if (ex) status.append(ex);
    try {
      const r = await fetch(API.replace(/\/search$/, '/stats'));
      if (!r.ok) return;
      const s = await r.json();
      const dl = el('dl', { class: 'search-ledger' });
      for (const [n, label] of [[s.articles, L.stat_articles], [s.words, L.stat_words], [s.code_blocks, L.stat_code], [s.terminal_recordings, L.stat_casts]]) {
        const d = el('div');
        d.append(el('dt', {}, label), el('dd', {}, fmtN(n)));
        dl.append(d);
      }
      status.append(dl);
    } catch { /* the form still works */ }
  }

  async function run() {
    searchPage.dataset.state = 'results';
    document.title = `${q} · ${document.title}`;
    const api = new URLSearchParams({ q, facets: '1' });
    for (const k of ['page', 'kind', 'cat', 'tag', 'year', 'sort', 'exact']) if (params.get(k)) api.set(k, params.get(k));
    let data;
    try {
      const r = await fetch(`${API}?${api}`);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      data = await r.json();
    } catch {
      status.append(el('p', { class: 'search-page-notice' }, L.error));
      return;
    }
    plausible('Search', { props: { query: q.toLowerCase().slice(0, 100), results: String(data.total), page: String(page), source: params.get('from') === 'blog' ? 'blog' : 'buscador' } });

    if (data.total) {
      status.append(el('p', { class: 'search-page-count' },
        `${page > 1 ? `${page} · ` : ''}${fmtN(data.total)} ${data.total === 1 ? L.result : L.results} · ${(data.took_ms / 1000).toLocaleString(lang, { maximumFractionDigits: 2 })} s`));
    }
    if (data.corrected) {
      const fix = el('a', { href: queryURL(data.corrected) });
      fix.append(el('em', {}, data.corrected));
      notice(L.showing, fix, el('a', { href: link({ exact: '1' }) }, `${L.only} «${q}»`));
    }
    if (data.suggestion) {
      const fix = el('a', { href: queryURL(data.suggestion) });
      fix.append(el('em', {}, data.suggestion));
      notice(`${L.didyoumean}:`, fix);
    }
    if (data.relaxed) notice(L.relaxed);

    if (!data.total) {
      searchPage.dataset.state = 'empty';
      const empty = el('div', { class: 'search-page-empty' });
      empty.append(el('h2', {}, `${L.nothing} «${q}»`), el('p', {}, L.nothinghint));
      const ex = examples();
      if (ex) empty.append(ex);
      status.append(empty);
      if (params.get('kind') || params.get('cat') || params.get('tag') || params.get('year')) renderFilters(data);
      return;
    }
    renderFilters(data);
    const per = data.per_page || 10;
    data.results.forEach((h, i) => list.append(hit(h, (page - 1) * per + i + 1)));
    if (cfg.dataset.scroll !== 'infinite') {
      renderPager(data);
      return;
    }
    infinite(data, api, per);
  }

  /* Infinite scroll (params.search.remote.scroll = "infinite"): the next
     page loads when the end of the list comes into view, with a button as
     the fallback and for keyboards. Going to a result and back restores the
     pages already loaded and the scroll position. */
  const memoryKey = `search-remote:${location.pathname}${location.search}`;
  let loaded = page;
  function remember() {
    try {
      sessionStorage.setItem(memoryKey, JSON.stringify({ loaded, y: Math.round(scrollY) }));
    } catch { /* storage blocked: nothing to restore */ }
  }

  async function infinite(first, api, per) {
    const pages = Math.min(first.pages, 50);
    const box = el('div', { class: 'search-page-more' });
    const btn = el('button', { type: 'button', class: 'search-more-btn' });
    box.append(btn);
    pager.textContent = '';
    pager.append(box);
    let busy = false;
    const label = () => {
      const left = first.total - Math.min(first.total, loaded * per);
      if (loaded >= pages || left <= 0) {
        btn.remove();
        if (pages > 1) box.append(el('p', { class: 'search-more-end' }, L.end));
        observer.disconnect();
        return;
      }
      btn.disabled = false;
      btn.textContent = `${L.loadmore} (${fmtN(left)})`;
    };
    const next = async () => {
      if (busy || loaded >= pages) return;
      busy = true;
      btn.disabled = true;
      btn.textContent = L.loading;
      try {
        const p2 = new URLSearchParams(api);
        p2.set('page', String(loaded + 1));
        const r = await fetch(`${API}?${p2}`);
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const d = await r.json();
        d.results.forEach((h, i) => list.append(hit(h, loaded * per + i + 1)));
        loaded += 1;
      } catch {
        btn.disabled = false;
        btn.textContent = L.error;
        busy = false;
        return;
      }
      busy = false;
      label();
    };
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) next();
    }, { rootMargin: '600px 0px' });
    btn.addEventListener('click', next);
    label();
    if (loaded < pages) observer.observe(box);

    // Back from a result: reload the pages that were open, then the scroll.
    // Only on back/forward: opening the same search anew starts at the top.
    let saved = null;
    const nav = performance.getEntriesByType('navigation')[0];
    try {
      if (nav && nav.type === 'back_forward') saved = JSON.parse(sessionStorage.getItem(memoryKey) || 'null');
      else sessionStorage.removeItem(memoryKey);
    } catch { /* ignore */ }
    if (saved && saved.loaded > loaded) {
      if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
      while (loaded < Math.min(saved.loaded, pages)) {
        const before = loaded;
        await next();
        if (loaded === before) break;
      }
      scrollTo(0, saved.y || 0);
    }
    addEventListener('pagehide', remember);
  }

  if (q) run();
  else home();
}
