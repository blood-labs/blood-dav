'use strict';

const { execFileSync } = require('node:child_process');
const { createHash } = require('node:crypto');
const { writeFileSync } = require('node:fs');
const { join } = require('node:path');
const { setTimeout: sleep } = require('node:timers/promises');

// A server release is immutable. Keep its archive hashes in the action
// checkout so installation never trusts a checksum fetched at run time.
const { version, archives, binaries } = require('./pins.json');
const targets = new Map([
  ['linux-x64', 'x86_64-linux-musl'],
  ['linux-arm64', 'aarch64-linux-musl'],
  ['darwin-arm64', 'macos-arm64'],
]);

function releaseFor(platform, arch) {
  const target = targets.get(platform + '-' + arch);
  if (!target) throw new Error('Unsupported runner. Use Linux x64 or Arm64, or macOS 15+ on Apple Silicon.');
  const sha256 = archives[target];
  const name = 'blood-dav-' + version + '-' + target;
  const url = 'https://github.com/blood-labs/blood-dav/releases/download/' + version + '/' + name + '.tar.gz';
  return { name, url, sha256, binarySha256: binaries[target] };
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
  if (createHash('sha256').update(binary).digest('hex') !== release.binarySha256) {
    throw new Error('Executable SHA-256 mismatch for ' + release.name);
  }
  const path = join(directory, 'blood-dav');
  writeFileSync(path, binary, { mode: 0o700, flag: 'wx' });
  return path;
}

module.exports = { version, releaseFor, download, install };
