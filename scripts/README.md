# Local development snapshots

On Apple Silicon, follow the [source build](../CONTRIBUTING.md#build-from-source) and [Linux build prerequisites](linux/README.md) with Python 3.12 or later and the OpenSSL CLI. Keep the official Blood 0.0.26 archive's three notice files next to the compiler. Run these commands from the repository root using a trusted commit.

```sh
blood pkg fetch
git diff --exit-code HEAD -- package.blood package.lock
BLOOD_OFFLINE=1 make BLOOD='blood --frozen' check
BLOOD_OFFLINE=1 make BLOOD='blood --frozen' check-release
python3 scripts/package.py --ref HEAD
cd "build/snapshots/$(git rev-parse HEAD)"
shasum -a 256 -c SHA256SUMS
tar -xzf blood-dav-*-macos-arm64.tar.gz
cd blood-dav-*-macos-arm64
shasum -a 256 -c SHA256SUMS
./blood-dav --memory --port 0
```

The script builds the selected commit from a Git archive, excluding local edits. It unpacks each snapshot and runs the HTTP and HTTPS suites against those executables, including request logging, HTML browsing, per-user roots and partial uploads. The macOS arm64 executable is ad hoc signed and links to the system libSystem library. Both static musl builds run in an isolated Linux VM, with QEMU user-mode translation for x86-64. The script publishes nothing.

After all checks pass, `build/snapshots/<full-commit>/` contains one tar.gz per target and a SHA-256 manifest. Each archive includes its own checksums, usage notes and notices for Blood and Unicode. Linux also includes the musl and GCC runtime notices from the pinned Debian packages. These notices apply to the upstream components. When the selected commit includes a project `LICENSE`, the script also copies that file to the archive root and includes it in the checksums.

For a repeatability check, save the outer manifest, rerun the same command with the same commit and toolchain, and compare both manifests. The archive writer fixes the order, timestamps, owners and file modes. Other compiler, linker or compression versions can change the bytes.

## Developer preview packages

Follow the [version policy](../CONTRIBUTING.md#preview-version-policy). From a clean checkout of the approved upstream `main` tip, use the Apple Silicon prerequisites above and authenticate GitHub CLI with release access. Run `python3 scripts/preview.py publish v0.7.1` with the approved tag. This command publishes publicly. It fetches locked packages, runs both check targets and packages all three executables. It verifies the manifest, rechecks the source and creates a GitHub prerelease at that commit with the matching notes. If publication is interrupted, inspect GitHub for a draft or tag before retrying. Never overwrite a published version.

For local verification without publication, run the checks above in a clean checkout of the exact release commit and use these commands in place of the snapshot packaging commands.

```sh
python3 scripts/package.py --preview --ref HEAD
cd "build/previews/$(git rev-parse HEAD)"
shasum -a 256 -c SHA256SUMS
```

Preview packages require a numeric project version and a project license. The packager checks each executable's `--version` against [package.blood](../package.blood) before accepting the build. Each archive names the version and platform. Its README identifies the exact commit. The macOS executable has an ad hoc signature and is not notarized.

## Snapshot evidence

The [3299ba8 report](../docs/conformance.md#standalone-packages) records two matching builds and 145 HTTP and HTTPS checks per archive. Each archive includes the MIT license. The [verified manifest](../docs/snapshots-3299ba8.sha256) applies to that exact build. The 6a0db19 packages and the earlier results below predate the project license.

### Earlier snapshot

The source at [8ef96ac](https://github.com/blood-labs/blood-dav/commit/8ef96ac) passed 46 Blood tests on the Mac. Each archive below passed all 56 external HTTP cases after unpacking. The Linux builds ran in an isolated Linux 6.12 ARM64 guest with no external network or host volumes. The guest used QEMU user emulation for x86-64. Separate [native GitHub runners](https://github.com/blood-labs/blood-dav/actions/runs/52607322762) built and tested this source on both Linux architectures.

| Target | Binary bytes | Archive bytes including notices | Runtime |
| --- | ---: | ---: | --- |
| macOS arm64 | 969,094 | 477,776 | Apple libSystem |
| Linux ARM64 | 980,696 | 566,941 | Static musl |
| Linux x86-64 | 1,052,792 | 567,193 | Static musl |

The macOS archive was also checked with curl on both backends. This is a local, ad hoc signed build without notarization. No public release was created. See [conformance](../docs/conformance.md) before testing clients.

## GitHub Action pins

The [root action](../action/README.md) installs a published server. Its archive digests depend on the server release commit, so the action pin follows publication. On an integration task branch run `python3 scripts/preview.py pin-action` with GitHub CLI. It downloads the release matching the project version, checks all three archives against the manifest and updates the archive and executable pins and server references. Review the digests against the original build.

Version the action independently so changes to its interface can ship without republishing the server. Update the examples in the action guide with the next `setup/vX.Y.Z` tag. Use a patch for compatible fixes or pin refreshes, a minor for new optional behavior and a major for breaking changes. The first namespaced tag is `setup/v1.1.0`. Keep the earlier `setup-v0.7.1` tag unchanged.

Run `node --test action/test/*.test.js` and merge through the normal integration process. After the three action jobs pass on main, tag that exact commit and verify the remote reference in a consumer workflow. Never move an existing tag. The action has no separate server build or binary release.
