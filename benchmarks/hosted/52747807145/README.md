# v0.7.0 candidate compared with v0.5.0 and v0.6.0

**The disk regression in v0.6.0 is gone on this workload.** On [GitHub Actions run 52747807145](https://github.com/blood-labs/blood-dav/actions/runs/52747807145), the candidate used **33–43% less server CPU** and finished in **21–36% less time** than v0.6.0. Against v0.5.0, CPU time fell on all four machines. Only Linux x86-64 showed a clear elapsed-time win.

## Fresh disk root

Each row compares three native builds on the same machine. Times are medians in milliseconds for the [42-request fixture](../../paired.md#reading-the-measurements), including setup and teardown. Server CPU includes user and system time for the child process. Each cycle ran each build once in balanced order.

| Machine | Cycles | v0.5.0 | v0.6.0 | v0.7.0 | CPU vs v0.5.0 | Faster than v0.5.0 by elapsed time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Ubuntu x86-64](x86_64-runner.json) | 36 | 10.613 | 15.106 | **9.701** | 23% less | 31/36 |
| [Ubuntu Arm64](arm64-runner.json) | 36 | 18.574 | 23.326 | 18.475 | 11% less | 17/36 |
| Apple M1 Pro | 144 | 21.075 | 33.244 | 20.716 | 10% less | 79/144 |
| Apple M4 | 144 | 12.518 | 20.128 | 12.704 | 9% less | 64/144 |

The Arm64 runner's two medians differ by just 0.099 ms. In a typical matched pair the candidate took 0.041 ms longer. The M4 was also slightly slower than v0.5.0. Treat all three Arm machines as close on elapsed time.

| Machine | CPU v0.5.0 | CPU v0.6.0 | CPU v0.7.0 | p95 elapsed v0.5.0 | p95 elapsed v0.6.0 | p95 elapsed v0.7.0 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ubuntu x86-64 | 8.167 | 11.027 | 6.325 | 12.186 | 448.963 | 13.980 |
| Ubuntu Arm64 | 11.528 | 15.380 | 10.247 | 20.473 | 24.365 | 19.599 |
| Apple M1 Pro | 12.728 | 23.731 | 11.418 | 29.310 | 45.094 | 29.047 |
| Apple M4 | 6.840 | 13.738 | 6.215 | 14.051 | 21.697 | 14.055 |

The x86-64 run retained three v0.6.0 trials above 300 ms. Their cause is unknown. The candidate's p95 was higher than v0.5.0 on that runner. Median peak RSS rose from 4,788 to 5,072 KiB on x86-64 and from 3,992 to 4,204 KiB on Arm64. A shorter local workload does not imply the same savings in total CI minutes.

## Where the change helps

Creation dates still survive a restart. A plain file creation or deletion can now append a bounded record instead of replacing all properties. See the [upgrade and recovery guide](../../../docs/property-recovery.md#incremental-file-changes-in-v070) before using a previous disk root.

The [control workloads](../../paired.md#storage-and-upload-controls) each used 36 cycles per build. All values below are median milliseconds. The last two rows time a single DELETE among 1,000 other files with stored metadata. The test also checks the new file, a same-size edit, stale writes, restart and neighboring files.

| Operation | Machine | v0.5.0 | v0.6.0 | v0.7.0 |
| --- | --- | ---: | ---: | ---: |
| Disk with text/plain PUT | x86-64 | 16.260 | 14.393 | 13.313 |
| Disk with text/plain PUT | Arm64 | 24.566 | 22.681 | 21.976 |
| Memory with untyped PUT | x86-64 | 8.631 | 8.527 | 7.725 |
| Memory with untyped PUT | Arm64 | 15.480 | 15.500 | 15.933 |
| DELETE among 1,000 | x86-64 | 0.723 | 3.752 | 0.401 |
| DELETE among 1,000 | Arm64 | 1.050 | 3.681 | 0.598 |

## Reproduce the comparison

Use the [paired driver](../../paired.md) with Blood 0.0.26 and the [candidate source](https://github.com/blood-labs/blood-dav/commit/a594a116cae302d0d541cc8c63ae39bd5a6d507c). Both Ubuntu 24.04 runners used four vCPUs, about 16 GiB of RAM and ext4. The Macs ran macOS 27.2.1. The independently built Mac executables matched byte for byte. The Linux jobs compiled the proposed merge, recorded in [build identities](builds.json). The local driver leaves the Mac candidate commit field empty.

[Fixture timings](fixtures.csv) and [large-root timings](roots.csv) retain the Linux and M1 samples, including order. The M4 numbers are independent summaries. In the fixture file, `paired` is the original disk workload. The other batches each vary storage, media type or both. Empty RSS cells indicate macOS. Compute percentiles within each machine, workload and version by nearest rank. Subtract the reference from the candidate within each cycle to compare paired differences. Use the separate [v0.7.0 comparison with Apache and rclone](../README.md) for cross-server measurements.
