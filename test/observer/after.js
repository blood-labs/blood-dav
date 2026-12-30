'use strict';

const { readdirSync, readFileSync } = require('node:fs');
const { join } = require('node:path');
const assert = require('node:assert/strict');
const { checkRoot } = require('../../server');

async function check() {
  const root = process.env.RUNNER_TEMP;
  const endpoints = JSON.parse(readFileSync(join(root, 'tested-urls.json'), 'utf8'));
  for (const url of endpoints) {
    assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/$/);
    await assert.rejects(checkRoot(url), { code: 'ECONNREFUSED' });
  }
  const before = JSON.parse(process.env.STATE_before);
  const remaining = readdirSync(root).filter(n => /^blood-dav-/.test(n) && !before.includes(n));
  assert.deepEqual(remaining, []);
  console.log('Both ports refused connections and both temporary server directories are gone.');
}

check().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
