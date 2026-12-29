# Apple M4 disk comparison at bbb60b8

See the [separate M4 comparison at 6a0db19](6a0db19/README.md) for the newer
seven-server run and paired shutdown measurements against this release.

The candidate met the 5 ms SIGTERM target. After a validated GET, shutdown took
0.334 ms at the median and 0.532 ms at p99. A second test paired both
revisions in random order. All 1,000 candidate processes in that test exited
within 5 ms, with a maximum of 2.116 ms.

The tested commit was `bbb60b87566aa306fbdf6901fea6b8170e489cf4` on
macOS 27.2.1 arm64 with an Apple M4, 16 GiB RAM and Blood 0.0.26. This
driver uses anonymous IPv4 loopback, fresh HTTP/1.1 connections and
disposable disk storage. The [authenticated driver](../README.md) has
different workloads and timing boundaries.

## SIGTERM before and after

Times are milliseconds from sending SIGTERM through blocking wait. Each
column shows p50 / p95 / p99. Both releases used the same disk harness.

| Revision | After GET, 105 trials | After PROPFIND, 105 trials | Paired GET, 1,000 trials per revision |
| --- | ---: | ---: | ---: |
| b33de71 | 21.972 / 22.371 / 22.613 | 21.982 / 22.377 / 22.447 | 21.946 / 22.598 / 22.829 |
| bbb60b8 | 0.334 / 0.449 / 0.532 | 0.337 / 0.451 / 0.479 | 0.440 / 0.737 / 1.094 |

The first two columns compare separately recorded runs. The paired test
used the retained release at `b33de71edd2ffac4e506d8d734fb86f28414958b`
and the new release on the same machine, one fresh process at a time.
Each pair tested both binaries with a randomized order. Every recorded
blood-dav lifecycle in these groups returned exit code 0. The previous
release exceeded 5 ms in every pair. The candidate uses one interruptible
accept on the shared listener. Other code changed too, so this comparison
cannot attribute the difference to one change in isolation.

## Build and packaging

`make check` passed 41 Blood tests and 53 external Python tests. Lint emitted
five advisories. All 53 Python tests passed again on the release, including
cancellation of an active upload with waiting clients and cleanup of its
staging file. Those tests check behavior. The percentiles above cover
shutdown after completed requests.

| Measured file | Bytes | Single-file tar.gz bytes |
| --- | ---: | ---: |
| Unmodified release used for timings | 969,078 | 466,327 |
| Separate copy produced by macOS strip | 969,096 | 466,344 |

Plain gzip of the release was 466,253 bytes. Stripping did not reduce its
size here. `otool -L` listed only libSystem. Idle RSS was 3.234 MiB and
macOS physical footprint was 1.969 MiB.

## Seven-server results

Times are medians in ms. Start includes process creation through a validated
4 KiB GET. Stop measures SIGTERM through process exit after that GET. The
last column shows aggregate PUT / GET MiB/s with 4 MiB bodies.

| Server | Start | Stop | Idle RSS MiB | 4 KiB PUT / GET | Depth 0 PROPFIND | 4 MiB PUT / GET |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| blood-dav bbb60b8 | 3.438 | 0.334 | 3.23 | 0.279 / 0.133 | 0.128 | 733 / 2825 |
| Apache 2.4.67 | 9.212 | 0.699 | 7.19 | 0.284 / 0.130 | 0.148 | 504 / 2724 |
| dufs 0.49.0 | 4.468 | 0.280 | 4.39 | 0.225 / 0.243 | 0.170 | 510 / 1966 |
| webdav 6.0.2 | 7.890 | 4.755 | 15.70 | 0.282 / 0.152 | 0.176 | 893 / 2396 |
| nginx 1.31.11 | 4.235 | 0.274 | 2.78 | 0.252 / 0.131 | unsupported | 1750 / 2113 |
| rclone 1.76.1 | 25.494 | 0.965 | 56.09 | 0.246 / 0.172 | 0.146 | 317 / 607 |
| WsgiDAV 4.4.1 | 90.106 | 1.108 | 35.84 | 0.339 / 0.262 | 0.332 | 704 / 961 |

