[![blood-dav — WebDAV in one binary. Written in Blood.](docs/assets/blood-dav-banner.png)](https://blood-labs.github.io/blood-dav/)

<p align="center">
  <strong>A standalone WebDAV server for macOS and Linux, written in <a href="https://blood-lang.org/">Blood</a>.</strong><br>
  One native binary. Zero external runtime dependencies.
</p>

<p align="center">
  <a href="https://blood-labs.github.io/blood-dav/">Website</a> &nbsp;·&nbsp;
  <a href="#try-it">Quick start</a> &nbsp;·&nbsp;
  <a href="action/README.md">GitHub Action</a> &nbsp;·&nbsp;
  <a href="docs/clients.md">Client guide</a> &nbsp;·&nbsp;
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

<p align="center">
  <a href="https://www.producthunt.com/products/blood-dav?embed=true&amp;utm_source=badge-top-post-badge&amp;utm_medium=badge&amp;utm_campaign=badge-blood-dav"><img alt="blood-dav — #3 Product of the Day on Product Hunt" width="250" height="54" src="https://api.producthunt.com/widgets/embed-image/v1/top-post-badge.svg?post_id=1391870&amp;theme=dark&amp;period=daily&amp;t=1798802583561"></a>
</p>

<p align="center">
  <a href="https://bloodpkg.org/pkg/blood-labs/blood-dav/"><img src="https://bloodpkg.org/badge/blood-labs/blood-dav.svg" alt="blood-dav on BloodPkg"></a>
</p>

> [!WARNING]
> **Experimental developer preview.** Use disposable data on an isolated machine. With no arguments, blood-dav lets any local process read and write your current directory over anonymous HTTP. [TLS is experimental and unaudited.](SECURITY.md)
>
> For disk storage, [back up the entire folder](docs/property-recovery.md), including `.blood-dav`.

**Contents** · [Features](#features) · [Benchmark](#benchmark) · [Why blood-dav?](#why-blood-dav) · [Try it](#try-it)

## Features

- **Storage.** Serve files from memory or disk at `/` or a [custom URL prefix](docs/clients.md#serve-under-a-url-prefix).
- **Incremental sync.** [Fetch only what changed](docs/clients.md#sync-a-collection) in one folder or an entire tree with a sync token. Use [compact responses](docs/clients.md#compact-responses) with `Prefer` to omit missing properties or the parent folder.
- **File transfers.** Stream files, read byte ranges and [resume uploads](docs/partial-uploads.md). Preserve [modification times](docs/clients.md#preserve-upload-times) and keep [creation dates](docs/clients.md#creation-dates) across edits and moves.
- **Browser access.** [Browse a folder](docs/clients.md#browse-a-folder) with `--browse`. Add [`--upload`](docs/clients.md#upload-from-the-browser) to create files without overwriting existing ones. The browser and WebDAV clients see the same ETag, content type and size.
- **Concurrent edits.** Check strong ETags and use shared or exclusive locks. On disk, [`--persist-locks`](docs/persistent-locks.md) keeps unexpired locks across restarts.
- **Accounts and metadata.** Save custom WebDAV properties and assign each account a [read-only or writable folder](docs/user-roots.md).
- **Private development networks.** Test [authenticated HTTPS](docs/authentication.md#choose-a-listener) and enable [CORS for trusted origins](docs/authentication.md#browser-access-with-cors).
- **Client testing.** Simulate [storage quotas](docs/clients.md#test-a-storage-quota), [missing ETags](docs/clients.md#test-a-client-without-etags) or [a lost PUT response](docs/clients.md#test-a-lost-put-response) (source build). [Log just the method and status](docs/request-logging.md#method-and-status-only) to keep test output short.

[Compare seven WebDAV servers](docs/comparison.md)

## Benchmark

In this [GitHub Actions benchmark](https://github.com/blood-labs/blood-dav/actions/runs/52751184289), blood-dav used **30% less server CPU time than Apache** and took **76–79% less time than rclone**.

| Ubuntu runner | blood-dav v0.7.0 | Apache | rclone |
| --- | ---: | ---: | ---: |
| x86-64 | **17.05 ms** | 25.07 ms | 80.19 ms |
| Arm64 | **16.31 ms** | 23.76 ms | 67.82 ms |

Median of 36 runs per server on each architecture using native Ubuntu builds. Each run included startup, 42 local HTTP requests against disk storage, shutdown and cleanup.

[Full results and methodology](benchmarks/hosted/README.md) · [Interactive charts](https://blood-labs.github.io/blood-dav/#benchmarks)

## Why blood-dav?

**Code is getting cheaper to write. Running it still costs time and resources.**

In the agentic era, software is written, tested and executed around the clock. We believe the infrastructure supporting it should be as lightweight and efficient as possible.

We built blood-dav from scratch in pure [Blood](https://github.com/anomalyco/blood), aiming for WebDAV feature parity with Apache, the simplicity of rclone and a fraction of the footprint.

In our [Ubuntu benchmarks](https://github.com/blood-labs/blood-dav/tree/main/benchmarks/hosted), blood-dav was **96% smaller than rclone**, used **30% less server CPU time than Apache** and was ready to serve files in **under 2 milliseconds**.

One binary. Zero external dependencies. Built for speed. 🩸

## Use cases

<img src="docs/assets/potion.png" align="left" width="46" alt="">

**CI testing**<br>
Start each worker with `--memory --port 0`. Each process prints its own URL, so parallel jobs can write the same path without sharing files or ports.

<img src="docs/assets/memory.png" align="left" width="46" alt="">

**Agent memory**<br>
Give an agent a temporary workspace for one run. To keep test files between sessions, use a dedicated disposable folder on disk.

<img src="docs/assets/folder.png" align="left" width="46" alt="">

**File sharing**<br>
Test what happens when [two editors](docs/clients.md#two-editors) save different edits with the same `If-Match` ETag. The first save succeeds. The second gets `412 Precondition Failed` and can fetch the newer version before retrying.

## Try it

[Download v0.7.3](https://github.com/blood-labs/blood-dav/releases/tag/v0.7.3) for macOS 15+ on Apple Silicon or Linux on x86-64 or Arm64. Verify the archive against `SHA256SUMS`, extract it and run this from the extracted folder.

```sh
./blood-dav --memory --browse --upload --port 0
```

If macOS blocks blood-dav, verify its source and checksum first. In System Settings → Privacy & Security, select **Allow Anyway** for blood-dav. Run the command again, choose **Open Anyway** and authenticate.

Open the printed URL in a browser. Choose a small test file, select **Upload**, then **Refresh folder**. Click the file name to download it. Press **Ctrl-C** in the terminal to stop the server and discard the files.

<details>
<summary>Download and run with curl</summary>

Paste this into a terminal on Apple Silicon (macOS 15+) or Linux (x86-64 or Arm64). It verifies the archive against the release checksums and starts the same in-memory server. Press **Ctrl-C** to stop and remove the temporary files.

```sh
sh -eu <<'DAV'
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)  target=macos-arm64 ;;
  Linux-x86_64)  target=x86_64-linux-musl ;;
  Linux-aarch64) target=aarch64-linux-musl ;;
  *) echo "Unsupported platform" >&2; exit 1 ;;
esac
version=v0.7.3
url=https://github.com/blood-labs/blood-dav/releases/download/$version
pkg=blood-dav-$version-$target
tmp=$(mktemp -d /tmp/blood-dav.XXXXXXXX)
cd "$tmp"
trap 'rm -r "$tmp"' EXIT
curl -qfsSL --fail-early --proto '=https' -O "$url/$pkg.tar.gz" -O "$url/SHA256SUMS"
grep -F "  $pkg.tar.gz" SHA256SUMS > checksum
if command -v sha256sum >/dev/null; then
  sha256sum -c checksum
else
  shasum -a 256 -c checksum
fi
tar -xzf "$pkg.tar.gz"
"./$pkg/blood-dav" --memory --browse --upload --port 0
DAV
```

</details>

<p align="center">
  <img src="docs/assets/bat.png" width="44" alt=""><br>
  <a href="https://github.com/blood-labs">Blood Labs</a> &nbsp;·&nbsp; <a href="LICENSE">MIT License</a>
</p>
