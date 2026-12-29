# Apple M1 Pro measurements

## Current Digest smoke test

On the M1 Pro, the [6a0db19 release](https://github.com/blood-labs/blood-dav/commit/6a0db197e5a28bdaf3dccfec7eae83b9c76c64df) passed all 18 quick workload groups. This [short validation run](6a0db19.json) used Digest SHA-256, 35 fresh processes per backend, Blood 0.0.26 and macOS 27.2.1 arm64. The computer was also running development checks. These results include scheduling delays. The longer historical run below used a different binary and authentication scheme.

| Backend | Ready p50 / p95, ms | Stop p50 / p95, ms | Peak RSS p50, MiB |
| --- | ---: | ---: | ---: |
| Disk | 6.25 / 10.93 | 0.84 / 1.53 | 4.08 |
| Memory | 7.88 / 25.93 | 1.09 / 3.38 | 3.92 |

Readiness includes a 401 followed by an authenticated HEAD. Both medians were under 10 ms. Both p95 values exceeded it. The lifecycle also checks PUT, exact GET bytes, termination and port rebind.

```sh
make release
python3 -B benchmarks/run.py --cycles 35 --version-label "$(git rev-parse HEAD) release" --output build/quick.json
```

## Historical Basic baseline

Tested the [bbb60b8 release build](https://github.com/blood-labs/blood-dav/commit/bbb60b87566aa306fbdf6901fea6b8170e489cf4) on macOS 27.2.1 arm64, eight logical CPUs, Blood 0.0.26, Python 3.14.6 and loopback with one temporary Basic account. No hosted runner or application tests are included. The 969,078-byte executable links only libSystem. The M4 comparison uses its own workload and authentication settings.

## One thousand lifecycles per backend

All 2,000 processes completed a challenge, authenticated HEAD, PUT, byte-checked GET, SIGTERM and port rebind. Ready ends at the authenticated HEAD. Stop runs from SIGTERM to reaping the child. Total includes temporary setup, the client work, rebind and cleanup. Each cell is p50 / p95 / p99 in milliseconds.

| Backend | Ready | Stop | Total | Server CPU |
| --- | ---: | ---: | ---: | ---: |
| disk | 6.053 / 9.281 / 13.495 | 0.822 / 1.171 / 2.498 | 9.184 / 13.606 / 19.120 | 4.831 / 6.056 / 6.662 |
| memory | 6.119 / 10.534 / 17.916 | 0.846 / 1.304 / 2.802 | 8.799 / 14.084 / 22.821 | 4.448 / 5.550 / 6.964 |

## Workloads

Each group below ran in a fresh process. Rates include the local Python client. For listings the measured operation is a validated Depth 1 PROPFIND, excluding initial population from response time. Peak RSS includes that setup. Stored bytes are the maximum logical file contents at one time, excluding representation, directory metadata, in-flight buffers and copies. The Python driver and OS file cache are separate from child RSS. Do not subtract the maximum logical size from peak RSS to infer precise overhead.

| Backend | Workload | Peak stored MiB | Idle / peak RSS MiB | CPU ms | Result |
| --- | --- | ---: | ---: | ---: | --- |
| disk | small | 39.062 | 3.22 / 3.86 | 14997.5 | 2,360 requests/s |
| disk | listing-10 | 0.039 | 3.25 / 3.91 | 13.6 | 0.587 / 1.267 / 1.267 ms p50 / p95 / p99 |
| disk | listing-1000 | 3.906 | 3.22 / 8.09 | 679.5 | 31.054 / 56.864 / 56.864 ms p50 / p95 / p99 |
| disk | listing-10000 | 39.062 | 3.25 / 39.02 | 7083.2 | 326.201 / 508.175 / 508.175 ms p50 / p95 / p99 |
| disk | transfer | 1024.000 | 3.20 / 3.34 | 4729.5 | 463.1 / 1684.2 MiB/s PUT / GET |
| disk | mixed-1 | 0.004 | 3.25 / 3.64 | 40.0 | 1,274 requests/s |
| disk | mixed-8 | 0.031 | 3.23 / 4.81 | 319.8 | 2,572 requests/s |
| disk | mixed-32 | 0.125 | 3.22 / 5.27 | 1133.9 | 4,548 requests/s |
| memory | small | 39.062 | 3.22 / 56.66 | 6371.1 | 3,089 requests/s |
| memory | listing-10 | 0.039 | 3.16 / 3.77 | 7.2 | 0.257 / 0.574 / 0.574 ms p50 / p95 / p99 |
| memory | listing-1000 | 3.906 | 3.16 / 14.16 | 117.4 | 2.525 / 2.819 / 2.819 ms p50 / p95 / p99 |
| memory | listing-10000 | 39.062 | 3.17 / 91.39 | 1184.2 | 23.498 / 47.361 / 47.361 ms p50 / p95 / p99 |
| memory | mixed-1 | 0.004 | 3.22 / 3.52 | 16.5 | 2,245 requests/s |
| memory | mixed-8 | 0.031 | 3.17 / 4.44 | 142.7 | 4,347 requests/s |
| memory | mixed-32 | 0.125 | 3.17 / 5.00 | 339.5 | 3,750 requests/s |

Every selected workload passed. Each backend created 10,000 files, read, replaced, verified, deleted and checked absence for each one. Conditional mutation cases ran separately. The memory backend caps an individual PUT at 16 MiB. Only disk ran the three 1 GiB round trips. On disk the peak RSS during the 1 GiB test remained below 4 MiB. A 10,000-entry XML listing requires substantially more memory. Idle and peak values answer different questions.

## Local CI fixture

The [job driver](../job.py) shuffles the three preinstalled servers in each of 35 rounds per profile. Each job creates an isolated root and credentials, launches the server, verifies authentication, creates ten 4 KiB files, checks a Depth 1 listing, reads and verifies the bytes, deletes each file and verifies absence. It stops the child, checks port release and removes the root. The second profile also replaces and verifies each file before deletion. The driver exits nonzero if any job fails.

| Profile | Server | Passed | Total ms p50 / p95 / p99 | Server CPU ms p50 |
| --- | --- | ---: | ---: | ---: |
| shared | blood-dav | 35/35 | 29.887 / 163.029 / 267.724 | 14.989 |
| shared | Apache 2.4.67 | 35/35 | 678.391 / 826.043 / 826.628 | 127.468 |
| shared | rclone 1.76.1 | 35/35 | 94.593 / 156.659 / 273.437 | 85.413 |
| replace | blood-dav | 35/35 | 75.452 / 352.047 / 621.510 | 32.515 |
| replace | Apache 2.4.67 | 35/35 | 892.663 / 1378.942 / 1383.309 | 245.050 |
| replace | rclone 1.76.1 | 0/35 | — | — |

On replacement, rclone returned 201 for an existing resource in all 35 jobs. The driver expected 200 or 204 and stopped each failed job there. Those runs are excluded from timing comparisons. Apache uses macOS httpd with a temporary bcrypt password file. Password hashing and checking affect this configuration. The child CPU column excludes setup helpers such as htpasswd. Do not extrapolate these times to a different authentication policy, an entire app pipeline, downloads, bandwidth usage or billing.

## Reproduce

Run from the repository root on an Apple Silicon Mac with the pinned build, system httpd and rclone 1.76.1. See the [driver documentation](../README.md) for the schema and validation rules. Each compressed JSON file in this directory is a lossless record of the original samples, with whitespace compacted.

```sh
make release
python3 -B benchmarks/run.py --mode disk --full --version-label 'bbb60b8 M1 Pro release' --output build/disk.json
python3 -B benchmarks/run.py --mode memory --full --only lifecycle conditions small listing mixed --version-label 'bbb60b8 M1 Pro release' --output build/memory.json
python3 -B benchmarks/job.py --blood-dav build/blood-dav --apache /usr/sbin/httpd --rclone "$(command -v rclone)" --output build/shared.json
python3 -B benchmarks/job.py --blood-dav build/blood-dav --apache /usr/sbin/httpd --rclone "$(command -v rclone)" --replace --output build/replace.json
gzip -dc benchmarks/m1/metrics8-disk.json.gz > build/original-disk.json
```
