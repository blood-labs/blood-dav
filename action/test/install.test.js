'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { execFileSync, spawnSync } = require('node:child_process');
const fs = require('node:fs');
const { tmpdir } = require('node:os');
const { basename, dirname, join } = require('node:path');
const { version } = require('../pins.json');
const { releaseFor, download, install } = require('../release');

function scratch(t) {
  const root = fs.mkdtempSync(join(tmpdir(), 'dav install = 例-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  return root;
}

test('invalid install settings fail before any download', t => {
  const root = scratch(t);
  const guard = 'global.fetch = () => process.exit(90); require(process.argv[1])';
  for (const options of [
    { 'INPUT_INSTALL-ONLY': 'yes' },
    { 'INPUT_INSTALL-ONLY': 'true', INPUT_AUTH: 'basic', INPUT_USERNAME: 'test', INPUT_PASSWORD: 'fixture' },
    { 'INPUT_INSTALL-ONLY': 'true', INPUT_USERNAME: 'test' },
  ]) {
    const result = spawnSync(process.execPath, ['-e', guard, join(__dirname, '..', 'main.js')], {
      env: { ...process.env, RUNNER_TEMP: root, GITHUB_OUTPUT: join(root, 'out'),
        GITHUB_STATE: join(root, 'state'), ...options }, timeout: 10000,
    });
    assert.equal(result.status, 1);
    assert.deepEqual(fs.readdirSync(root), []);
  }
});

test('a bad executable pin fails before writing the binary', async t => {
  const root = scratch(t);
  const release = releaseFor(process.platform, process.arch);
  const archive = await download(release.url);
  assert.throws(() => install(root, { ...release, binarySha256: '0'.repeat(64) }, archive),
    /Executable SHA-256 mismatch/);
  assert.deepEqual(fs.readdirSync(root), []);
});

test('install-only returns independent binaries without creating a server or TLS files', t => {
  const root = scratch(t);
  const run = (file, env) => execFileSync(process.execPath, [join(__dirname, '..', file)], {
    env: { ...process.env, RUNNER_TEMP: root, ...env }, timeout: 120000,
  });
  function provision(n) {
    const state = join(root, 'state' + n);
    const output = join(root, 'out' + n);
    run('main.js', { 'INPUT_INSTALL-ONLY': 'true', GITHUB_STATE: state, GITHUB_OUTPUT: output });
    const lines = fs.readFileSync(output, 'utf8').trim().split('\n');
    const binary = lines.find(line => line.startsWith('binary=')).slice(7);
    assert.deepEqual(lines.sort(), ['binary=' + binary, 'version=' + version]);
    const dir = dirname(binary);
    assert.equal(dirname(dir), root);
    assert.deepEqual(fs.readdirSync(dir), ['blood-dav']);
    const saved = fs.readFileSync(state, 'utf8').trim();
    assert.equal(saved, 'blood_dav=' + basename(dir) + ':install');
    return { binary, clean: () => run('post.js', { STATE_blood_dav: saved.slice('blood_dav='.length) }) };
  }

  const left = provision(1);
  const right = provision(2);
  assert.notEqual(left.binary, right.binary);
  left.clean();
  left.clean();
  assert.equal(fs.existsSync(dirname(left.binary)), false);
  assert.equal(execFileSync(right.binary, ['--version'], { encoding: 'utf8' }).trim(), 'blood-dav ' + version.slice(1));
  right.clean();
  assert.equal(fs.existsSync(dirname(right.binary)), false);
});
