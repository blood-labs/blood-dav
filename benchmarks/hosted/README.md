# Hosted Linux results

[Run 52751184289](https://github.com/blood-labs/blood-dav/actions/runs/52751184289) tested the [v0.7.0 source at 32bcf76](https://github.com/blood-labs/blood-dav/commit/32bcf7674e6f052eb24f2352be1be4639755d87e). All **216 timed trials** passed. The workflow built blood-dav with Blood 0.0.26 on each runner. These measurements cover native Ubuntu builds. The downloadable Linux archives use static musl builds.

| Ubuntu runner | CPU model | Guest RAM | Job and data |
| --- | --- | ---: | --- |
| ubuntu-24.04 | AMD EPYC 7763 64-Core Processor | 15.61 GiB | [x86-64](https://github.com/blood-labs/blood-dav/actions/runs/52751184289/job/163268276783) · [hardware](52751184289/x86_64-runner.json) · [samples](52751184289/x86_64.json) |
| ubuntu-24.04-arm | Neoverse-N2 | 15.57 GiB | [Arm64](https://github.com/blood-labs/blood-dav/actions/runs/52751184289/job/163268277348) · [hardware](52751184289/arm64-runner.json) · [samples](52751184289/arm64.json) |

Each VM exposed four logical CPUs and ran Ubuntu 24.04.5 LTS, kernel `7.0.0-1020-azure`, with ext4. The [runner report](../runner.py) records the CPU model and total memory visible to Linux. The reference servers were Ubuntu Apache 2.4.58 with mod_dav_fs and prefork `-X`, and Ubuntu rclone v1.60.1-DEV with `serve webdav`. The sample files include binary hashes. Both downloaded ZIP digests matched GitHub’s artifact metadata.

## One short-lived server per test

Each fresh server handled 42 HTTP requests over loopback with an empty disk directory. The driver checked the initial Depth 0 PROPFIND, wrote ten 4 KiB files, checked a Depth 1 listing, read every byte back and verified each deletion. Each server ran first, second and last 12 times on each host. The [method](../ci.md) covers timing boundaries, connection policy and scheduling.

All times are median milliseconds except total p95. Total includes temporary setup, startup, the verified workload, shutdown, port rebind and cleanup. Ready ends at the first validated PROPFIND. CPU covers the server process. Memory is resident size at readiness and high-water mark immediately before stopping, in MiB. Every measured process exited without a forced kill. Apache and blood-dav exited with status 0. rclone terminated on SIGTERM.

### x86-64

| Benchmark | 🩸 **blood-dav** | Apache | rclone |
| :--- | ---: | ---: | ---: |
| Full run (ms) | **17.05** | 25.07 | 80.19 |
| Full run, p95 (ms) | **18.29** | 28.49 | 87.64 |
| Ready (ms) | **1.99** | 6.12 | 54.27 |
| Server CPU (ms) | **10.86** | 15.52 | 86.52 |
| Ready RSS (MiB) | **4.37** | 4.17 | 44.20 |
| Peak RSS (MiB) | **4.84** | 5.59 | 46.52 |
| Runs passed | **36/36** | 36/36 | 36/36 |

Untimed conditional writes · blood-dav pass · rclone fail · apache incomplete

### Arm64

| Benchmark | 🩸 **blood-dav** | Apache | rclone |
| :--- | ---: | ---: | ---: |
| Full run (ms) | **16.31** | 23.76 | 67.82 |
| Full run, p95 (ms) | **17.38** | 24.77 | 99.58 |
| Ready (ms) | **1.71** | 4.82 | 44.20 |
| Server CPU (ms) | **9.19** | 13.15 | 69.13 |
| Ready RSS (MiB) | **3.59** | 3.80 | 41.82 |
| Peak RSS (MiB) | **4.10** | 5.14 | 44.25 |
| Runs passed | **36/36** | 36/36 | 36/36 |

Untimed conditional writes · blood-dav pass · rclone fail · apache incomplete

Compared with Apache, blood-dav used **30% less server CPU time** on both runners. Median elapsed time fell by **32% on x86-64 and 31% on Arm64**. Peak RSS fell by 13% and 20% respectively, though Apache used less memory at readiness on x86-64. Compared with rclone, median elapsed time fell by **79% on x86-64 and 76% on Arm64**. Percentages use unrounded medians. With 36 trials the nearest-rank p95 is the second-slowest observation.

These numbers describe fresh, sequential fixtures on two runners. A test suite that starts a server once pays the startup cost once. Long-lived workloads, other versions, concurrency, authentication and TLS can change the result. Each client sent and retrieved the same file payload. This run measured neither external network traffic nor savings on a bill. It excludes package installation, compilation, job scheduling and unrelated tests.

## Conditional writes

Separate untimed processes checked duplicate creation and an unmatched If-Match. If a newly written file supplied a strong ETag, the driver also checked a valid replacement and an immediately stale edit. Results agreed across both architectures.

- Blood-dav returned 412 for both invalid writes, 204 for the current tag, then 412 for the stale one. The final bytes matched the valid write.
- Apache returned 412 for both invalid writes. Its fresh ETag was weak, so the current and stale strong-tag checks were skipped. Incomplete indicates a missing observation.
- This rclone build returned 201 to both invalid writes and the stale edit, replacing the previous bytes. Do not generalize these server results to other releases or to rclone as a client.

## Comparing blood-dav releases

For the effect of upgrading, see the [paired v0.5.0, v0.6.0 and v0.7.0 results](52747807145/README.md). That test ran all three versions on each host in balanced order. The historical runs below used separate machines.

## v0.6.0

[Run 52671075160](https://github.com/blood-labs/blood-dav/actions/runs/52671075160) tested [d7bfe59](https://github.com/blood-labs/blood-dav/commit/d7bfe5928843cac51dba12362bad05e7b5b155d1). See the [original report](https://github.com/blood-labs/blood-dav/blob/v0.6.0/benchmarks/hosted/README.md) and raw samples for [x86-64](52671075160/x86_64.json) and [Arm64](52671075160/arm64.json).

## v0.5.0

[Run 52658186267](https://github.com/blood-labs/blood-dav/actions/runs/52658186267) tested [02ddcaa](https://github.com/blood-labs/blood-dav/commit/02ddcaa2b5c07342ddc1cfb947bf57d647e756ed). See the [original report](https://github.com/blood-labs/blood-dav/blob/v0.5.0/benchmarks/hosted/README.md) and raw samples for [x86-64](52658186267/x86_64.json) and [Arm64](52658186267/arm64.json). The CPU models differed from the v0.6.0 run, so these figures do not isolate the effect of upgrading.

## v0.3.0

[Run 52649526188](https://github.com/blood-labs/blood-dav/actions/runs/52649526188) tested [f6b9390](https://github.com/blood-labs/blood-dav/commit/f6b9390a8ff5e3abbc7889727733f01f8768c3a3). See the [original report](https://github.com/blood-labs/blood-dav/blob/v0.3.0/benchmarks/hosted/README.md) and raw samples for [x86-64](52649526188/x86_64.json) and [Arm64](52649526188/arm64.json). The runners had different CPUs from the v0.5.0 run.

## v0.2.0

[Run 52640329397](https://github.com/blood-labs/blood-dav/actions/runs/52640329397) tested [bb2c10e](https://github.com/blood-labs/blood-dav/commit/bb2c10ecdae1fee84885e4d23c1348b88993aaa4). The [original report](https://github.com/blood-labs/blood-dav/blob/v0.2.0/benchmarks/hosted/README.md) and raw samples for [x86-64](52640329397/x86_64.json) and [Arm64](52640329397/arm64.json) remain available. Runner hardware can differ between runs.

## Previous two-CPU comparison

[Run 52619156088](https://github.com/blood-labs/blood-dav/actions/runs/52619156088) tested [this merge](https://github.com/blood-labs/blood-dav/commit/a9dc3f843facad5b2b6b3c7047044155df972938). Its tree matches [7c35e49](https://github.com/blood-labs/blood-dav/tree/7c35e49c0cb420469640fef248b79d97a8d47944). The server source is unchanged from [3299ba8](https://github.com/blood-labs/blood-dav/commit/3299ba8242467aa17cc9a16206ce4e4133047b08). Both jobs passed all **216 timed trials** combined.

| Ubuntu runner | CPU model | Guest RAM | Job and data |
| --- | --- | ---: | --- |
| ubuntu-24.04 | Intel Xeon 6973P-C | 7.75 GiB | [x86-64](https://github.com/blood-labs/blood-dav/actions/runs/52619156088/job/162828901496) · [hardware](52619156088/x86_64-runner.json) · [samples](52619156088/x86_64.json) |
| ubuntu-24.04-arm | Arm Neoverse-N2 | 7.72 GiB | [Arm64](https://github.com/blood-labs/blood-dav/actions/runs/52619156088/job/162828901931) · [hardware](52619156088/arm64-runner.json) · [samples](52619156088/arm64.json) |

Both jobs used Ubuntu 24.04.5 LTS, kernel `7.0.0-1020-azure` and ext4. The [runner report](../runner.py) records what Linux could see inside each VM. Memory is MemTotal in GiB. Future jobs can land on different machines.

Each job exposed two logical CPUs. It ran Blood 0.0.26 in release mode, Ubuntu Apache 2.4.58 with mod_dav_fs and prefork `-X`, and Ubuntu rclone v1.60.1-DEV with `serve webdav`. Package hashes appear in the job logs. Binary hashes and all 216 trials are in the JSON files. The archive ZIP digests matched the GitHub artifact metadata.

### Earlier x86-64

| Benchmark | 🩸 **blood-dav** | Apache | rclone |
| :--- | ---: | ---: | ---: |
| Full run (ms) | **10.95** | 16.35 | 60.71 |
| Full run, p95 (ms) | **12.16** | 20.77 | 71.96 |
| Ready (ms) | **1.45** | 3.74 | 41.05 |
| Server CPU (ms) | **6.69** | 8.91 | 56.42 |
| Ready RSS (MiB) | **4.30** | 4.23 | 44.16 |
| Peak RSS (MiB) | **4.54** | 5.65 | 46.45 |
| Runs passed | **36/36** | 36/36 | 36/36 |

Untimed conditional writes · blood-dav pass · rclone fail · apache incomplete

### Earlier Arm64

| Benchmark | 🩸 **blood-dav** | Apache | rclone |
| :--- | ---: | ---: | ---: |
| Full run (ms) | **20.37** | 24.41 | 75.27 |
| Full run, p95 (ms) | **24.51** | 29.18 | 112.58 |
| Ready (ms) | **2.09** | 5.16 | 47.08 |
| Server CPU (ms) | **11.23** | 13.77 | 67.66 |
| Ready RSS (MiB) | **3.57** | 3.80 | 41.75 |
| Peak RSS (MiB) | **3.76** | 5.14 | 43.95 |
| Runs passed | **36/36** | 36/36 | 36/36 |

Untimed conditional writes · blood-dav pass · rclone fail · apache incomplete

Compared with Apache, blood-dav used **25% less median server CPU on x86-64 and 18% less on Arm64**. Median elapsed time fell by 5.40 ms and 4.05 ms respectively. Compared with rclone, elapsed time fell by **82% and 73%** (49.76 ms and 54.91 ms). These are ratios of unrounded medians from the same job. Apache had lower x86-64 RSS at readiness. With 36 samples the nearest-rank p95 is the second-slowest observation.

## Earlier prefork run

[GitHub Actions run 52613602163](https://github.com/blood-labs/blood-dav/actions/runs/52613602163) measured [this test commit](https://github.com/blood-labs/blood-dav/commit/87436633b8a9905fa91ffe70488386e1760e4810). Its tree matches the [source and driver](https://github.com/blood-labs/blood-dav/tree/ccfb4b330e640f2b4dc45236181b13e76f6fdb0f). The server source is unchanged from [6a0db19](https://github.com/blood-labs/blood-dav/commit/6a0db197e5a28bdaf3dccfec7eae83b9c76c64df).

| Ubuntu 24.04 job | Image | Raw artifact |
| --- | --- | --- |
| [x86-64](https://github.com/blood-labs/blood-dav/actions/runs/52613602163/job/162809844717) | ubuntu24 20261129.29.1 | [36 trials per server](52613602163/x86_64.json) |
| [Arm64](https://github.com/blood-labs/blood-dav/actions/runs/52613602163/job/162809844303) | ubuntu24-arm64 20261213.212.1 | [36 trials per server](52613602163/arm64.json) |

These jobs also exposed two logical CPUs each. The earlier runner reports omitted model and memory. The workload and timing driver were the same. The two runs have separate results because different hosts can change the timings.

| CPU | Server | Ready ms | Total ms | Total p95 ms | CPU ms | Ready MiB | Peak MiB | Runs | Conditional |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| x86_64 | blood-dav | 2.36 | 14.83 | 26.05 | 9.22 | 4.35 | 4.53 | 36/36 | Pass |
| x86_64 | rclone | 60.26 | 86.86 | 92.44 | 83.10 | 44.21 | 46.50 | 36/36 | Fail |
| x86_64 | apache | 5.63 | 22.08 | 25.51 | 12.83 | 4.24 | 5.65 | 36/36 | Incomplete |
| aarch64 | blood-dav | 2.04 | 18.83 | 22.00 | 10.30 | 3.54 | 3.73 | 36/36 | Pass |
| aarch64 | rclone | 46.69 | 72.56 | 78.37 | 65.70 | 41.72 | 43.93 | 36/36 | Fail |
| aarch64 | apache | 4.97 | 23.17 | 24.71 | 13.23 | 3.80 | 5.14 | 36/36 | Incomplete |

Blood-dav used **28% less server CPU on x86-64 and 22% less on Arm64** than this Apache configuration, comparing median times. It finished the full fixture 7.26 ms and 4.34 ms sooner respectively. Compared with this rclone build, the median time difference was 72.03 ms and 53.73 ms. Apache had slightly lower x86-64 RSS when ready and a lower x86-64 total p95. With 36 samples, the nearest-rank p95 is the second-slowest observation.

## Earlier event MPM run

In [run 52612845524](https://github.com/blood-labs/blood-dav/actions/runs/52612845524), [source 72847df](https://github.com/blood-labs/blood-dav/tree/72847dfce35ba112922df669222ac00f06976e6d) used Apache event `-X`. The [tested merge](https://github.com/blood-labs/blood-dav/commit/1917ccca9bf957e3b6f32dd2505ee780a8f2ba7e) has the same tree. The event implementation uses a thread pool. The prefork comparison above uses one process for this sequential client.

| Job | blood-dav | rclone | Apache event | Evidence |
| --- | ---: | ---: | ---: | --- |
| [x86-64](https://github.com/blood-labs/blood-dav/actions/runs/52612845524/job/162807279355) | 36/36 | 36/36 | 36/36 | [All trials](52612845524/x86_64.json) |
| [Arm64](https://github.com/blood-labs/blood-dav/actions/runs/52612845524/job/162807279624) | 36/36 | 36/36 | 35/36 | [Attempt 1](52612845524/arm64-attempt1.json) |
| [Arm64 rerun](https://github.com/blood-labs/blood-dav/actions/runs/52612845524/job/162808429498) | 36/36 | 36/36 | 35/36 | [Attempt 2](52612845524/arm64-attempt2.json) |

Each affected Apache process completed all 42 requests, then exited with signal 11 during shutdown. The cause is unknown. Both attempts failed the job. They have no Apache percentile summary and are excluded from the comparison, as is the x86-64 event control. See [#74](https://github.com/blood-labs/blood-dav/issues/74).

## Recompute the tables

Run from the repository root. The [script](../ci_table.py) checks the driver digest, completeness, port cleanup and every percentile against the raw measurements.

```sh
python3 benchmarks/ci_table.py --columns benchmarks/hosted/52751184289/x86_64.json benchmarks/hosted/52751184289/arm64.json
python3 benchmarks/ci_table.py --columns benchmarks/hosted/52671075160/x86_64.json benchmarks/hosted/52671075160/arm64.json
python3 benchmarks/ci_table.py --columns benchmarks/hosted/52658186267/x86_64.json benchmarks/hosted/52658186267/arm64.json
python3 benchmarks/ci_table.py --columns benchmarks/hosted/52649526188/x86_64.json benchmarks/hosted/52649526188/arm64.json
python3 benchmarks/ci_table.py --columns benchmarks/hosted/52640329397/x86_64.json benchmarks/hosted/52640329397/arm64.json
python3 benchmarks/ci_table.py --columns benchmarks/hosted/52619156088/x86_64.json benchmarks/hosted/52619156088/arm64.json
python3 benchmarks/ci_table.py benchmarks/hosted/52613602163/x86_64.json benchmarks/hosted/52613602163/arm64.json
```
