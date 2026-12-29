# blood-dav 🩸

**A standalone WebDAV server in pure [Blood](https://github.com/anomalyco/blood) for macOS and Linux.** Serve a folder or start empty in memory. One native binary, no third-party runtime dependencies.

> **Development build · loopback only.** Use disposable files. By default, other local processes can read and write over plain HTTP. [Digest and TLS 1.3](docs/authentication.md) are experimental.

## Try it

Run from the repository root with [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26). See [Build from source](CONTRIBUTING.md#build-from-source) for prerequisites. The first build fetches three [locked packages](package.lock).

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

Blood-dav used **22–28% less server CPU than Apache** and completed the same workload in **74–83% less time than rclone**.

These are median results from [216 runs on GitHub Actions](https://github.com/blood-labs/blood-dav/actions/runs/52613602163). Each Ubuntu 24.04 runner tested the [blood-dav source from 6a0db19](https://github.com/blood-labs/blood-dav/commit/6a0db197e5a28bdaf3dccfec7eae83b9c76c64df), Apache 2.4.58 prefork (`-X`) and Ubuntu’s rclone v1.60.1-DEV in rotating order for 36 rounds.

Each run started a fresh server with an empty folder. The client sent 42 loopback HTTP requests to check readiness, write ten 4 KiB files, list them, read back every byte, delete them and verify removal.

**Full run** includes setup, shutdown and cleanup. **Ready** ends at the first verified PROPFIND. **Peak RSS** is the memory high-water mark recorded before shutdown. Lower times and memory are better. Values are medians unless marked p95.

### x86-64

| Benchmark | 🩸 **blood-dav** | Apache | rclone |
| :--- | ---: | ---: | ---: |
| Full run (ms) | **14.83** | 22.08 | 86.86 |
| Full run, p95 (ms) | **26.05** | 25.51 | 92.44 |
| Ready (ms) | **2.36** | 5.63 | 60.26 |
| Server CPU (ms) | **9.22** | 12.83 | 83.10 |
| Ready RSS (MiB) | **4.35** | 4.24 | 44.21 |
| Peak RSS (MiB) | **4.53** | 5.65 | 46.50 |
| Runs passed | **36/36** | 36/36 | 36/36 |

### Arm64

| Benchmark | 🩸 **blood-dav** | Apache | rclone |
| :--- | ---: | ---: | ---: |
| Full run (ms) | **18.83** | 23.17 | 72.56 |
| Full run, p95 (ms) | **22.00** | 24.71 | 78.37 |
| Ready (ms) | **2.04** | 4.97 | 46.69 |
| Server CPU (ms) | **10.30** | 13.23 | 65.70 |
| Ready RSS (MiB) | **3.54** | 3.80 | 41.72 |
| Peak RSS (MiB) | **3.73** | 5.14 | 43.93 |
| Runs passed | **36/36** | 36/36 | 36/36 |

[Tested revision and source](benchmarks/hosted/README.md) · [x86-64 samples](benchmarks/hosted/52613602163/x86_64.json) · [Arm64 samples](benchmarks/hosted/52613602163/arm64.json) · [Reproduce](benchmarks/ci.md)

On x86-64, Apache used less memory at readiness and had a lower p95. Two earlier [Apache event MPM runs](benchmarks/hosted/README.md#earlier-event-mpm-run) each had one shutdown failure on Arm64.

In [separate conditional write tests](benchmarks/hosted/README.md#conditional-writes), blood-dav passed all checks. Apache returned a weak ETag, so the driver skipped two checks. Ubuntu’s rclone accepted a stale overwrite.

These anonymous tests exclude installation, build time and TLS. Billing and bandwidth savings are unmeasured. The [M1 Pro](benchmarks/m1/README.md) and [M4](benchmarks/m4/6a0db19/README.md) performance tests used different workloads.

## WebDAV feature comparison

**Blood-dav and Apache each passed 19/19 trials** in the [seven-server M4 comparison](benchmarks/parity/README.md). All seven handled binary uploads and downloads, byte ranges, COPY and MOVE. Only blood-dav and Apache saved a custom property and returned its value on request.

| Check | 🩸 **blood-dav** | Apache | dufs | hacdias/webdav | nginx | rclone | WsgiDAV |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| List a folder | **Yes** | Yes | Yes | Yes | 405 | Yes | Yes |
| Save and read a custom property | **Yes** | Yes | No | No | 405 | No | No |
| Block writes without a lock token | **Yes** | Yes | No | Yes | Blocked | Yes | Yes |
| Allow two shared locks | **Yes** | Yes | No | 501 | 405 | 501 | Yes |
| Reject duplicate creation | **Yes** | Yes | Yes | Yes | No | No | Yes |
| Reject a stale edit | **5/5** | 5/5 | 5/5 | 5/5 | 0/5 | 0/5 | 0/5 |

These [disk tests](benchmarks/parity/m4.jsonl) used anonymous HTTP and blood-dav `c6ea8e6`. The last row counts stale writes rejected after a same-size edit. HTTP 405 and 501 indicate refusals. nginx refused the initial lock, blocking the write test. [Blood-dav `3299ba8`](benchmarks/parity/m1-3299ba8.jsonl) also passed 19/19 on an M1 Pro.

Blood-dav serves one folder or memory store on loopback. All accounts have the same permissions. [Other deployment options](docs/comparison.md) include per-user folders with hacdias/webdav, browser uploads with dufs and cloud storage with rclone.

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