- Each supported first request had 105 fresh processes across three passes.
  Setup preceded the clock. The first successful connection carried the
  request. The client retried refused connections after 0.5 ms. Blood-dav
  launch through GET took 3.438 / 4.161 / 4.630 ms at p50 / p95 / p99.
  Launch through validated Depth 0 PROPFIND on an empty root took
  3.479 / 4.209 / 5.273 ms.
- One Apache process returned a valid GET but required forced termination
  after five seconds. Its GET counts in startup. The stop median covers 104
  completed exits. Apache startup varied across sessions. Other servers may
  terminate by signal. Exit timing alone cannot show graceful draining.
- The client shuffled server order, rotated workload order, alternated file
  contents and discarded two warmups per batch. Each server completed 200
  pairs of 4 KiB, 50 of 1 MiB and 25 of 4 MiB. The last size exercises
  blood-dav's fixed-length upload streaming path above 1 MiB. GET timing
  includes byte comparison. An untimed disk read followed each pair. Divide
  total payload MiB by total timed seconds in each direction. These short
  transfers include client overhead and warm filesystem caches. They do
  not measure sustained disk speed, durable writes or concurrency.
- Each supported warm PROPFIND had 200 samples including DAV XML validation.
  Server CPU is the batch change in user plus system time per request or
  PUT/GET pair. Memory is the median of five processes one idle second after
  GET. RSS and the macOS physical footprint are separate columns in the CSV.
  Archive sizes use normalized tar metadata and gzip level 9. Apache includes
  its universal executable and five loaded modules. WsgiDAV includes its
  launcher and runtime packages but excludes Python and bytecode.

## Relative server CPU

Each entry gives mean server CPU ms per verified PUT/GET pair or PROPFIND,
followed by that value divided by the blood-dav value in the same column.
A ratio below 1 indicates less server CPU for this workload. CPU excludes
the client. These ratios do not measure elapsed speed or DAV coverage.

| Server | 4 KiB | 1 MiB | 4 MiB | Depth 0 PROPFIND |
| --- | ---: | ---: | ---: | ---: |
| blood-dav bbb60b8 | 0.317 / 1.00× | 1.237 / 1.00× | 4.585 / 1.00× | 0.048 / 1.00× |
| Apache 2.4.67 | 0.287 / 0.90× | 2.108 / 1.70× | 8.265 / 1.80× | 0.064 / 1.35× |
| dufs 0.49.0 | 0.432 / 1.36× | 2.772 / 2.24× | 11.194 / 2.44× | 0.094 / 1.97× |
| webdav 6.0.2 | 0.411 / 1.30× | 1.508 / 1.22× | 5.063 / 1.10× | 0.137 / 2.87× |
| nginx 1.31.11 | 0.280 / 0.88× | 0.840 / 0.68× | 3.202 / 0.70× | — |
| rclone 1.76.1 | 0.364 / 1.15× | 5.190 / 4.19× | 20.477 / 4.47× | 0.061 / 1.27× |
| WsgiDAV 4.4.1 | 0.446 / 1.41× | 2.459 / 1.99× | 9.041 / 1.97× | 0.223 / 4.66× |

## Correctness limits

Each check ran ten times. Depth 0 required one DAV multistatus response for
the root collection with successful properties. Depth 1 also required the
seeded file. The six PUT cases covered create-only on absent and existing
paths, current and mismatched If-Match, and a previous ETag after either a
length change or immediate equal-size replacement. Rejections required 412
and preserved bytes through both GET and a disk read.

- blood-dav, Apache, dufs and webdav passed all 80 checks.
- WsgiDAV passed 70. It reused the prior ETag and accepted the previous
  client's write in all ten equal-size cases.
- rclone passed 40. It returned 201 and replaced bytes in all four rejection
  cases. Stock nginx passed 20, returned 204 in those four cases and 405 at
  both PROPFIND depths. Unsupported operations and failed rejection batches
  have no latency results.
- Successful replacements required a 2xx response and the expected bytes.
  dufs, webdav and rclone returned 201 on overwrite. The other servers
  returned 204. These checks cover a subset of WebDAV behavior.

## Audit and rerun

[comparison.csv](comparison.csv) summarizes [samples.jsonl](samples.jsonl).
[shutdown.csv](shutdown.csv) also uses [before.jsonl](before.jsonl), the
previous blood-dav lifecycle observations from d511714, and
[paired.jsonl](paired.jsonl), the new paired trials. Verify both CSV files
from the repository root with the Python standard library.

