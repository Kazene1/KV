import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';

const script = readFileSync(new URL('../site/assets/kv/theme-menu.js', import.meta.url), 'utf8');

test('menu applies a theme without the upstream controller or localStorage', () => {
  const root = { dataset: {}, toggleAttribute(name, value) { this[name] = value; } };
  const choices = ['light', 'dark', 'system'].map(themeMode => ({
    dataset: { themeMode }, classList: { toggle() {} }, setAttribute() {},
  }));
  const listeners = {};
  const trigger = { focus() {} };
  const menu = {
    open: true,
    querySelector: () => trigger,
    querySelectorAll: () => choices,
    addEventListener: (type, listener) => { listeners[type] = listener; },
  };
  let systemChange;
  const preference = { matches: false, addEventListener: (_, callback) => { systemChange = callback; } };
  runInNewContext(script, {
    document: { getElementById: () => menu, documentElement: root, addEventListener() {} },
    window: { matchMedia: () => preference },
    get localStorage() { throw new Error('Storage is disabled'); },
  });

  const select = index => listeners.click({ target: { closest: () => choices[index] } });
  select(1);
  assert.equal(root.dataset.bsTheme, 'dark');
  assert.equal(root['data-theme-persisted'], true);
  assert.equal(menu.open, false);
  select(2);
  assert.equal(root.dataset.bsTheme, 'light');
  assert.equal(root['data-theme-persisted'], false);
  preference.matches = true;
  systemChange();
  assert.equal(root.dataset.bsTheme, 'dark');
});
