# blood-dav 🩸

**A standalone WebDAV server in pure [Blood](https://github.com/anomalyco/blood) for macOS and Linux.** Serve a folder or start empty in memory. One native binary, no third-party runtime dependencies.

> **Private prerelease · loopback only.** Use disposable files. By default, other local processes can read and write over plain HTTP. [Digest and TLS 1.3](docs/authentication.md) are experimental.

## Try it

Run from the repo root with [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26). The first build fetches [first-party packages](package.lock).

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

In [216 runs on GitHub Actions](https://github.com/blood-labs/blood-dav/actions/runs/52613602163), blood-dav used **22–28% less server CPU** than Apache and finished **4.3–7.3 ms sooner** at the median.

Each server started with an empty folder and handled 42 requests over loopback. The client wrote ten 4 KiB files, listed them, read back every byte, deleted the files and checked they were gone. The three servers rotated through 36 rounds per Ubuntu 24.04 runner.

**Lower is better** for time and memory. Bold marks blood-dav. Times and memory are medians unless marked p95. A full run includes setup, shutdown and cleanup. Ready ends at the first verified PROPFIND.

### x86-64

| Benchmark | 🩸 blood-dav | Apache | rclone |
| :--- | ---: | ---: | ---: |
| Full run (ms) | **14.83** | 22.08 | 86.86 |
| Full run, p95 (ms) | **26.05** | 25.51 | 92.44 |
| Ready (ms) | **2.36** | 5.63 | 60.26 |
| Server CPU (ms) | **9.22** | 12.83 | 83.10 |
| Ready RSS (MiB) | **4.35** | 4.24 | 44.21 |
| Peak RSS (MiB) | **4.53** | 5.65 | 46.50 |
| Runs passed | **36/36** | 36/36 | 36/36 |

### Arm64

| Benchmark | 🩸 blood-dav | Apache | rclone |
| :--- | ---: | ---: | ---: |
| Full run (ms) | **18.83** | 23.17 | 72.56 |
| Full run, p95 (ms) | **22.00** | 24.71 | 78.37 |
| Ready (ms) | **2.04** | 4.97 | 46.69 |
| Server CPU (ms) | **10.30** | 13.23 | 65.70 |
| Ready RSS (MiB) | **3.54** | 3.80 | 41.72 |
| Peak RSS (MiB) | **3.73** | 5.14 | 43.93 |
| Runs passed | **36/36** | 36/36 | 36/36 |

[Measured commit](https://github.com/blood-labs/blood-dav/commit/87436633b8a9905fa91ffe70488386e1760e4810) · [x86-64 samples](benchmarks/hosted/52613602163/x86_64.json) · [Arm64 samples](benchmarks/hosted/52613602163/arm64.json) · [Reproduce](benchmarks/ci.md)

Apache 2.4.58 prefork (`-X`) used less memory at readiness and had a lower p95 on x86-64. Two earlier [Apache event runs](benchmarks/hosted/README.md) each had one shutdown failure on Arm64.

blood-dav passed the separate conditional write checks. Apache returned a weak ETag, so two checks were skipped. Ubuntu’s rclone v1.60.1-DEV accepted a stale overwrite and changed the stored bytes.

The anonymous tests exclude installation, build time and TLS. Billing and bandwidth savings are unmeasured. The [M1 Pro tests](benchmarks/m1/README.md) and [seven-server M4 comparison](benchmarks/m4/6a0db19/README.md) used different workloads.

## What works today

Both backends support byte ranges, atomic property updates and shared or exclusive locks. When [two clients](tests/files.py) save against the same ETag with `If-Match`, one gets `412`. Locks expire on restart. PUT limits are 8 GiB on disk and 16 MiB in memory.

Writable servers advertise `DAV: 1, 2, 3` for [base WebDAV and locking](https://www.rfc-editor.org/rfc/rfc4918.html#section-18). Read-only servers omit the header. Set `BLOOD_DAV_EXPERIMENTAL_CLASSES=0` to disable it for diagnostics.

Both backends passed [106/106 default Litmus cases](docs/conformance.md). [Client tests](docs/clients.md) cover rclone, Cyberduck CLI and macOS mounts. Swift `URLSession` authenticated with Basic over trusted HTTPS. Its Digest-only HTTP requests returned `401`.

## Run the checks

Tests use Python 3. The TLS check uses OpenSSL to create temporary certificates. Install [Litmus 0.18](https://github.com/notroj/litmus) separately for the last command.

```sh
make check
make check-tls
python3 tests/litmus_matrix.py build/blood-dav --json build/litmus.json
```

[Design notes](https://gist.github.com/eonist/e1b8f7e355242fb9f64d76b39e3b8a2c) · [Roadmap](https://github.com/blood-labs/blood-dav/issues/1) · [Build snapshots](scripts/README.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
