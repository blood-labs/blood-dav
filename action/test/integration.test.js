'use strict';

const { version } = require('../pins.json');

const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const { join } = require('node:path');
const { tmpdir } = require('node:os');
const { execFileSync } = require('node:child_process');
const { exercise } = require('./exercise');
const { checkRoot } = require('../server');

test('real releases stay isolated between steps and clean up independently', async t => {
  const root = fs.mkdtempSync(join(tmpdir(), 'setup blood-dav tëst 例-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const run = (file, env) => execFileSync(process.execPath, [join(__dirname, '..', file)], {
    env: { ...process.env, RUNNER_TEMP: root, ...env }, timeout: 120000, encoding: 'utf8',
  });
  function start(i) {
    const state = join(root, 'state' + i);
    const output = join(root, 'output' + i);
    run('main.js', { GITHUB_STATE: state, GITHUB_OUTPUT: output, BLOOD_DAV_AUTH: 'unexpected' });
    const entries = file => Object.fromEntries(fs.readFileSync(file, 'utf8').trim().split('\n').map(l => l.split('=')));
    const saved = entries(state).blood_dav;
    const stop = () => run('post.js', { STATE_blood_dav: saved });
    const out = entries(output);
    return { url: out.url, version: out.version, stop };
  }
  const first = start(1);
  try {
    const second = start(2);
    try {
      assert.equal(first.version, version);
      assert.equal(second.version, version);
      await exercise(first.url, second.url);
    } finally {
      second.stop();
    }
    await assert.rejects(checkRoot(second.url), { code: 'ECONNREFUSED' });
    await checkRoot(first.url);
  } finally {
    first.stop();
  }
  await assert.rejects(checkRoot(first.url), { code: 'ECONNREFUSED' });
  assert.equal(fs.readdirSync(root).filter(x => x.startsWith('blood-dav-')).length, 0);
});
