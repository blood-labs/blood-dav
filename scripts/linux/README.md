# Static Linux builds from Apple Silicon

Use this recipe to make two standalone musl executables and optionally exercise both in an ephemeral Linux VM. The tools and guest packages stay on the build machine. The server needs none of them at runtime.

## Run

Use a trusted, committed revision. From the repository root, check out the revision, install [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26) and its macOS command-line prerequisites, and put `blood` on your PATH. You also need Python 3, Git and LLVM's `ld.lld`. If the latter isn't on PATH, the script uses the `rust-lld` bundled with a local Apple Silicon Rust toolchain. The tested host used Apple Clang 21 and Rust 1.93.1 with LLD 21.1.8.

```sh
blood pkg fetch
python3 scripts/linux/build.py --vm
```

Omit `--vm` for just the cross-builds. To test a different local commit with the same dependency lock, add `--ref <commit>`. The build runs from a Git archive, so uncommitted edits are excluded. Run [host checks](../../CONTRIBUTING.md#reproduce-the-linux-checks) separately.

Look under `build/linux/<full-commit>/` for the stripped executables and, with `--vm`, the serial test transcript in `guest.log`. The script prints SHA-256 for each executable and rejects outputs that `file` does not identify as static ELF. Cached downloads live under `build/linux/downloads/`. They are checked again before reuse.

## Toolchain and guest

- The build script fetches Debian trixie packages over HTTPS and verifies each against [debian.lock](debian.lock) before extracting files. It does not install packages or invoke Debian maintainer scripts. Each target uses musl-dev and the matching GCC startup objects and runtime archives. Blood compiles in frozen, offline mode with the target sysroot and LLD.
- The optional guest uses [vfkit 0.6.4](https://github.com/crc-org/vfkit/releases/tag/v0.6.4), checked against its release digest and macOS code signature. It boots Debian's arm64 cloud kernel in Apple's Virtualization framework with two virtual CPUs and 768 MiB of RAM. It has only a RAM filesystem, a serial log, a random device and guest loopback. No host volume or external network adapter is attached.
- Guest Python runs the loopback, request logging, HTML browsing, transport, request body, file, partial upload, authentication, per-user root, CORS, listener, property, lock, URI alias and HTTPS suites against both executables. The arm64 binary runs directly in the Linux guest. The x86-64 binary runs through QEMU user-mode translation in that guest. Use native hardware for x86-64 performance figures or architecture-specific release qualification.
- The [guest init script](init) assigns two synthetic addresses to loopback, one each from the RFC 1918 and RFC 6598 ranges. The [private listener test](../../tests/private_vm.py) verifies HTTPS, account requirements, CORS and file operations with both storage modes. The guest cannot reach another device or a VPN.
- The guest shuts down after testing. The host requires an explicit guest success marker and enforces a timeout. The init script runs only as guest PID 1.

To refresh a Debian pin, start with the [trixie Release metadata](https://deb.debian.org/debian/dists/trixie/Release) and verify the SHA-256 of the matching `main/binary-<arch>/Packages.xz` index. Copy the package's `Filename` and `SHA256` from that index, review the new inputs and rerun both targets. Mirrors eventually retire superseded binaries. Preserve verified caches or retrieve the exact pinned packages from [Debian Snapshot](https://snapshot.debian.org/) when reproducing older builds.
