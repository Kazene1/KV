import { build } from 'esbuild';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const output = 'backend/app/static/admin/assets/react/admin.js';
const check = process.argv.includes('--check');
const temp = check ? await mkdtemp(join(tmpdir(), 'kv-react-')) : null;
const outfile = temp ? join(temp, 'admin.js') : output;
try {
  await build({
    entryPoints: ['frontend/admin/main.jsx'], outfile, bundle: true, minify: true,
    jsx: 'automatic', format: 'esm', target: ['es2020'], legalComments: 'eof',
    define: { 'process.env.NODE_ENV': '"production"' },
  });
  if (check && !(await readFile(outfile)).equals(await readFile(output))) {
    throw new Error('React bundle is stale; run npm run ui:build and commit the result.');
  }
} finally {
  if (temp) await rm(temp, { recursive: true, force: true });
}
