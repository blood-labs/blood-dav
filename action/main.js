'use strict';

const { once } = require('node:events');
const { credentials, identity } = require('./auth');
const { appendFileSync, mkdtempSync } = require('node:fs');
const { basename, isAbsolute, join } = require('node:path');
const { version, releaseFor, download, install } = require('./release');
const { start, ready, stop, ownsProcess } = require('./server');

async function main() {
  const { RUNNER_TEMP: temp, GITHUB_OUTPUT: output, GITHUB_STATE: state } = process.env;
  if (!temp || !isAbsolute(temp) || !output || !state) throw new Error('Missing GitHub Actions runner paths');
  const mode = process.env['INPUT_INSTALL-ONLY'] ?? 'false';
  if (!['true', 'false'].includes(mode)) throw new Error('install-only must be true or false');
  const account = credentials(process.env);
  if (mode === 'true' && account) throw new Error('install-only cannot be combined with authentication');
  if (/[\r\n]/.test(temp)) throw new Error('Expected a single-line runner path');
  const target = releaseFor(process.platform, process.arch);
  const archive = await download(target.url);
  const directory = mkdtempSync(join(temp, 'blood-dav-'));
  let child;
  try {
    const binary = install(directory, target, archive);
    const id = basename(directory);
    if (mode === 'true') {
      // The caller owns every process it starts. Record only our installation.
      appendFileSync(state, 'blood_dav=' + id + ':install\n');
      appendFileSync(output, 'binary=' + binary + '\nversion=' + version + '\n');
      return;
    }
    const tls = identity(directory, account);
    child = start(directory, tls);
    await once(child, 'spawn');
    appendFileSync(state, 'blood_dav=' + id + ':' + child.pid + '\n');
    const url = await ready(directory, child, tls);
    if (!ownsProcess(directory, child.pid)) throw new Error('Could not verify blood-dav process');
    if (tls) appendFileSync(output, 'ca-file=' + tls.ca + '\n');
    appendFileSync(output, 'url=' + url + '\nversion=' + version + '\n');
    console.log('blood-dav ' + version + ' ready at ' + url);
    child.unref();
  } catch (error) {
    // This handle still refers to our own child even if process inspection failed.
    if (child?.pid && child.exitCode === null && child.signalCode === null) {
      child.kill('SIGTERM');
      child.unref();
    }
    await stop(directory, child?.pid);
    throw error;
  }
}

main().catch(error => {
  console.error('Could not start blood-dav:', error.message);
  process.exitCode = 1;
});
