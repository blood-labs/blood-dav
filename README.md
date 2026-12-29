# blood-dav 🩸

**A standalone WebDAV server in pure [Blood](https://github.com/anomalyco/blood) for macOS and Linux.** Serve a folder or start empty in memory. One native binary, zero external runtime dependencies.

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

[Hosted run](https://github.com/blood-labs/blood-dav/actions/runs/52613602163) · [Tested commit](https://github.com/blood-labs/blood-dav/commit/87436633b8a9905fa91ffe70488386e1760e4810) · [x86-64 samples](benchmarks/hosted/52613602163/x86_64.json) · [Arm64 samples](benchmarks/hosted/52613602163/arm64.json) · [Reproduce](benchmarks/ci.md)

Each Ubuntu 24.04 runner tested the three servers in rotating order for 36 rounds. Each test used a fresh disk folder and 42 loopback HTTP requests to check readiness, write ten 4 KiB files, list them, verify every byte, delete them and confirm removal.

**Ready** measures launch through a valid PROPFIND response. **Total** covers setup through shutdown and cleanup. Times are in ms, server RSS in MiB. Values are medians except p95 and failure counts.

| Runner | Server | Ready | Total p50 / p95 | Server CPU | RSS ready / peak | Failed |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| x86-64 | **blood-dav** | 2.36 | **14.83** / 26.05 | 9.22 | 4.35 / 4.53 | 0 |
| x86-64 | Apache | 5.63 | 22.08 / 25.51 | 12.83 | 4.24 / 5.65 | 0 |
| x86-64 | rclone | 60.26 | 86.86 / 92.44 | 83.10 | 44.21 / 46.50 | 0 |
| Arm64 | **blood-dav** | 2.04 | **18.83** / 22.00 | 10.30 | 3.54 / 3.73 | 0 |
| Arm64 | Apache | 4.97 | 23.17 / 24.71 | 13.23 | 3.80 / 5.14 | 0 |
| Arm64 | rclone | 46.69 | 72.56 / 78.37 | 65.70 | 41.72 / 43.93 | 0 |

Compared with Apache 2.4.58 prefork `-X`, blood-dav used **22–28% less server CPU** and finished **4.3–7.3 ms sooner** per fixture at the median. Apache used less memory at readiness and had a lower p95 on x86-64. In [two earlier Arm64 runs](benchmarks/hosted/README.md) with Apache’s event module, one Apache process per run failed during shutdown.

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

[Design notes](https://gist.github.com/eonist/e1b8f7e355242fb9f64d76b39e3b8a2c) · [Roadmap](https://github.com/blood-labs/blood-dav/issues/1) · [Build snapshots](scripts/README.md) · [Contributing](CONTRIBUTING.md)
