'use strict';

const { execFileSync } = require('node:child_process');
const { X509Certificate } = require('node:crypto');
const { readFileSync, writeFileSync, unlinkSync } = require('node:fs');
const { join } = require('node:path');

function credentials(env) {
  const { INPUT_AUTH: mode = 'anonymous', INPUT_USERNAME: user = '', INPUT_PASSWORD: pass = '' } = env;
  if (mode === 'anonymous' && !user && !pass) return;
  if (mode !== 'basic' || !user || !pass || user.includes(':') ||
      /[\x00-\x1f\x7f]/.test(user + pass)) {
    throw new Error('Use anonymous without credentials or basic with one test username and password');
  }
  return user + ':' + pass;
}

// Each invocation has its own trust root. Clients get only the public CA path.
function identity(directory, account) {
  if (!account) return;
  const openssl = (...args) => execFileSync('/usr/bin/openssl', args, {
    cwd: directory, env: { PATH: '/usr/bin:/bin' }, stdio: 'ignore', timeout: 15000,
  });
  // Set each subject in its own config so LibreSSL and OpenSSL agree.
  writeFileSync(join(directory, 'ca.cnf'), `[req]
prompt = no
distinguished_name = subject
[subject]
CN = blood-dav CI
[root]
basicConstraints = critical,CA:TRUE,pathlen:0
keyUsage = critical,keyCertSign
subjectKeyIdentifier = hash
`);
  writeFileSync(join(directory, 'tls.cnf'), `[req]
prompt = no
distinguished_name = subject
[subject]
CN = localhost
[leaf]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature
extendedKeyUsage = serverAuth
subjectAltName = DNS:localhost,IP:127.0.0.1
authorityKeyIdentifier = keyid
`);
  const req = ['req', '-sha256', '-new', '-newkey', 'ec', '-nodes',
    '-pkeyopt', 'ec_paramgen_curve:prime256v1', '-pkeyopt', 'ec_param_enc:named_curve'];
  openssl(...req, '-config', 'ca.cnf', '-x509', '-days', '1', '-extensions', 'root', '-keyout', 'ca.key', '-out', 'ca.pem');
  openssl(...req, '-config', 'tls.cnf', '-keyout', 'server.key', '-out', 'server.csr');
  openssl('x509', '-sha256', '-req', '-in', 'server.csr', '-CA', 'ca.pem', '-CAkey', 'ca.key',
    '-set_serial', '2', '-days', '1', '-extfile', 'tls.cnf', '-extensions', 'leaf', '-out', 'server.pem');
  unlinkSync(join(directory, 'ca.key'));
  const root = new X509Certificate(readFileSync(join(directory, 'ca.pem')));
  const leaf = new X509Certificate(readFileSync(join(directory, 'server.pem')));
  if (leaf.subject === root.subject || !leaf.checkIssued(root) || !leaf.verify(root.publicKey)) {
    throw new Error('Invalid loopback certificate issuer');
  }
  return { account, ca: join(directory, 'ca.pem'), cert: join(directory, 'server.pem'), key: join(directory, 'server.key') };
}

module.exports = { credentials, identity };
