'use strict';

const { version } = require('../pins.json');

const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { spawnSync } = require('node:child_process');
const http = require('node:http');
const { install, releaseFor } = require('../release');
const { parseUrl, ownsProcess, checkRoot } = require('../server');

function scratch(t) {
  const dir = fs.mkdtempSync(join(tmpdir(), 'setup blood tests-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  return dir;
}

test('selects exactly the three supported architectures', () => {
  for (const [platform, arch, target] of [
    ['linux', 'arm64', 'aarch64-linux-musl'],
    ['linux', 'x64', 'x86_64-linux-musl'],
    ['darwin', 'arm64', 'macos-arm64'],
  ]) {
    const r = releaseFor(platform, arch);
    assert.equal(r.name, 'blood-dav-' + version + '-' + target);
    assert.equal(r.url, 'https://github.com/blood-labs/blood-dav/releases/download/' + version + '/' + r.name + '.tar.gz');
    assert.match(r.sha256, /^[a-f0-9]{64}$/);
  }
  for (const p of [['darwin', 'x64'], ['win32', 'x64'], ['linux', 'ia32']]) {
    assert.throws(() => releaseFor(...p), /Unsupported runner/);
  }
});

test('rejects a mismatched digest before extracting anything', t => {
  const dir = scratch(t);
  assert.throws(() => install(dir, releaseFor('linux', 'x64'), Buffer.from('bad data')), /SHA-256 mismatch/);
  assert.deepEqual(fs.readdirSync(dir), []);
});

test('accepts only one numeric loopback URL', () => {
  assert.equal(parseUrl('http://127.0.0.1:4321/\n'), 'http://127.0.0.1:4321/');
  for (const line of ['0/', '70000/', '123/x', '103/\nkey=value', '987/\n']) {
    assert.throws(() => parseUrl('http://127.0.0.1:' + line + '\n'));
  }
  assert.throws(() => parseUrl('http://localhost:1234/\n'));
});

test('a listening port alone does not count as WebDAV readiness', async t => {
  const server = http.createServer((req, res) => {
    assert.equal(req.method, 'PROPFIND');
    assert.equal(req.headers.depth, '0');
    res.writeHead(207);
    res.end('still starting');
  });
  t.after(() => server.close());
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  await assert.rejects(checkRoot('http://127.0.0.1:' + server.address().port + '/'), /multistatus/);
});

test('cleanup is safe when no server was started or the saved PID belongs to another program', t => {
  const root = scratch(t);
  const child = fs.mkdtempSync(join(root, 'blood-dav-'));
  const post = state => spawnSync(process.execPath, [join(__dirname, '..', 'post.js')], {
    env: { RUNNER_TEMP: root, STATE_blood_dav: state }, encoding: 'utf8', timeout: 8000,
  });
  assert.equal(ownsProcess(child, process.pid), false);
  assert.equal(post('').status, 0);
  for (const state of ['..:123', 'blood-dav-abcdef:0', 'blood-dav-abcdef:-1', '/tmp:15']) {
    assert.equal(post(state).status, 1);
    assert.ok(fs.existsSync(child));
  }
  const state = require('node:path').basename(child) + ':' + process.pid;
  assert.equal(post(state).status, 0);
  assert.ok(!fs.existsSync(child));
  assert.equal(post(state).status, 0);
});
