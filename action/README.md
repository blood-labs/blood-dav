# Setup blood-dav

Give a GitHub Actions job its own in-memory WebDAV server. The next step gets a working loopback URL. The server stops and discards its files at the end of the job.

This action runs the [blood-dav v0.7.2 developer preview](https://github.com/blood-labs/blood-dav/releases/tag/v0.7.2). Use an isolated runner and disposable files. **Other processes on the runner can read and write the files.**

## Migrating from setup-blood-dav

Replace the old `uses: blood-labs/setup-blood-dav@…` line with `uses: blood-labs/blood-dav@v0.7.2`. Keep your step IDs, inputs and output references. The server and action now share a tag. Pin its exact commit for reproducible builds. Earlier setup tags remain unchanged. The original `setup-v0.7.1` action tag still starts a server and does not include install-only mode.

## Try it

Save this workflow as `.github/workflows/webdav.yml`. It uploads a text file and checks the downloaded bytes. The action needs no secrets, checkout or package installation.

```yaml
name: WebDAV round trip
on: [push]
permissions: {}
jobs:
  sync:
    runs-on: ubuntu-24.04
    steps:
      - uses: blood-labs/blood-dav@v0.7.2
        id: dav
      - name: Write and read a file
        env:
          DAV_URL: ${{ steps.dav.outputs.url }}
        run: |
          printf 'hello\n' > original.txt
          curl -fsS -T original.txt "${DAV_URL}notes.txt"
          curl -fsS "${DAV_URL}notes.txt" -o downloaded.txt
          cmp original.txt downloaded.txt
```

## Install only

Choose the default when the job needs a working endpoint. Choose `install-only` when the tests own the server lifecycle. For example, a sync suite may start one process per test, edit a disk collection concurrently, inspect request logs, simulate missing ETags or set a browser origin. Returning the binary lets tests use the existing CLI for those cases without duplicating every server option in the action.

```yaml
- uses: blood-labs/blood-dav@v0.7.2
  id: tools
  with:
    install-only: true
- name: Check the installed server
  env:
    BLOOD_DAV_BIN: ${{ steps.tools.outputs.binary }}
  run: '"$BLOOD_DAV_BIN" --version'
```

Leave authentication inputs unset. This mode returns `binary` and `version` only. It starts no listener, creates no certificate and leaves `PATH` alone. Use the quoted absolute path in later steps of the same job. Each invocation has a separate temporary installation. Stop any processes you start and clean up your own data before the job ends. The post step removes the installation and never signals a caller-owned process.

## What you get

| Output | Example | Meaning |
| --- | --- | --- |
| `binary` | `/tmp/blood-dav-…/blood-dav` | Executable path in install-only mode |
| `url` | `http://127.0.0.1:49152/` | Ready WebDAV root in server mode with a trailing slash |
| `version` | `v0.7.2` | Server release pinned by the action |
| `ca-file` | `…/ca.pem` | Public test CA path for this server in Basic mode |

Give each invocation a distinct step ID to run multiple servers in one job. Each starts empty on its own port. Read the URL from that step’s output. A client must run on the same host and in the same network namespace.

## Test authenticated requests

Anonymous HTTP is the default. To test Basic authentication over HTTPS, supply one disposable account.

```yaml
- uses: blood-labs/blood-dav@v0.7.2
  id: dav
  with:
    auth: basic
    username: reader
    password: example-only
- name: Check the authenticated root
  env:
    DAV_URL: ${{ steps.dav.outputs.url }}
    DAV_CA: ${{ steps.dav.outputs.ca-file }}
  run: |
    curl -fsS --cacert "$DAV_CA" -u reader:example-only \
      -X PROPFIND -H 'Depth: 0' "$DAV_URL"
```

Use synthetic values. Workflow inputs may be visible in runner logs. Both fields must be nonempty and single-line. Usernames cannot contain a colon. Supplying credentials without `auth: basic` fails.

This mode uses the runner’s `/usr/bin/openssl` to issue a one-day certificate for `127.0.0.1`. Pass the CA file directly to the test client. The action makes no system trust changes. It checks for a `401` without credentials and a verified `207` with Basic authentication before returning the URL. The server also offers Digest over HTTPS. [TLS is experimental](https://github.com/blood-labs/blood-dav/blob/v0.7.2/docs/authentication.md). Use disposable data on isolated runners only.

## Platforms and lifecycle

- Linux x86-64 and Arm64, and macOS 15+ on Apple Silicon. Tested runner labels are `ubuntu-24.04`, `ubuntu-24.04-arm` and `macos-15`.
- The runner supplies Node.js 24 for the action. It downloads one public archive, verifies its SHA-256, extracts the server with the system tar and verifies the executable against a [second pinned SHA-256](pins.json). No Blood compiler, npm dependencies or global install.
- The server binds to `127.0.0.1`. The action waits for a Depth 0 `PROPFIND` to return a WebDAV `207` response. It sets no job-wide environment variables.
- In server mode the post-job step checks the server process identity, stops it and removes the temporary directory. A runner crash or forced shutdown can skip post steps. Use ephemeral runners and read the [server safety notes](https://github.com/blood-labs/blood-dav/blob/v0.7.2/SECURITY.md).

Pin the action to a full commit SHA for repeatable workflows. Changes to the server version and its checksums ship together in an action release.

## Development

Run `node --test action/test/*.test.js` on a supported host with Node.js 24 and access to GitHub Releases. The [workflow](../.github/workflows/action.yml) also exercises the real GitHub step outputs, two concurrent servers and cleanup after both post hooks.

[MIT license](../LICENSE)
