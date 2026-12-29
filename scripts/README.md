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
