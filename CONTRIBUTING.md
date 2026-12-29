# Contributing to blood-dav

## Build from source

Use Git, Make and [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26). On Apple Silicon use macOS 15 or newer with Xcode Command Line Tools. On Linux use a glibc system with Clang 16 or newer. Check [Blood's CPU requirements](https://github.com/anomalyco/blood/blob/v0.0.26/README.md#get-started) for x86-64 and Arm64.

Download the compiler archive for your host. Compare its SHA-256 with the release's `SHA256SUMS.txt` using `shasum -a 256` on macOS or `sha256sum` on Linux. Extract the whole archive outside the checkout and add the directory containing `blood` to your shell's PATH. Keep `std-store/`, `share/` and the notices alongside it.

From the root of a clean checkout, fetch the three [locked packages](package.lock) once with network access. Check that the compiler reports 0.0.26 and that Git reports no changes before building offline.

```sh
blood --version
blood pkg fetch
git diff --exit-code HEAD -- package.blood package.lock
BLOOD_OFFLINE=1 make BLOOD='blood --frozen' release
./build/blood-dav --version
./build/blood-dav --memory --port 0
```

The last command prints an ephemeral loopback URL. Use disposable data and stop with Ctrl-C. For routine builds, `make release` can fetch packages automatically.

## Reproduce the Linux checks

Use Python 3 with TLS 1.3 support and the OpenSSL CLI for the temporary certificates. Run the two Make targets in order after fetching dependencies. They both write to the same executable path.

```sh
BLOOD_OFFLINE=1 make BLOOD='blood --frozen' check
BLOOD_OFFLINE=1 make BLOOD='blood --frozen' check-release
git diff --exit-code HEAD -- package.blood package.lock
```

`make check` runs type checks, lint, native tests, CLI checks and the HTTP suites. `make check-release` builds the optimized executable, runs the HTTPS suite and repeats the native, CLI and HTTP checks in release mode. Both check that the executable version matches [package.blood](package.blood).

The [Linux workflow](.github/workflows/linux.yml) tests pull requests into both `integration` and `main`, including drafts and retargeted PRs. It also checks that the Ubuntu release builds require only `libc.so.6` as a direct shared library. The [static Linux snapshots](scripts/README.md), [Litmus matrix](docs/conformance.md) and [client checks](docs/clients.md) have separate procedures.

## Development workflow

[Issue #1](https://github.com/blood-labs/blood-dav/issues/1) tracks the release. Each phase owns task sub-issues. Start from the task's acceptance checks. Link new findings to the affected phase with evidence and a way to verify the fix. If evidence invalidates an assumption, close the obsolete task as **not planned**, explain why and link its replacement. Recheck the phase after each merge.

1. Branch from `integration` for independent work. Base a dependent branch and its PR on the previous branch in the stack.
2. Name the task in the PR and record the checks run. Use `make check` and exercise changed behavior. For native changes, run `make check-release` too.
3. Merge from the bottom of the stack into `integration` with a merge commit. Retarget the next PR to `integration`, inspect the remaining diff and rerun its checks. This preserves the ancestry of dependent work.
4. Close the task with the merged PR and evidence. GitHub's automatic closing keywords target the default branch, so verify the issue state explicitly.
5. Keep the integration PR against `main` in draft during development. Before merging, review both Linux jobs, compatibility gaps and measurements for the candidate. Decide separately whether to tag or distribute a release.

For a sensitive report, follow the [private reporting guidance](SECURITY.md). Use synthetic data and loopback listeners during development. Keep test tooling out of the shipped executable. Never claim support for a DAV class on the strength of one client or one response.
