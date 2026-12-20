import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';

const script = readFileSync(new URL('../site/static/assets/kv/footer-year.js', import.meta.url), 'utf8');

test('copyright year follows the site time zone rather than the build or viewer time zone', () => {
  let now = '2026-12-31T15:59:59Z';
  let tick;
  const time = { dataset: { kvCopyrightYear: 'Asia/Shanghai' }, dateTime: '2025', textContent: '2025' };
  runInNewContext(script, {
    Date: class extends Date { constructor() { super(now); } },
    document: { querySelectorAll: () => [time], hidden: false, addEventListener() {} },
    window: { addEventListener() {}, setInterval(callback) { tick = callback; } },
  });
  assert.equal(time.textContent, '2026');
  now = '2026-12-31T16:00:00Z'; // Midnight in Shanghai; UTC is still in 2026.
  tick();
  assert.equal(time.textContent, '2027');
  assert.equal(time.dateTime, '2027');
});
