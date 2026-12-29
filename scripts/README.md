# Local development snapshots

On Apple Silicon, follow the [Linux build prerequisites](linux/README.md) with Python 3.12 or later. Keep the official Blood 0.0.26 archive's three notice files next to the compiler. Run these commands from the repository root using a trusted commit.

```sh
blood pkg fetch
make check
python3 scripts/package.py --ref HEAD
cd "build/snapshots/$(git rev-parse HEAD)"
shasum -a 256 -c SHA256SUMS
tar -xzf blood-dav-*-macos-arm64.tar.gz
cd blood-dav-*-macos-arm64
shasum -a 256 -c SHA256SUMS
./blood-dav --memory --port 0
```

The script builds the selected commit from a Git archive, excluding local edits. It unpacks each snapshot and runs the HTTP suites against those executables. The macOS arm64 executable is ad hoc signed and links to the system libSystem library. Both static musl builds run in an isolated Linux VM, with QEMU user-mode translation for x86-64. The script publishes nothing.

After all checks pass, `build/snapshots/<full-commit>/` contains one tar.gz per target and a SHA-256 manifest. Each archive includes its own checksums, usage notes and notices for Blood and Unicode. Linux also includes the musl and GCC runtime notices from the pinned Debian packages. These notices apply to the upstream components.

For a repeatability check, save the outer manifest, rerun the same command with the same commit and toolchain, and compare both manifests. The archive writer fixes the order, timestamps, owners and file modes. Other compiler, linker or compression versions can change the bytes.

## Tested development snapshot

The source at [8ef96ac](https://github.com/blood-labs/blood-dav/commit/8ef96ac) passed 46 Blood tests on the Mac. Each archive below passed all 56 external HTTP cases after unpacking. The Linux builds ran in an isolated Linux 6.12 ARM64 guest with no external network or host volumes. The guest used QEMU user emulation for x86-64. Separate [native GitHub runners](https://github.com/blood-labs/blood-dav/actions/runs/52607322762) built and tested this source on both Linux architectures.

| Target | Binary bytes | Archive bytes including notices | Runtime |
| --- | ---: | ---: | --- |
| macOS arm64 | 969,094 | 477,776 | Apple libSystem |
| Linux ARM64 | 980,696 | 566,941 | Static musl |
| Linux x86-64 | 1,052,792 | 567,193 | Static musl |

The macOS archive was also checked with curl on both backends. This is a local, ad hoc signed build without notarization. No public release was created. See [conformance](../docs/conformance.md) before testing clients.
