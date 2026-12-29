# blood-dav

A standalone WebDAV server in pure [Blood](https://github.com/anomalyco/blood) for macOS and Linux.

The goal is one native executable, zero external runtime dependencies and full [RFC 4918](https://www.rfc-editor.org/rfc/rfc4918.html) behavior on disk and in memory.

**Pre-release.** Track development in [the roadmap](https://github.com/blood-labs/blood-dav/issues/1) and on [integration](https://github.com/blood-labs/blood-dav/tree/integration). No release or compliance claim yet.

## Build from source

Install [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26) and its host build prerequisites. The external loopback tests use Python 3 and its standard library. With `blood` on your PATH, run these commands from the checkout.

```sh
make check
make release
./build/blood-dav --version
```

The compiler is pinned in `package.blood`. The first build fetches the official Blood XML package at the commit in `package.lock`. The release binary itself uses no Blood toolchain.

## Run locally

```sh
./build/blood-dav --memory --port 0
```

The process prints its URL after the OS picks a free port. In a second terminal, substitute the printed URL below.

```sh
curl -i -X PROPFIND -H 'Depth: 0' http://127.0.0.1:PORT/
```

Expect `207 Multi-Status` with a DAV collection at `/`. Send Ctrl-C to stop. Omit `--port` to use 8080.

### Current behavior

- Use `--memory` for disposable storage, or pass an existing directory to serve it. With no arguments the current directory is writable. Use `--read-only` to disallow mutations.
- Try PUT, GET, HEAD, MKCOL, COPY, MOVE and DELETE. Conditional writes check the ETag at commit. Use single byte ranges for reads. Use PROPFIND and PROPPATCH for properties, and LOCK and UNLOCK for shared or exclusive editing. Disk-backed properties live under the reserved `.blood-dav` directory. Locks last at most one hour without renewal and expire on restart.
- Only IPv4 loopback is supported. Use temporary test data in a dedicated directory. Local processes can write by default. Set `BLOOD_DAV_AUTH` to a temporary `username:password` pair to require Basic authentication. HTTP is unencrypted. Never reuse a real password.
- Disk PUT streams up to 8 GiB through a private stage for chunked requests and files larger than 1 MiB. Disk reads stream from an open descriptor. Other request bodies, including memory uploads, are capped at 16 MiB. Interrupt and terminate signals clean up uploads. A crash or power loss can leave unused staging files under `.blood-dav`. Each connection handles up to 100 requests within 30 seconds. Keep the served tree under exclusive control of one process. The path-based disk backend assumes other processes do not replace folders while it is running.

## Compatibility checks

See the [RFC 4918 matrix](docs/conformance.md), [client results and access boundaries](docs/clients.md) and [property recovery guide](docs/property-recovery.md).

The writable server implements the base DAV and locking methods and advertises `DAV: 1, 2`. Passing the standard Litmus groups is one check, not complete RFC coverage. To rerun the five groups against both backends with [Litmus 0.18](https://notroj.github.io/litmus/) installed, use the following commands.

```sh
make release
python3 tests/litmus_matrix.py build/blood-dav --json build/litmus.json
```

The runner uses new loopback servers with disposable roots. It records failures, skipped tests and unrun tests separately.

## Roadmap

| Phase | Exit criterion |
| --- | --- |
| [1. First exchange](https://github.com/blood-labs/blood-dav/issues/2) | Answer a real PROPFIND on loopback |
| [2. Transport and CLI](https://github.com/blood-labs/blood-dav/issues/3) | Bound request buffering, serve concurrent clients and stop predictably |
| [3. Storage](https://github.com/blood-labs/blood-dav/issues/4) | Run the same file and collection contract on disk and in memory |
| [4. Discovery and properties](https://github.com/blood-labs/blood-dav/issues/5) | Traverse collections and apply property changes atomically |
| [5. Conditions and locks](https://github.com/blood-labs/blood-dav/issues/6) | Preserve the winning write under contention and enforce lock tokens |
| [6. Interoperability](https://github.com/blood-labs/blood-dav/issues/7) | Check RFC 4918 classes 1–3, Litmus, desktop and sync clients |
| [7. Benchmarks and packaging](https://github.com/blood-labs/blood-dav/issues/8) | Publish reproducible comparisons and verify clean installs before release review |

### Performance goals

Aim for a stripped executable under 5 MB, archive under 2 MB, startup under 10 ms, shutdown under 5 ms and idle resident memory under 5 MB. These are targets. Compare correct operations against Apache, nginx, rclone, hacdias/webdav, dufs and WsgiDAV on matched configurations. Report short-lived CI runs separately from sustained transfers.
