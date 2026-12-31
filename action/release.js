'use strict';

const { execFileSync } = require('node:child_process');
const { createHash } = require('node:crypto');
const { writeFileSync } = require('node:fs');
const { join } = require('node:path');
const { setTimeout: sleep } = require('node:timers/promises');

// Update the tag and all three archive digests together after release testing.
const version = 'v0.7.0';
const releases = new Map([
  ['linux-x64', ['x86_64-linux-musl', 'fea74a0a7c1aa90232567d7a6af1577d0a4ca5f2fd5810aeeaf3ef4f9951215b']],
  ['linux-arm64', ['aarch64-linux-musl', '7191b5a8b1cde0890c01b91d7c22123f83d806b2e4eb24f50ae3dac77469b0bf']],
  ['darwin-arm64', ['macos-arm64', 'c8520639f87fe9b7c69a430480b14c19eb4237ada42df280d9a3a12867cda14a']],
]);

function releaseFor(platform, arch) {
  const row = releases.get(platform + '-' + arch);
  if (!row) throw new Error('Unsupported runner. Use Linux x64 or Arm64, or macOS 15+ on Apple Silicon.');
  const [target, sha256] = row;
  const name = 'blood-dav-' + version + '-' + target;
  const url = 'https://github.com/blood-labs/blood-dav/releases/download/' + version + '/' + name + '.tar.gz';
  return { name, url, sha256 };
}

async function download(url) {
  for (let attempt = 1; ; attempt++) {
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(30000) });
      if (!response.ok) {
        await response.body?.cancel();
        throw new Error('GitHub returned HTTP ' + response.status);
      }
      const chunks = [];
      let bytes = 0;
      for await (const chunk of response.body) {
        bytes += chunk.length;
        if (bytes > 4 * 1024 * 1024) throw new Error('Unexpected archive size');
        chunks.push(chunk);
      }
      return Buffer.concat(chunks);
    } catch (error) {
      if (attempt === 3) throw error;
      await sleep(attempt * 1000);
    }
  }
}

function install(directory, release, archive) {
  if (createHash('sha256').update(archive).digest('hex') !== release.sha256) {
    throw new Error('SHA-256 mismatch for ' + release.name);
  }
  // Extract just this member to stdout. Never unpack file paths from the tarball.
  const binary = execFileSync('/usr/bin/tar', ['-xzOf', '-', release.name + '/blood-dav'], {
    input: archive, maxBuffer: 8 * 1024 * 1024, env: { PATH: '/usr/bin:/bin' },
  });
  const path = join(directory, 'blood-dav');
  writeFileSync(path, binary, { mode: 0o700, flag: 'wx' });
  return path;
}

module.exports = { version, releaseFor, download, install };
