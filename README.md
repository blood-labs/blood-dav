# blood-dav 🩸

**A WebDAV server in pure [Blood](https://github.com/anomalyco/blood).** Serve a folder or start empty in memory. One native executable for macOS or Linux, with no third-party runtime dependencies.

**[Download v0.2.0](https://github.com/blood-labs/blood-dav/releases/tag/v0.2.0)** · [Features](#features) · [Compare servers](#webdav-feature-comparison) · [Benchmarks](#github-actions-benchmark) · [Why Blood?](#why-blood-dav) · [Try it](#try-it) · [Tests](#run-the-checks)

In the [42-request CI benchmark](#github-actions-benchmark), blood-dav used **20–21% less server CPU time than Apache** and finished in **75–78% less time than rclone** across two Ubuntu runners.

> [!WARNING]
> **Experimental developer preview.** Use disposable data on an isolated machine. By default, local processes can read and write anonymously over HTTP. [TLS 1.3](docs/authentication.md) is experimental and unaudited.

## Features

- **File sync.** Stream files, save custom properties and protect edits with strong ETags and shared or exclusive locks. [Resume uploads](docs/partial-uploads.md) by appending to a previously saved file.
- **Disposable servers.** `--memory --port 0` gives each test worker an empty store and a free port. The server prints its URL.
- **Browse and debug.** [`--browse`](docs/clients.md#browse-a-folder) adds a read-only HTML file list with download links. [`--log`](docs/request-logging.md) writes the status, method, path and timing to stderr.
- **Access.** Give each account a [read-only or writable folder](docs/user-roots.md), allow [trusted web origins](docs/authentication.md#browser-access-with-cors) or bind to [one private IPv4 address](docs/authentication.md#choose-a-listener) over authenticated HTTPS.
- **Client tests from source.** [`--omit-etags`](docs/clients.md#test-a-client-without-etags) tests how clients handle missing ETags. [`--log-compact`](docs/request-logging.md#method-and-status-only) records only the method and status. The v0.2.0 download predates both flags.

**Coming later**

- [**Persistent locks**](https://github.com/blood-labs/blood-dav/issues/133) will keep unexpired WebDAV locks active across restarts when serving a folder on disk.
- A [**browser upload form**](https://github.com/blood-labs/blood-dav/issues/134) will let users upload files directly from the folder listing.

## WebDAV feature comparison

**blood-dav and Apache passed all 19 [disk trials](benchmarks/parity/README.md#what-the-checks-establish).** The comparison reflects the versions and settings tested. We repeated the [blood-dav trials on v0.2.0](benchmarks/parity/m1-v0.2.0.jsonl) with the same results.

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

**Conflict detection** covers duplicate creates and attempts to overwrite a newer edit with a stale ETag. WsgiDAV blocked duplicate creates but reused its ETag on all five immediate, same-size edits. [Timing matters.](docs/comparison.md#measured-behavior)

### Deployment options

[Documented settings](docs/comparison.md#documented-deployment-options) · ✅ Available · ❌ Unavailable · Helper = external program

| Feature | 🩸**blood-dav** | [rclone](https://github.com/rclone/rclone) | [nginx](https://github.com/nginx/nginx) | [dufs](https://github.com/sigoden/dufs) | [hacdias/webdav](https://github.com/hacdias/webdav) | [Apache](https://github.com/apache/httpd) | [WsgiDAV](https://github.com/mar10/wsgidav) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Password login | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| HTTPS | [🧪](docs/authentication.md) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Read-only DAV | ✅ | ✅ | ❌ | ✅ | ✅ | ✅ | ✅ |
| LAN access | [Private](docs/authentication.md#choose-a-listener) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Per-user folders | ✅ | [Helper](docs/comparison.md#rclone) | ✅ | ✅ | ✅ | ✅ | ✅ |
| Browser CORS | ✅ | ✅ | Manual | ✅ | ✅ | Manual | ✅ |
| Persistent locks | [🕓 Planned](https://github.com/blood-labs/blood-dav/issues/133) | ❌ | ❌ | ❌ | ❌ | ✅ | ✅ |
| Browser upload form | [🕓 Planned](https://github.com/blood-labs/blood-dav/issues/134) | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ |

In **blood-dav v0.2.0**, locks expire on restart and the browser page is read-only. [Folder permissions](docs/user-roots.md) apply to an entire account root.

🧪 **blood-dav** requires authentication and experimental TLS for a private IPv4 listener. Apache and nginx require manual CORS setup. [Origin and credential support varies.](docs/comparison.md#documented-deployment-options)

[Versions and sources](docs/comparison.md#versions-and-sources) · [Peer order](docs/comparison.md#column-order) · [Client tests](docs/clients.md) · [WebDAV conformance](docs/conformance.md)

## GitHub Actions benchmark

Each of [216 runs](https://github.com/blood-labs/blood-dav/actions/runs/52640329397) started a fresh server with an empty folder on disk. The client sent **42 anonymous HTTP requests** over loopback to check readiness, write ten 4 KiB files, list them, read every byte back and verify deletion.

Lower is better for time and memory. **Full run** includes setup, shutdown and cleanup. **Ready** ends at the first verified `PROPFIND`. **Peak RSS** is the memory high-water mark before shutdown. Values are [nearest-rank](benchmarks/ci.md) medians unless marked p95.

### x86-64

| Benchmark | 🩸 **blood-dav** | Apache | rclone |
| :--- | ---: | ---: | ---: |
| Full run (ms) | **13.45** | 19.48 | 61.42 |
| Full run, p95 (ms) | **14.58** | 22.34 | 65.64 |
| Ready (ms) | **1.57** | 5.31 | 41.89 |
| Server CPU (ms) | **10.18** | 12.72 | 65.25 |
| Ready RSS (MiB) | **4.34** | 4.23 | 44.32 |
| Peak RSS (MiB) | **4.65** | 5.64 | 46.73 |
| Runs passed | **36/36** | 36/36 | 36/36 |

### Arm64

| Benchmark | 🩸 **blood-dav** | Apache | rclone |
| :--- | ---: | ---: | ---: |
| Full run (ms) | **16.86** | 24.30 | 68.39 |
| Full run, p95 (ms) | **18.89** | 27.62 | 81.08 |
| Ready (ms) | **1.90** | 5.00 | 44.69 |
| Server CPU (ms) | **10.73** | 13.64 | 69.11 |
| Ready RSS (MiB) | **3.61** | 3.80 | 41.74 |
| Peak RSS (MiB) | **3.86** | 5.14 | 44.19 |
| Runs passed | **36/36** | 36/36 | 36/36 |

Apache used less memory at readiness on x86-64 (4.23 vs 4.34 MiB). These runs exclude installation, compilation, authentication and TLS. Long-lived servers can give different results. We did not measure billing or bandwidth savings.

[Results and method](benchmarks/hosted/README.md) · [x86-64 samples](benchmarks/hosted/52640329397/x86_64.json) · [Arm64 samples](benchmarks/hosted/52640329397/arm64.json) · [Reproduce](benchmarks/ci.md)

<details>
<summary>Runner hardware, versions and limitations</summary>

Each runner tested [blood-dav v0.2.0 source `bb2c10e`](https://github.com/blood-labs/blood-dav/commit/bb2c10ecdae1fee84885e4d23c1348b88993aaa4), Apache 2.4.58 prefork (`-X`) and Ubuntu’s rclone v1.60.1-DEV in rotating order for 36 rounds. Both runners used Ubuntu 24.04.5 LTS and ext4. These Ubuntu builds differ from the static Linux downloads. RAM is the memory visible to Linux.

- [x86-64](benchmarks/hosted/52640329397/x86_64-runner.json) · `ubuntu-24.04` · AMD EPYC 9V74 80-Core Processor · 4 vCPUs · 15.61 GiB RAM
- [Arm64](benchmarks/hosted/52640329397/arm64-runner.json) · `ubuntu-24.04-arm` · Neoverse-N2 · 4 vCPUs · 15.57 GiB RAM

In [separate conditional write tests](benchmarks/hosted/README.md#conditional-writes), blood-dav passed all checks. Apache returned a weak ETag, so the driver skipped two checks. Ubuntu’s rclone accepted a stale overwrite.

[Earlier CI results](benchmarks/hosted/README.md#earlier-prefork-run) · [M1 Pro tests](benchmarks/m1/README.md) · [M4 tests](benchmarks/m4/6a0db19/README.md)

</details>

## Why blood-dav?

The project started with a sync test that needed Apache and its WebDAV modules. We wanted a server that could start with one command, use very little memory and still catch a lost edit. When [two clients](docs/clients.md#two-editors) save different changes using `If-Match` with the same ETag, one succeeds and the other gets `412 Precondition Failed`.

**Why Blood?** We wanted to find out how small and fast a WebDAV server could be if we wrote the whole thing in Blood. [Blood](https://github.com/anomalyco/blood/blob/v0.0.26/README.md) compiles to native code, checks ownership at compile time and runs without a garbage collector. Its [first-party packages](package.blood) let us build XML and TLS support into the same binary. The **2.0 MB** macOS executable links only to libSystem. The downloadable Linux binaries are statically linked.

Blood is still pre-alpha and its ownership checker has known gaps. The [benchmarks](#github-actions-benchmark) measure complete servers. They cannot isolate the effect of the language.

## Try it

**[Download v0.2.0](https://github.com/blood-labs/blood-dav/releases/tag/v0.2.0)** for macOS 15+ (Apple Silicon) or Linux (x86-64, Arm64). Verify the archive against `SHA256SUMS`, then run the binary from the extracted folder.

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

- **Storage.** Writes support files up to 8 GiB on disk or 16 MiB in memory, including the full result of a [partial upload](docs/partial-uploads.md). Both stores support byte ranges and atomic property updates.
- **Disk.** Keep other processes from changing the folder. Use a case-sensitive filesystem on Linux. The server reserves `.blood-dav` for staging and [recovery](docs/property-recovery.md).
- **Discovery.** Writable roots advertise `DAV: 1, 2, 3` for [base WebDAV and locking](https://www.rfc-editor.org/rfc/rfc4918.html#section-18). Read-only roots omit that header. Set `BLOOD_DAV_EXPERIMENTAL_CLASSES=0` to disable it for diagnostics.
- **Accounts.** All users share one root unless you configure [per-user folders](docs/user-roots.md) on every launch. [Digest authentication](docs/authentication.md) is experimental. Swift `URLSession` used Basic over trusted HTTPS. [Digest-only HTTP returned `401`](docs/clients.md#swift-and-authentication).
- **macOS.** The [preview binary](https://github.com/blood-labs/blood-dav/releases/tag/v0.2.0) has an ad hoc signature and has not been notarized.

</details>

## Run the checks

Both stores passed [106/106 default Litmus tests](docs/conformance.md#release-check-for-v020) in v0.2.0. See [client results](docs/clients.md) for rclone, Cyberduck CLI, macOS mounts and Swift URLSession.

From a [source checkout](CONTRIBUTING.md#build-from-source), use Python 3 and the OpenSSL CLI for temporary TLS certificates. The last command also requires [Litmus 0.18](https://github.com/notroj/litmus).

```sh
make check
make check-release
python3 tests/litmus_matrix.py build/blood-dav --json build/litmus.json
```

[Issues](https://github.com/blood-labs/blood-dav/issues) · [v0.2.0 roadmap](https://github.com/blood-labs/blood-dav/issues/112) · [Build snapshots](scripts/README.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
