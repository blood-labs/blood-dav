'use strict';

const assert = require('node:assert/strict');
const { checkRoot } = require('../server');

async function exercise(first, second) {
  assert.notEqual(first, second);
  const bytes = [Buffer.from('one\0'), Buffer.from('two\0')];
  const servers = [first, second];
  for (const url of servers) {
    assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/$/);
    await checkRoot(url);
  }
  const files = servers.map(url => url + 'notes.txt');
  const put = (file, data) => fetch(file, {
    method: 'PUT', headers: { 'If-None-Match': '*' }, body: data, signal: AbortSignal.timeout(5000),
  });
  await Promise.all(files.map(async (file, i) => {
    assert.equal((await put(file, bytes[i])).status, 201);
    assert.equal((await put(file, 'duplicate')).status, 412);
  }));
  for (const [i, file] of files.entries()) {
    const get = await fetch(file);
    assert.equal(get.status, 200);
    assert.deepEqual(Buffer.from(await get.arrayBuffer()), bytes[i]);
    assert.equal((await fetch(file, { method: 'DELETE' })).status, 204);
    assert.equal((await fetch(file)).status, 404);
  }
}

module.exports = { exercise };
