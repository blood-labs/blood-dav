# blood-dav 🩸

**A standalone WebDAV server in pure [Blood](https://github.com/anomalyco/blood) for macOS and Linux.** Serve a folder or start empty in memory. One native binary, no third-party runtime dependencies.

> **Experimental developer preview · loopback only.** Use disposable files. By default, other local processes can read and write over plain HTTP. [Digest and TLS 1.3](docs/authentication.md) are experimental.

## Try it

**[Download v0.1.0](https://github.com/blood-labs/blood-dav/releases/tag/v0.1.0)** for Apple Silicon or Linux (x86-64 and Arm64). Verify the archive against `SHA256SUMS`, extract it and run `./blood-dav --memory` from the extracted folder. The macOS build has an ad hoc signature and is not notarized.

To [build from source](CONTRIBUTING.md#build-from-source), run these commands from the repository root with [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26). The first build fetches three [locked packages](package.lock).

```sh
make release
./build/blood-dav --memory
```

When the URL appears, open another terminal. Save a note, then try to create another at the same path.

```sh
dav=http://127.0.0.1:8080
printf 'first\n' | curl -fsS -T - "$dav/note.txt"
curl -si -X PUT -H 'If-None-Match: *' -d 'second' "$dav/note.txt"
curl -fsS "$dav/note.txt"
curl -si -X PROPFIND -H 'Depth: 1' "$dav/"
```

The second PUT returns **412 Precondition Failed**. GET still prints `first`. Look for `/note.txt` in the **207 Multi-Status** listing. Ctrl-C discards the in-memory files.

| Start with | Command |
| --- | --- |
| An existing folder | `./build/blood-dav ./documents` |
| The same folder, read-only | `./build/blood-dav ./documents --read-only` |
| A fresh server per CI worker on a free port | `./build/blood-dav --memory --port 0` |

With no arguments, blood-dav serves the current directory read/write. Keep other processes from changing the folder. On Linux use a case-sensitive filesystem. The server reserves `.blood-dav` for staging and [recovery](docs/property-recovery.md).

## GitHub Actions benchmark

Blood-dav used **18–25% less server CPU than Apache** and completed the same workload in **73–82% less time than rclone**.

These percentages compare medians from [216 runs on GitHub Actions](https://github.com/blood-labs/blood-dav/actions/runs/52619156088). Each runner tested [blood-dav source `3299ba8`](https://github.com/blood-labs/blood-dav/commit/3299ba8242467aa17cc9a16206ce4e4133047b08), Apache 2.4.58 prefork (`-X`) and Ubuntu’s rclone v1.60.1-DEV in rotating order for 36 rounds.

Both runners used Ubuntu 24.04.5 LTS and ext4. RAM is the memory visible to Linux.

- [x86-64](benchmarks/hosted/52619156088/x86_64-runner.json) · `ubuntu-24.04` · Intel Xeon 6973P-C · 2 vCPUs · 7.75 GiB RAM
- [Arm64](benchmarks/hosted/52619156088/arm64-runner.json) · `ubuntu-24.04-arm` · Neoverse-N2 · 2 vCPUs · 7.72 GiB RAM

Each run started a fresh server with an empty folder. The client sent 42 loopback HTTP requests to check readiness, write ten 4 KiB files, list them, read back every byte, delete them and verify removal.

**Full run** includes setup, shutdown and cleanup. **Ready** ends at the first verified PROPFIND. **Peak RSS** is the memory high-water mark recorded before shutdown. Lower times and memory are better. Values are medians unless marked p95.

### x86-64

| Benchmark | 🩸 **blood-dav** | Apache | rclone |
| :--- | ---: | ---: | ---: |
| Full run (ms) | **10.95** | 16.35 | 60.71 |
| Full run, p95 (ms) | **12.16** | 20.77 | 71.96 |
| Ready (ms) | **1.45** | 3.74 | 41.05 |
| Server CPU (ms) | **6.69** | 8.91 | 56.42 |
| Ready RSS (MiB) | **4.30** | 4.23 | 44.16 |
| Peak RSS (MiB) | **4.54** | 5.65 | 46.45 |
| Runs passed | **36/36** | 36/36 | 36/36 |

### Arm64

| Benchmark | 🩸 **blood-dav** | Apache | rclone |
| :--- | ---: | ---: | ---: |
| Full run (ms) | **20.37** | 24.41 | 75.27 |
| Full run, p95 (ms) | **24.51** | 29.18 | 112.58 |
| Ready (ms) | **2.09** | 5.16 | 47.08 |
| Server CPU (ms) | **11.23** | 13.77 | 67.66 |
| Ready RSS (MiB) | **3.57** | 3.80 | 41.75 |
| Peak RSS (MiB) | **3.76** | 5.14 | 43.95 |
| Runs passed | **36/36** | 36/36 | 36/36 |

[Tested merge `a9dc3f8` and source](benchmarks/hosted/README.md) · [x86-64 samples](benchmarks/hosted/52619156088/x86_64.json) · [Arm64 samples](benchmarks/hosted/52619156088/arm64.json) · [Reproduce](benchmarks/ci.md)

Apache used slightly less memory at readiness on x86-64 (4.23 vs 4.30 MiB). It also had a lower x86-64 p95 in the [previous prefork run](benchmarks/hosted/README.md#earlier-prefork-run). Two earlier [Apache event MPM runs](benchmarks/hosted/README.md#earlier-event-mpm-run) each had one shutdown failure on Arm64.

In [separate conditional write tests](benchmarks/hosted/README.md#conditional-writes), blood-dav passed all checks. Apache returned a weak ETag, so the driver skipped two checks. Ubuntu’s rclone accepted a stale overwrite.

These anonymous tests exclude installation, build time and TLS. Billing and bandwidth savings are unmeasured. The [M1 Pro](benchmarks/m1/README.md) and [M4](benchmarks/m4/6a0db19/README.md) performance tests used different workloads.

## WebDAV feature comparison

**Blood-dav and Apache each passed 19/19 trials** in the [seven-server M4 comparison](benchmarks/parity/README.md). All seven handled binary uploads and downloads, byte ranges, COPY and MOVE. Only blood-dav and Apache saved a custom property and returned its value on request.

| Feature | 🩸 **blood-dav** | Apache | dufs | hacdias/webdav | nginx | rclone | WsgiDAV |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| List a folder with PROPFIND | **Yes** | Yes | Yes | Yes | 405 | Yes | Yes |
| Save and read a custom property | **Yes** | Yes | No | No | 405 | No | No |
| Block writes without a lock token | **Yes** | Yes | No | Yes | Blocked | Yes | Yes |
| Allow two shared locks | **Yes** | Yes | No | 501 | 405 | 501 | Yes |
| Reject duplicate creation | **Yes** | Yes | Yes | Yes | No | No | Yes |
| Reject a stale edit | **5/5** | 5/5 | 5/5 | 5/5 | 0/5 | 0/5 | 0/5 |
| Listen beyond localhost¹ | **No** | Yes | Yes | Yes | Yes | Yes | Yes |
| Show an HTML folder listing¹ | **No** | Yes | Yes | Yes | Yes | Yes | Yes |

¹ These [documented options](docs/comparison.md#documented-deployment-options) may require configuration. [Apache](https://httpd.apache.org/docs/2.4/mod/mod_autoindex.html) and [nginx](https://nginx.org/en/docs/http/ngx_http_autoindex_module.html) use separate modules for HTML listings.

The first six rows show [M4 disk tests](benchmarks/parity/m4-3299ba8.jsonl) over anonymous HTTP with blood-dav `3299ba8`. Fractions count stale writes rejected after a same-size edit. HTTP 405 and 501 indicate refusals. nginx refused the initial lock, blocking the write test. [Blood-dav `3299ba8`](benchmarks/parity/m1-3299ba8.jsonl) also passed 19/19 on an M1 Pro.

**For local CI**, run `./build/blood-dav --memory --port 0` in each worker. Each process gets its own empty store and a free port.

**For shared storage**, blood-dav is limited to loopback and gives all accounts the same permissions. [Other servers](docs/comparison.md) offer per-user folders (hacdias/webdav), browser uploads (dufs) and cloud storage (rclone).

## What works today

Both backends support byte ranges, atomic property updates and shared or exclusive locks. When [two clients](tests/files.py) save against the same ETag with `If-Match`, one gets `412`. Locks expire on restart. PUT limits are 8 GiB on disk and 16 MiB in memory.

Writable servers advertise `DAV: 1, 2, 3` for [base WebDAV and locking](https://www.rfc-editor.org/rfc/rfc4918.html#section-18). Read-only servers omit the header. Set `BLOOD_DAV_EXPERIMENTAL_CLASSES=0` to disable it for diagnostics.

Both backends passed [106/106 default Litmus cases](docs/conformance.md). [Client tests](docs/clients.md) cover rclone, Cyberduck CLI and macOS mounts. Swift `URLSession` authenticated with Basic over trusted HTTPS. Its Digest-only HTTP requests returned `401`.

## Run the checks

Tests use Python 3. The TLS check uses OpenSSL to create temporary certificates. Install [Litmus 0.18](https://github.com/notroj/litmus) separately for the last command.

```sh
make check
make check-release
python3 tests/litmus_matrix.py build/blood-dav --json build/litmus.json
```

[Design notes](https://gist.github.com/eonist/e1b8f7e355242fb9f64d76b39e3b8a2c) · [Roadmap](https://github.com/blood-labs/blood-dav/issues/1) · [Build snapshots](scripts/README.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
