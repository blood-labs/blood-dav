'use strict';

const { spawn, spawnSync } = require('node:child_process');
const { openSync, closeSync, readFileSync, rmSync } = require('node:fs');
const { get: httpGet } = require('node:http');
const { get: httpsGet } = require('node:https');
const { join } = require('node:path');
const { setTimeout: sleep } = require('node:timers/promises');

const args = ['--memory', '--bind', '127.0.0.1', '--port', '0'];

function start(directory, tls) {
  const fd = openSync(join(directory, 'url'), 'wx', 0o600);
  // Keep the runner's orphan cleanup fallback, but no workflow secrets or
  // inherited BLOOD_DAV_* configuration. No open pipe must hold the step open.
  const env = { RUNNER_TRACKING_ID: process.env.RUNNER_TRACKING_ID };
  if (tls) {
    env.BLOOD_DAV_AUTH = tls.account;
    env.BLOOD_DAV_TLS_CERT = tls.cert;
    env.BLOOD_DAV_TLS_KEY = tls.key;
  }
  try {
    return spawn(join(directory, 'blood-dav'), args, {
      cwd: directory, detached: true, env, stdio: ['ignore', fd, 'ignore'],
    });
  } finally {
    closeSync(fd);
  }
}

function parseUrl(line, secure = false) {
  const match = /^(https?):\/\/127\.0\.0\.1:([1-9]\d{0,4})\/\n$/.exec(line);
  if (!match || match[1] !== (secure ? 'https' : 'http') || Number(match[2]) > 65535) {
    throw new Error('Invalid blood-dav loopback URL');
  }
  return line.trim();
}

function checkRoot(url, tls, challenge = false) {
  return new Promise((resolve, reject) => {
    const get = tls ? httpsGet : httpGet;
    const req = get(url, {
      ...(tls && { ca: readFileSync(tls.ca), rejectUnauthorized: true, auth: challenge ? undefined : tls.account }),
      method: 'PROPFIND', headers: { Depth: '0' }, agent: false,
      signal: AbortSignal.timeout(5000),
    }, res => {
      let xml = '';
      res.setEncoding('utf8');
      res.on('data', part => { xml += part; });
      res.on('error', reject);
      res.on('end', () => {
        if (challenge) {
          if (res.statusCode === 401) resolve();
          else reject(new Error('Expected an authentication challenge'));
        } else if (res.statusCode !== 207 || !xml.includes('DAV:') || !xml.includes('multistatus')) {
          reject(new Error('Expected a WebDAV multistatus response for /'));
        } else {
          resolve();
        }
      });
    });
    req.on('error', reject);
  });
}

async function ready(directory, child, tls) {
  const file = join(directory, 'url');
  for (let attempt = 0; attempt < 200; attempt++) {
    if (child.exitCode !== null || child.signalCode !== null) throw new Error('blood-dav exited during startup');
    const line = readFileSync(file, 'utf8');
    if (line.includes('\n')) {
      const url = parseUrl(line, Boolean(tls));
      if (tls) await checkRoot(url, tls, true);
      await checkRoot(url, tls);
      return url;
    }
    await sleep(25);
  }
  throw new Error('Timed out waiting for the blood-dav URL');
}

// A job can stop the server early. Never signal a new occupant of a saved PID.
// The executable path contains a unique directory for each invocation.
function ownsProcess(directory, pid) {
  // In the C locale ps escapes non-ASCII characters in the runner's path.
  const locale = process.platform === 'darwin' ? 'en_US.UTF-8' : 'C.UTF-8';
  const ps = spawnSync('/bin/ps', ['-ww', '-p', String(pid), '-o', 'command='], {
    encoding: 'utf8', env: { PATH: '/usr/bin:/bin', LC_ALL: locale },
  });
  if (ps.error) throw ps.error;
  if (ps.status === 1 && !ps.stdout.trim()) return false;
  if (ps.status !== 0) throw new Error('Could not check the server process');
  return ps.stdout.trim() === [join(directory, 'blood-dav'), ...args].join(' ');
}

async function stop(directory, pid) {
  if (pid && ownsProcess(directory, pid)) {
    try {
      process.kill(pid, 'SIGTERM');
    } catch (error) {
      if (error.code !== 'ESRCH') throw error;
    }
    for (let i = 0; ownsProcess(directory, pid); i++) {
      if (i >= 100) throw new Error('Timed out stopping blood-dav');
      await sleep(25);
    }
  }
  rmSync(directory, { recursive: true, force: true });
}

module.exports = { start, ready, stop, ownsProcess, parseUrl, checkRoot };
