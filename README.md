# blood-dav 🩸

**A standalone WebDAV server in pure [Blood](https://github.com/anomalyco/blood) for macOS and Linux.** Serve a folder or start with an empty one in memory. One native executable, zero external runtime dependencies, no configuration file.

> **Private prerelease · loopback only.** Other local processes can read and write by default. HTTP is unencrypted. Optional [Digest and TLS 1.3](docs/authentication.md) support is experimental. Use disposable data and [keep the port local](docs/clients.md).

## Try it locally

With [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26) and its build tools installed, run these commands from the repository root. The first build fetches Blood’s [pinned XML and TLS packages](package.lock).

```sh
make release
./build/blood-dav --memory
```

Once the server prints `http://127.0.0.1:8080/`, open a second terminal. Write a note, read it back and list the collection.

```sh
dav=http://127.0.0.1:8080
printf 'Hello, WebDAV!\n' | curl -fsS -T - "$dav/note.txt"
curl -fsS "$dav/note.txt"
curl -i -X PROPFIND -H 'Depth: 1' "$dav/"
```

Look for `207 Multi-Status` and `/note.txt` in the listing. Press Ctrl-C in the server terminal to discard the in-memory files.

| Use case | Command |
| --- | --- |
| Keep files and properties in an existing folder | `./build/blood-dav ./documents` |
| Allow browsing and downloads only | `./build/blood-dav ./documents --read-only` |
| Give each CI worker its own server and print its URL | `./build/blood-dav --memory --port 0` |

With no arguments, blood-dav allows writes to the current directory. Use one server per folder and keep other writers out. It reserves `.blood-dav` for staging and [property recovery](docs/property-recovery.md). A PUT can carry up to 8 GiB on disk or 16 MiB in memory.

## When two clients hit Save

Two clients read the same ETag and send different edits with `If-Match`. One wins. The other gets `412 Precondition Failed`. [The tests](tests/files.py) verify the winning bytes, including when a slow upload finishes last.

Both backends support file and folder operations, byte ranges, atomic property updates and shared or exclusive write locks. Locks expire on restart. [Client checks](docs/clients.md) cover rclone sync, Cyberduck CLI and the macOS WebDAV filesystem.

## Compatibility

Full [RFC 4918](https://www.rfc-editor.org/rfc/rfc4918.html) support is the goal. **The server advertises no DAV class by default.** For client tests that need the header, including macOS mounts, opt in on a writable instance.

```sh
BLOOD_DAV_EXPERIMENTAL_CLASSES=1 ./build/blood-dav --memory --port 0
```

This adds `DAV: 1, 2` to OPTIONS. With that setting, [Litmus 0.18](https://github.com/notroj/litmus) passed all **106 default cases per backend** with zero skips. See the [conformance matrix](docs/conformance.md) and [authentication review](docs/authentication.md) for remaining gaps.

## How small? How fast?

The [seven-server comparison](benchmarks/m4/README.md) tested [`bbb60b8`](https://github.com/blood-labs/blood-dav/commit/bbb60b87566aa306fbdf6901fea6b8170e489cf4) on an Apple M4 running macOS. It used anonymous loopback requests and disposable disk storage. Startup and shutdown are medians across 105 fresh blood-dav processes.

| Executable | Idle RSS | Launch through verified 4 KiB GET | SIGTERM to exit after GET |
| ---: | ---: | ---: | ---: |
| 969,078 bytes | 3.23 MiB | 3.438 ms | 0.334 ms |

In the same run, Apache took 9.212 ms and rclone took 25.494 ms to serve the first GET. Once running, rclone handled a 4 KiB PUT in 0.246 ms versus 0.279 ms for blood-dav.

On an [M1 Pro](benchmarks/m1/README.md), the median across 1,000 in-memory runs was **8.799 ms** from setup through authentication, a write, a verified read, shutdown and cleanup. Hosted CI costs and bandwidth savings remain unmeasured.

## Run the checks

`make check` uses Blood and Python 3. Install Litmus 0.18 separately for the last command.

```sh
make check
make release
python3 tests/litmus_matrix.py build/blood-dav --json build/litmus.json
```

[Design notes](https://gist.github.com/eonist/e1b8f7e355242fb9f64d76b39e3b8a2c) · [Roadmap](https://github.com/blood-labs/blood-dav/issues/1) · [Build snapshots](scripts/README.md) · [Contributing](CONTRIBUTING.md)
