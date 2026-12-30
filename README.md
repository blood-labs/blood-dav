# blood-dav 🩸

A WebDAV server for testing sync clients on macOS and Linux. Written in [Blood](https://github.com/anomalyco/blood), it ships as one native executable.

> [!WARNING]
> **Developer preview.** Use disposable data on an isolated machine. With no arguments, blood-dav lets any local process read and write your current directory over anonymous HTTP. [TLS is experimental and unaudited.](SECURITY.md)

**Contents** · [Features](#features) · [Benchmark](#benchmark) · [Why blood-dav?](#why-blood-dav) · [Try it](#try-it)

## Features

- Serve a folder on disk or in memory at `/` or a [custom URL prefix](docs/clients.md#serve-under-a-url-prefix).
- Stream files, read byte ranges, [resume uploads](docs/partial-uploads.md) and [preserve file timestamps](docs/clients.md#preserve-upload-times).
- Save custom WebDAV properties and protect edits with strong ETags and shared or exclusive locks.
- Give each account a [read-only or writable folder](docs/user-roots.md). Use [authenticated HTTPS](docs/authentication.md#choose-a-listener) for private network access.
- Enable [HTML folder listings](docs/clients.md#browse-a-folder) and [CORS for trusted origins](docs/authentication.md#browser-access-with-cors).
- Test clients with [storage quotas](docs/clients.md#test-a-storage-quota), [missing ETags](docs/clients.md#test-a-client-without-etags) or [compact request logs](docs/request-logging.md#method-and-status-only).
- **Coming later** — [persistent locks on disk](https://github.com/blood-labs/blood-dav/issues/133) and a [browser upload form](https://github.com/blood-labs/blood-dav/issues/134).

[Compare seven WebDAV servers](docs/comparison.md)

## Benchmark

The [Ubuntu benchmark](benchmarks/hosted/README.md) timed startup, 42 local HTTP requests to a folder on disk, shutdown and cleanup. Each result is the median of 36 runs.

| Architecture | blood-dav v0.3.0 | Apache | rclone |
| --- | ---: | ---: | ---: |
| x86-64 | **10.04 ms** | 15.71 ms | 47.85 ms |
| Arm64 | **17.17 ms** | 24.39 ms | 70.70 ms |

## Why blood-dav?

Our sync tests depended on Apache and its WebDAV modules. We chose Blood to see how small and fast a WebDAV server could be without a garbage collector or a third-party runtime.

With `--memory --port 0`, tests can run in parallel without sharing files or ports. Each server prints its URL on startup.

When [two clients](docs/clients.md#two-editors) save different edits with the same `If-Match` ETag, the first save succeeds. The second gets `412 Precondition Failed` and can fetch the newer version before retrying.

## Try it

[Download v0.4.0](https://github.com/blood-labs/blood-dav/releases/tag/v0.4.0) for macOS 15+ (Apple Silicon) or Linux (x86-64 or Arm64). Verify the archive against `SHA256SUMS`, then start the server from the extracted folder.

```sh
./blood-dav --memory
```

Once the server prints its URL, save a note and read it back in a second terminal.

```sh
note=http://127.0.0.1:8080/note.txt
printf 'hello\n' | curl -fsS -T - "$note"
curl -fsS "$note"
```

The last command prints `hello`. Press Ctrl-C in the first terminal to discard the files.
