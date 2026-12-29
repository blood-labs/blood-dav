# blood-dav 🩸

**A standalone WebDAV server in pure [Blood](https://github.com/anomalyco/blood) for macOS and Linux.** Serve a folder or start empty in memory. One native binary, no third-party runtime dependencies.

In a [42-request CI benchmark](#github-actions-benchmark), blood-dav used **18–25% less server CPU time than Apache** and finished in **73–82% less time than rclone** across two Ubuntu runners.

[Try it](#try-it) · [Why blood-dav?](#why-blood-dav) · [Compare servers](#webdav-feature-comparison) · [GitHub Actions benchmark](#github-actions-benchmark)

> [!WARNING]
> **Experimental developer preview.** Use disposable data on an isolated machine. Local processes can read and write anonymously over plain HTTP by default. [TLS 1.3](docs/authentication.md) is experimental and unaudited.

**v0.1.0** serves only `127.0.0.1` and has no browser CORS support. The **source build** keeps those defaults and adds two options.

- **Web apps** can use [CORS for trusted origins](docs/authentication.md#browser-access-with-cors).
- **Other devices** can connect to [one private IPv4 address](docs/authentication.md#choose-a-listener) with HTTPS and authentication.

## Try it

**[Download v0.1.0](https://github.com/blood-labs/blood-dav/releases/tag/v0.1.0)** for macOS 15+ (Apple Silicon) or Linux (x86-64, Arm64). Verify the archive against `SHA256SUMS`, then run the binary from the extracted folder.

```sh
./blood-dav --memory
```

**Or [build from source](CONTRIBUTING.md#build-from-source)** in the repository root with [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26). The first build fetches three [locked packages](package.lock).

```sh
make release && ./build/blood-dav --memory
```

Wait for the server to print its URL. If port 8080 is busy, add `--port 0` and use the printed port below. **In a second terminal**, try creating the same note twice with curl.

```sh
dav=http://127.0.0.1:8080
printf 'first\n' | curl -fsS -T - "$dav/note.txt"
curl -sSi -X PUT -H 'If-None-Match: *' -d 'second' "$dav/note.txt"
curl -fsS "$dav/note.txt"
curl -sSi -X PROPFIND -H 'Depth: 1' "$dav/"
```

The second `PUT` returns **412 Precondition Failed** because the file exists. `GET` still prints `first`. The **207 Multi-Status** listing includes `/note.txt`. Press Ctrl-C in the first terminal to discard the files.

For disk storage, replace `--memory` with a dedicated test folder you’ve created, such as `./test-files`. Add `--read-only` to block writes. **With no arguments, blood-dav serves the current directory read/write.**

<details>
<summary>Storage limits, client settings and macOS notes</summary>

- **Storage.** Each `PUT` can send up to 8 GiB on disk or 16 MiB in memory. Both support byte ranges and atomic property updates. Locks expire on restart.
- **Disk.** Keep other processes from changing the folder. Use a case-sensitive filesystem on Linux. The server reserves `.blood-dav` for staging and [recovery](docs/property-recovery.md).
- **Discovery.** Writable roots advertise `DAV: 1, 2, 3` for [base WebDAV and locking](https://www.rfc-editor.org/rfc/rfc4918.html#section-18). Read-only roots omit that header. Set `BLOOD_DAV_EXPERIMENTAL_CLASSES=0` to disable it for diagnostics.
- **Accounts.** All users share one root and the same permissions. [Digest authentication](docs/authentication.md) is experimental. Swift `URLSession` used Basic over trusted HTTPS. [Digest-only HTTP returned `401`](docs/clients.md#swift-and-authentication).
- **macOS.** The [preview binary](https://github.com/blood-labs/blood-dav/releases/tag/v0.1.0) has an ad hoc signature and has not been notarized.

</details>

## Why blood-dav?

- **One server per test.** `--memory --port 0` gives each CI worker an empty store and a free port. Each process prints its URL.
- **Conflict detection.** When [two clients](docs/clients.md#two-editors) save different edits with `If-Match` and the same ETag, one succeeds and the other gets `412`.
- **Client compatibility.** [rclone, Cyberduck CLI and macOS WebDAV mounts](docs/clients.md) worked on disk and in memory. Both modes passed [106/106 default Litmus tests](docs/conformance.md#release-check-for-v010).

## WebDAV feature comparison

All seven servers handled file transfers and returned ETags. **Only four rejected every stale save** in the [disk tests](benchmarks/parity/README.md#what-the-checks-establish) — blood-dav, dufs, hacdias/webdav and Apache.

### What clients could do

[19 trials per server](docs/comparison.md#measured-behavior) · ✅ Passed · ❌ Failed · 🟡 Mixed results · Off = optional feature disabled

| Feature | 🩸**blood-dav** | [rclone](https://github.com/rclone/rclone) | [nginx](https://github.com/nginx/nginx) | [dufs](https://github.com/sigoden/dufs) | [hacdias/webdav](https://github.com/hacdias/webdav) | [Apache](https://github.com/apache/httpd) | [WsgiDAV](https://github.com/mar10/wsgidav) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| File transfers | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Folder listings | ✅ | ✅ | ❌ | ✅ | ✅ | ✅ | ✅ |
| Copy and move | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Byte ranges | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Custom properties | ✅ | ❌ | ❌ | ❌ | ❌ | ✅ | [Off](docs/comparison.md#wsgidav) |
| Exclusive locks | ✅ | ✅ | ❌ | ❌ | ✅ | ✅ | ✅ |
| Conflict detection | ✅ | ❌ | ❌ | ✅ | ✅ | ✅ | 🟡 |

**Conflict detection** covers duplicate creates and stale saves after an immediate, same-size edit. WsgiDAV blocked duplicate creates but reused the ETag in all five edits. [Timing can change the result.](docs/comparison.md#measured-behavior)

### Deployment options

[Documented settings](docs/comparison.md#documented-deployment-options) · ✅ Available · ❌ Unavailable in the release · Helper = external program

| Feature | 🩸**blood-dav** | [rclone](https://github.com/rclone/rclone) | [nginx](https://github.com/nginx/nginx) | [dufs](https://github.com/sigoden/dufs) | [hacdias/webdav](https://github.com/hacdias/webdav) | [Apache](https://github.com/apache/httpd) | [WsgiDAV](https://github.com/mar10/wsgidav) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Password login | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| HTTPS | [🧪](docs/authentication.md) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Read-only DAV | ✅ | ✅ | ❌ | ✅ | ✅ | ✅ | ✅ |
| LAN access | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Per-user folders | ❌ | [Helper](docs/comparison.md#rclone) | ✅ | ✅ | ✅ | ✅ | ✅ |
| Browser CORS | ❌ | ✅ | Manual | ✅ | ✅ | Manual | ✅ |

🧪 **blood-dav v0.1.0** has experimental TLS and shares one local folder across accounts. The source build adds [private IPv4](docs/authentication.md#choose-a-listener) and [CORS](docs/authentication.md#browser-access-with-cors). Apache and nginx need manual CORS configuration. [Origin and credential support varies.](docs/comparison.md#documented-deployment-options)

[Versions and sources](docs/comparison.md#versions-and-sources) · [Peer order](docs/comparison.md#column-order) · [Client tests](docs/clients.md) · [WebDAV conformance](docs/conformance.md)

## GitHub Actions benchmark

Each of [216 runs](https://github.com/blood-labs/blood-dav/actions/runs/52619156088) started a fresh server with an empty folder on disk. The client sent 42 anonymous HTTP requests over loopback to check readiness, write ten 4 KiB files, list them, read every byte back and verify deletion.

**Full run** includes setup, shutdown and cleanup. **Ready** ends at the first verified `PROPFIND`. **Peak RSS** is the memory high-water mark before shutdown. Lower is better for time and memory. Times and memory use [nearest-rank](benchmarks/ci.md) medians unless marked p95.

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

Apache used slightly less memory at readiness on x86-64 (4.23 vs 4.30 MiB). These runs exclude installation, compilation, authentication and TLS. Long-lived servers can give different results.

[Tested merge `a9dc3f8` and source](benchmarks/hosted/README.md) · [x86-64 samples](benchmarks/hosted/52619156088/x86_64.json) · [Arm64 samples](benchmarks/hosted/52619156088/arm64.json) · [Reproduce](benchmarks/ci.md)

<details>
<summary>Runner hardware, server versions and earlier results</summary>

Each runner tested [blood-dav source `3299ba8`](https://github.com/blood-labs/blood-dav/commit/3299ba8242467aa17cc9a16206ce4e4133047b08), Apache 2.4.58 prefork (`-X`) and Ubuntu’s rclone v1.60.1-DEV in rotating order for 36 rounds. Both used Ubuntu 24.04.5 LTS and ext4. RAM is the memory visible to Linux.

- [x86-64](benchmarks/hosted/52619156088/x86_64-runner.json) · `ubuntu-24.04` · Intel Xeon 6973P-C · 2 vCPUs · 7.75 GiB RAM
- [Arm64](benchmarks/hosted/52619156088/arm64-runner.json) · `ubuntu-24.04-arm` · Neoverse-N2 · 2 vCPUs · 7.72 GiB RAM

Apache had a lower x86-64 p95 in the [previous prefork run](benchmarks/hosted/README.md#earlier-prefork-run). Two earlier [Apache event MPM runs](benchmarks/hosted/README.md#earlier-event-mpm-run) each had one shutdown failure on Arm64.

In [separate conditional write tests](benchmarks/hosted/README.md#conditional-writes), blood-dav passed all checks. Apache returned a weak ETag, so the driver skipped two checks. Ubuntu’s rclone accepted a stale overwrite.

The benchmark did not measure billing or bandwidth savings. The [M1 Pro](benchmarks/m1/README.md) and [M4](benchmarks/m4/6a0db19/README.md) performance tests used different workloads.

</details>

## Run the checks

From a [source checkout](CONTRIBUTING.md#build-from-source), use Python 3 and the OpenSSL CLI for temporary TLS certificates. The last command also requires [Litmus 0.18](https://github.com/notroj/litmus).

```sh
make check
make check-release
python3 tests/litmus_matrix.py build/blood-dav --json build/litmus.json
```

[Issues](https://github.com/blood-labs/blood-dav/issues) · [Roadmap](https://github.com/blood-labs/blood-dav/issues/1) · [Build snapshots](scripts/README.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
