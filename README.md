# blood-dav 🩸

A WebDAV server for testing sync clients on macOS and Linux. Written in [Blood](https://github.com/anomalyco/blood), it ships as one native executable.

> [!WARNING]
> **Developer preview.** Use disposable data on an isolated machine. With no arguments, blood-dav lets any local process read and write your current directory over anonymous HTTP. [TLS is experimental and unaudited.](SECURITY.md)

**Contents** · [Features](#features) · [Benchmark](#benchmark) · [Why blood-dav?](#why-blood-dav) · [Try it](#try-it)

## Features

- Serve files from disk or memory at `/` or a [custom URL prefix](docs/clients.md#serve-under-a-url-prefix).
- [Browse folders](docs/clients.md#browse-a-folder) with `--browse`. Add [`--upload`](docs/clients.md#upload-from-the-browser) to upload new files from a browser without overwriting existing ones.
- Stream files, read byte ranges, [resume uploads](docs/partial-uploads.md) and [preserve file timestamps](docs/clients.md#preserve-upload-times).
- [Sync changes](docs/clients.md#sync-a-collection), read creation dates and request [compact responses](docs/clients.md#compact-responses) in the [source build](CONTRIBUTING.md#build-from-source).
- Protect edits with strong ETags and shared or exclusive locks. On disk, [`--persist-locks`](docs/persistent-locks.md) keeps unexpired locks across restarts.
- Save custom WebDAV properties and give each account a [read-only or writable folder](docs/user-roots.md).
- Use [authenticated HTTPS](docs/authentication.md#choose-a-listener) on private networks and enable [CORS for trusted origins](docs/authentication.md#browser-access-with-cors).
- Test clients with [storage quotas](docs/clients.md#test-a-storage-quota), [missing ETags](docs/clients.md#test-a-client-without-etags) or [compact request logs](docs/request-logging.md#method-and-status-only).

[Compare seven WebDAV servers](docs/comparison.md)

## Benchmark

In this [GitHub Actions benchmark](benchmarks/hosted/README.md), blood-dav took **31–33% less time than Apache** and **78–85% less than rclone**. Each run included startup, 42 local HTTP requests against disk storage, shutdown and cleanup.

| Ubuntu runner | blood-dav v0.5.0 | Apache | rclone |
| --- | ---: | ---: | ---: |
| x86-64 | **13.79 ms** | 20.43 ms | 63.33 ms |
| Arm64 | **7.01 ms** | 10.14 ms | 48.30 ms |

Median of 36 runs per server and architecture, using native Ubuntu builds.

## Why blood-dav?

Our sync tests depended on Apache and its WebDAV modules. We chose Blood to see how small and fast a WebDAV server could be without a garbage collector or a third-party runtime.

With `--memory --port 0`, tests can run in parallel without sharing files or ports. Each server prints its URL on startup.

When [two clients](docs/clients.md#two-editors) save different edits with the same `If-Match` ETag, the first save succeeds. The second gets `412 Precondition Failed` and can fetch the newer version before retrying.

## Try it

[Download v0.5.0](https://github.com/blood-labs/blood-dav/releases/tag/v0.5.0) for macOS 15+ (Apple Silicon) or Linux (x86-64 or Arm64). Verify the archive against `SHA256SUMS`, then run this from the extracted folder.

```sh
./blood-dav --memory --browse --upload --port 0
```

Open the printed URL in a browser. Choose a small test file, select **Upload**, then **Refresh folder**. Click the file name to download it. Press Ctrl-C in the terminal to discard the in-memory files.