```sh
python3 -B benchmarks/m4/summarize.py | diff -u benchmarks/m4/comparison.csv -
python3 -B benchmarks/m4/shutdown.py | diff -u benchmarks/m4/shutdown.csv -
```

The compact replay driver uses the original recipes and measurement boundaries.
Use Python 3.11.17 with psutil 7.2.2. For a full run, install WsgiDAV 4.4.1
and Cheroot 11.1.2 in that interpreter's virtual environment. The recorded
package set also used defusedxml 0.7.1, jaraco.functools 4.6.0, Jinja2 3.1.6,
json5 0.18.0, MarkupSafe 3.0.4, more-itertools 11.2.1 and PyYAML 6.0.5.

Set `DAV_BIN` to a directory with the macOS arm64 releases of `dufs`,
`rclone`, `webdav` (the v6.0.2 darwin-arm64-webdav archive) and a stock
`nginx` built with `--with-http_dav_module --without-http_rewrite_module
--without-http_gzip_module`. The driver uses system Apache in single-process
mode, nginx with one foreground worker and rclone with VFS file caching off.
[servers.py](servers.py) contains the complete local configurations.

Put the verified Blood 0.0.26 compiler on PATH. Export both revisions into
a fresh temporary directory. Run the scripts from the current checkout.
The output paths must be new.

```sh
trial=$(mktemp -d)
mkdir "$trial/old" "$trial/new"
git archive b33de71edd2ffac4e506d8d734fb86f28414958b | tar -x -C "$trial/old"
git archive bbb60b87566aa306fbdf6901fea6b8170e489cf4 | tar -x -C "$trial/new"
(cd "$trial/old" && make release)
(cd "$trial/new" && make check && make release && otool -L build/blood-dav)
python3 -B benchmarks/m4/rerun.py --blood "$trial/new/build/blood-dav" \
  --bin-dir "$DAV_BIN" --out "$trial/result.jsonl"
python3 -B benchmarks/m4/summarize.py "$trial/result.jsonl" > "$trial/result.csv"
python3 -B benchmarks/m4/shutdown.py --measure \
  "$trial/old/build/blood-dav" "$trial/new/build/blood-dav" --pairs "$trial/pairs.jsonl"
python3 -B benchmarks/m4/shutdown.py --after "$trial/result.jsonl" \
  --pairs "$trial/pairs.jsonl" > "$trial/shutdown.csv"
```

The last command keeps the original `before.jsonl` as the historical
comparison. To replace that input, run the disk driver on the older binary
and pass the resulting JSON lines via `--before`.

Add `--servers blood --smoke` to `rerun.py` for a blood-dav-only check.
The driver installs nothing. Each server listens only on 127.0.0.1, uses a
disposable directory and stops before the next process. A rerun produces
new samples. Keep them separate from this snapshot.

## Compact sample format

All durations in the JSON lines are integer nanoseconds. The CSV uses ms
and reports medians (p50) with nearest-rank p95 and p99. With fewer than
100 observations p99 is the maximum. Size and memory observations in the
JSON are bytes. CSV columns named `small`, `large` and `stream` refer to
4 KiB, 1 MiB and 4 MiB respectively.

- GET and PROPFIND group ordered trials by server and pass. Each array holds
  time to connect, time to validation, SIGTERM time and exit code. The final
  two fields are null after a timeout.
- WORK and REVALIDATE contain checks. XML entries hold status and validation
  outcome. PUT entries hold status, expected bytes seen over GET, expected
  bytes on disk and reuse of the earlier ETag when applicable.
- Transfer arrays hold PUT duration, GET duration and PUT status. A pair is
  retained only after a successful GET and disk check. PF0 holds validated
  Depth 0 durations. CPU is the server's total for each timed batch.
- REJECT times duplicate creation and wrong-tag PUT separately. A failed
  warmup records status and both byte checks instead of timings.
- STREAM holds the one-second memory sample and 4 MiB pairs. SIZE holds
  the raw file total and the compressed tar size, plus plain gzip and
  separate strip measurements for blood-dav.
- Paired rows use the same lifecycle array. Match positions by run and
  offset across the two sides, with 20 groups of 50 pairs. A timeout is
  reported separately and excluded from the completed-exit distribution.
