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

## Find the code

Start at [main.blood](main.blood) for the CLI. Follow a request from the [listener](server/listener.blood) through the [HTTP exchange](server/stream.blood) to [DAV dispatch](app/dispatch.blood). The [request and response types](model.blood) live at the package root.

The folders follow our Blood namespaces. For example, `dav.locks` lives in [locks/](locks/) and `dav.properties` in [properties/](properties/). Keep each native test beside its implementation with the same stem and the `_tests.blood` suffix. Use `blood --frozen map --outline app/dispatch.blood` to inspect a file and `blood --frozen test --list` to check test discovery.

## Reproduce the Linux checks

Use Python 3 with TLS 1.3 support and the OpenSSL CLI for the temporary certificates. Run the two Make targets in order after fetching dependencies. They both write to the same executable path.

```sh
BLOOD_OFFLINE=1 make BLOOD='blood --frozen' check
BLOOD_OFFLINE=1 make BLOOD='blood --frozen' check-release
git diff --exit-code HEAD -- package.blood package.lock
```

`make check` runs type checks, lint, native tests, CLI checks and the HTTP suites. `make check-release` builds the optimized executable, runs the HTTPS suite and repeats the native, CLI and HTTP checks in release mode. Both check that the executable version matches [package.blood](package.blood).

Run `make lint` for a quick check. Both `make check` and Linux CI run this target. The [project rules](blood-lint.json) enable Blood’s extended naming checks. The [check script](scripts/check_blood.py) rejects advisories, unused definitions and native tests outside sibling `*_tests.blood` files. It uses the compiler’s test list, so examples in comments and strings do not count.

The [Linux workflow](.github/workflows/linux.yml) tests pull requests into both `integration` and `main`, including drafts and retargeted PRs. It also checks that the Ubuntu release builds require only `libc.so.6` as a direct shared library. The [static Linux snapshots](scripts/README.md), [Litmus matrix](docs/conformance.md) and [client checks](docs/clients.md) have separate procedures.

## Reproduce generated cases

Native tests check path round trips and equivalent byte ranges across a bounded set of inputs. Run `python3 -B tests/generated.py ./build/blood-dav` to replay a deterministic sequence of file operations on both backends. Each step checks the collection listing and all file bytes against a Python dictionary. Failures include the seed and operation index. Run with the same Python version to replay a sequence.

## Test a private listener on disposable Linux

The x86-64 hosted Linux job separately runs [the private listener test](tests/lan.py) against the release build. To reproduce it, use a fresh disposable Ubuntu 24.04 VM with Python 3, OpenSSL, iproute2, util-linux and noninteractive sudo. Run as an unprivileged user after `make check-release`. Keep this test off personal devices and shared runners.

```sh
python3 -B tests/lan.py --disposable ./build/blood-dav
```

The fixture uses sudo to create, enter and delete two temporary [network namespaces](https://man7.org/linux/man-pages/man8/ip-netns.8.html) connected only by a [virtual Ethernet pair](https://man7.org/linux/man-pages/man4/veth.4.html). It drops privileges before starting the server and client. Neither namespace has a default route or a host network interface. The test cleans up its namespaces on success and failure.

Expect four passes covering disk and memory at both `192.168.43.2` and `100.80.42.1`. The client checks its source and peer addresses, verifies TLS 1.3 with a disposable certificate, and uses the [guest's DAV checks](tests/private_vm.py) for challenges, CORS, discovery, conditional writes, byte equality, MOVE and DELETE. This exercises a virtual link only. No physical network, VPN, system trust changes or real credentials are involved.

## Preview version policy

Use a patch for compatible fixes, such as 0.7.0 to 0.7.1. Use a minor version for new capabilities or any incompatible change during the 0.x preview. Explain incompatible behavior, migration and rollback in the release notes. Reserve 1.0.0 for an explicit stability decision. Never replace published tags or assets.

On a task branch from `integration`, run `python3 scripts/preview.py bump 0.7.3` with the next version. Add `docs/releases/v0.7.3.md` for that version. The command updates the package, CLI and README download pins and action examples together. Leave past benchmarks and compatibility reports tied to the measured versions. Both Linux jobs run the consistency check through `make check`.

Follow the integration process below. After the release commit reaches `main`, use the [preview publisher](scripts/README.md#developer-preview-packages) only when distribution is approved. Finish by [publishing and verifying the Marketplace listing](scripts/README.md#publish-and-verify-the-marketplace-listing) for the same tag.

## Development workflow

[Issue #1](https://github.com/blood-labs/blood-dav/issues/1) tracks the release. Each phase owns task sub-issues. Start from the task's acceptance checks. Link new findings to the affected phase with evidence and a way to verify the fix. If evidence invalidates an assumption, close the obsolete task as **not planned**, explain why and link its replacement. Recheck the phase after each merge.

1. Branch from `integration` for independent work. Base a dependent branch and its PR on the previous branch in the stack.
2. Name the task in the PR and record the checks run. Use `make check` and exercise changed behavior. For native changes, run `make check-release` too.
3. Merge from the bottom of the stack into `integration` with a merge commit. Retarget the next PR to `integration`, inspect the remaining diff and rerun its checks. This preserves the ancestry of dependent work.
4. Close the task with the merged PR and evidence. GitHub's automatic closing keywords target the default branch, so verify the issue state explicitly.
5. Keep the integration PR against `main` in draft during development. Before merging, review both Linux jobs, compatibility gaps and measurements for the candidate. Decide separately whether to tag or distribute a release.

For a sensitive report, follow the [private reporting guidance](SECURITY.md). Use synthetic data and loopback listeners during development. Keep test tooling out of the shipped executable. Never claim support for a DAV class on the strength of one client or one response.
