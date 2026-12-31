'use strict';

const { version } = require('../pins.json');

const { test } = require('node:test');
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const https = require('node:https');
const { tmpdir } = require('node:os');
const { join } = require('node:path');

const username = 'fixture-reader';
const password = 'fixture-only-4321';
const token = Buffer.from(username + ':' + password).toString('base64');
const inputs = { INPUT_AUTH: 'basic', INPUT_USERNAME: username, INPUT_PASSWORD: password };
const main = join(__dirname, '..', 'main.js');
const post = join(__dirname, '..', 'post.js');

function fixture(t) {
  const root = fs.mkdtempSync(join(tmpdir(), 'blood-dav auth-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const output = join(root, 'output');
  const state = join(root, 'state');
  function run(args, env) {
    const result = spawnSync(process.execPath, args, {
      env: { ...process.env, RUNNER_TEMP: root, GITHUB_OUTPUT: output, GITHUB_STATE: state, ...env },
      encoding: 'utf8', timeout: 120000,
    });
    if (result.error) throw result.error;
    const logs = result.stdout.replace(/^::add-mask::.*$/gm, '') + result.stderr;
    const files = [output, state].filter(f => fs.existsSync(f));
    for (const text of [logs, ...files.map(f => fs.readFileSync(f, 'utf8'))]) {
      assert.ok(!text.includes(password) && !text.includes(token), 'Unexpected credential in action output');
    }
    return result;
  }
  return { root, output, state, run };
}

test('invalid authentication settings fail before downloading the server', t => {
  const { root, run } = fixture(t);
  const guard = 'global.fetch = () => process.exit(90); require(process.argv[1])';
  for (const invalid of [
    { INPUT_AUTH: 'unknown' }, { INPUT_AUTH: 'anonymous' },
    { INPUT_USERNAME: '' }, { INPUT_PASSWORD: '' },
    { INPUT_USERNAME: 'a:b' }, { INPUT_PASSWORD: 'a\nb:c' },
  ]) {
    const result = run(['-e', guard, main], { ...inputs, ...invalid });
    assert.equal(result.status, 1, result.stderr);
    assert.match(result.stderr, /username and password/);
    assert.deepEqual(fs.readdirSync(root), []);
  }
});

function request(url, ca, method, headers = {}, body) {
  return new Promise((resolve, reject) => {
    const req = https.request(url, {
      ca, method, headers, agent: false, rejectUnauthorized: true, signal: AbortSignal.timeout(5000),
    }, res => {
      const chunks = [];
      res.on('data', part => chunks.push(part));
      res.on('error', reject);
      res.on('end', () => resolve({ status: res.statusCode, body: Buffer.concat(chunks) }));
    });
    req.on('error', reject);
    req.end(body);
  });
}

test('Basic requires verified HTTPS and the fixture credentials, and cleans up after use', async t => {
  const { root, output, state, run } = fixture(t);
  const result = run([main], inputs);
  assert.equal(result.status, 0, result.stderr);
  const saved = fs.readFileSync(state, 'utf8').trim().split('=')[1];
  let url, ca;
  try {
    const out = Object.fromEntries(fs.readFileSync(output, 'utf8').trim().split('\n').map(l => l.split('=')));
    url = out.url;
    assert.match(url, /^https:\/\/127\.0\.0\.1:\d+\/$/);
    assert.equal(out.version, version);
    ca = fs.readFileSync(out['ca-file']);
    await assert.rejects(request(url, [], 'GET'), /certificate|issuer/i);
    const headers = { Depth: '0' };
    assert.equal((await request(url, ca, 'PROPFIND', headers)).status, 401);
    const wrong = Buffer.from(username + ':incorrect').toString('base64');
    assert.equal((await request(url, ca, 'PROPFIND', { ...headers, Authorization: 'Basic ' + wrong })).status, 401);
    const auth = { Authorization: 'Basic ' + token };
    const listing = await request(url, ca, 'PROPFIND', { ...headers, ...auth });
    assert.equal(listing.status, 207);
    assert.match(listing.body.toString(), /multistatus/);
    const bytes = Buffer.from('fixture\0');
    const file = url + 'notes.txt';
    assert.equal((await request(file, ca, 'PUT', { ...auth, 'Content-Length': bytes.length }, bytes)).status, 201);
    assert.equal((await request(file, ca, 'GET')).status, 401);
    const read = await request(file, ca, 'GET', auth);
    assert.equal(read.status, 200);
    assert.deepEqual(read.body, bytes);
  } finally {
    const stopped = run([post], { STATE_blood_dav: saved });
    assert.equal(stopped.status, 0, stopped.stderr);
  }
  await assert.rejects(request(url, ca, 'GET'), { code: 'ECONNREFUSED' });
  assert.deepEqual(fs.readdirSync(root).sort(), ['output', 'state']);
});
