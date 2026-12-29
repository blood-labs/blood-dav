# blood-dav

A standalone WebDAV server in pure [Blood](https://github.com/anomalyco/blood) for macOS and Linux.

The goal is one native executable, zero external runtime dependencies and full [RFC 4918](https://www.rfc-editor.org/rfc/rfc4918.html) behavior on disk and in memory.

**Pre-release.** Track development in [the roadmap](https://github.com/eonist/blood-dav/issues/1) and on [integration](https://github.com/eonist/blood-dav/tree/integration). No release or compliance claim yet.

## Build from source

Install [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26) and its host build prerequisites. With `blood` on your PATH, run these commands from the checkout.

```sh
make check
make release
./build/blood-dav --version
```

The compiler is pinned in `package.blood`. The current CLI recognizes `--help` and `--version`.

## Roadmap

| Phase | Exit criterion |
| --- | --- |
| [1. First exchange](https://github.com/eonist/blood-dav/issues/2) | Answer a real PROPFIND on loopback |
| [2. Transport and CLI](https://github.com/eonist/blood-dav/issues/3) | Bound request buffering, serve concurrent clients and stop predictably |
| [3. Storage](https://github.com/eonist/blood-dav/issues/4) | Run the same file and collection contract on disk and in memory |
| [4. Discovery and properties](https://github.com/eonist/blood-dav/issues/5) | Traverse collections and apply property changes atomically |
| [5. Conditions and locks](https://github.com/eonist/blood-dav/issues/6) | Preserve the winning write under contention and enforce lock tokens |
| [6. Interoperability](https://github.com/eonist/blood-dav/issues/7) | Check RFC 4918 classes 1–3, Litmus, desktop and sync clients |
| [7. Benchmarks and packaging](https://github.com/eonist/blood-dav/issues/8) | Publish reproducible comparisons and verify clean installs before release review |

### Performance goals

Aim for a stripped executable under 5 MB, archive under 2 MB, startup under 10 ms, shutdown under 5 ms and idle resident memory under 5 MB. These are targets. Compare correct operations against Apache, nginx, rclone, hacdias/webdav, dufs and WsgiDAV on matched configurations. Report short-lived CI runs separately from sustained transfers.
