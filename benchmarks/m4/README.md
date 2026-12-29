# Apple M4 disk comparison at b33de71

This snapshot measures blood-dav `b33de71edd2ffac4e506d8d734fb86f28414958b`
with Blood 0.0.26 on macOS 27.2.1 arm64, an Apple M4 and 16 GiB RAM.
It predates the [authenticated driver](../README.md). The M4 client used
anonymous IPv4 loopback, fresh HTTP/1.1 connections and private synthetic
disk roots. The two drivers have different workloads and timing boundaries.

The release passed 31 Blood tests and all 24 external tests. Lint emitted
five advisories. The 919,318-byte executable linked only libSystem according
to `otool -L`. Its single-file tar.gz was 444,539 bytes. All 245 measured
blood-dav processes exited with status 0. Median shutdown exceeded the 5 ms
project target.

## What the client observed

Times are medians in ms. Start includes process creation through a validated
4 KiB GET. Stop measures SIGTERM through process exit after that GET. The last
column gives aggregate PUT / GET MiB/s with 4 MiB bodies.

| Server | Start | Stop | Idle RSS MiB | 4 KiB PUT / GET | Depth 0 PROPFIND | 4 MiB PUT / GET |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| blood-dav b33de71 | 3.240 | 21.972 | 3.22 | 0.277 / 0.142 | 0.124 | 619 / 2614 |
| Apache 2.4.67 | 37.189 | 0.675 | 7.19 | 0.279 / 0.133 | 0.163 | 495 / 2795 |
| dufs 0.49.0 | 4.329 | 0.261 | 4.38 | 0.240 / 0.258 | 0.177 | 603 / 2456 |
| webdav 6.0.2 | 7.329 | 4.816 | 15.75 | 0.269 / 0.149 | 0.183 | 844 / 2161 |
| nginx 1.31.11 | 4.052 | 0.251 | 2.77 | 0.233 / 0.128 | unsupported | 1845 / 2229 |
| rclone 1.76.1 | 23.499 | 0.861 | 56.25 | 0.244 / 0.170 | 0.173 | 346 / 573 |
| WsgiDAV 4.4.1 | 80.006 | 0.979 | 35.81 | 0.347 / 0.267 | 0.328 | 740 / 966 |

- Each supported first request had 105 fresh processes across three passes.
  Setup preceded the clock. Refused connections retried after 0.5 ms. The
  first successful connection carried the request. For blood-dav, first GET
  p95 was 3.507 ms. Launch through validated Depth 0 PROPFIND on an empty
  root took 3.291 ms median and 4.132 ms p95. GET shutdown p95 was 22.371 ms.
- Two Apache processes returned valid GETs but required forced termination
  after five seconds. Both count in startup. The stop median covers 103
  completed exits. Apache launch times varied across sessions. A signal exit
  alone gives no evidence of graceful draining.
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

[comparison.csv](comparison.csv) comes from the original measurements in
[samples.jsonl](samples.jsonl). Recalculate it from the repository root with
the Python standard library.

```sh
python3 -B benchmarks/m4/summarize.py | diff -u benchmarks/m4/comparison.csv -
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

With the verified Blood 0.0.26 compiler on PATH, export the tested revision
to a temporary directory. Keep the M4 scripts in the current checkout.
Use a new output file for each run.

```sh
trial=$(mktemp -d)
git archive b33de71edd2ffac4e506d8d734fb86f28414958b | tar -x -C "$trial"
(cd "$trial" && make check && make release && otool -L build/blood-dav)
python3 -B benchmarks/m4/rerun.py --blood "$trial/build/blood-dav" \
  --bin-dir "$DAV_BIN" --out "$trial/result.jsonl"
python3 -B benchmarks/m4/summarize.py "$trial/result.jsonl" > "$trial/result.csv"
```

Add `--servers blood --smoke` for one round using only blood-dav and psutil.
The driver installs nothing. Each server listens only on 127.0.0.1, uses a
disposable directory and stops before the next process. A rerun produces
new samples. Keep them separate from this snapshot.

## Compact sample format

All durations in the JSON lines are integer nanoseconds. The CSV uses ms
and nearest-rank p95. Size and memory observations in the JSON are bytes.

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
  the raw file total and the compressed tar size.
