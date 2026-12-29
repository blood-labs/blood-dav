# Apple M4 disk comparison at 6a0db19

This run tested `6a0db197e5a28bdaf3dccfec7eae83b9c76c64df` on an Apple M4
with 16 GiB RAM and macOS 27.2.1 arm64. Blood 0.0.26 built the release.
The seven servers ran one at a time with anonymous HTTP on IPv4 loopback,
disposable disk roots and warm filesystem caches. The
[authenticated benchmark](../../README.md) uses different requests and
timing boundaries. Compare the servers within this run.

## Seven servers

Start is the median time from launching a process through validating a 4 KiB
GET. Stop runs from SIGTERM to process exit after that GET. Request times
are medians. Transfer rates divide total MiB by total timed seconds for
each direction. A dash marks an unsupported operation.

| Server | Start ms | Stop ms | Idle RSS MiB | 4 KiB PUT / GET ms | Depth 0 PROPFIND ms | 4 MiB PUT / GET MiB/s | Checks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| blood-dav 6a0db19 | 5.856 | 0.703 | 3.86 | 0.621 / 0.334 | 0.232 | 554 / 2107 | 80/80 |
| Apache 2.4.67 | 15.847 | 1.351 | 7.22 | 0.685 / 0.307 | 0.355 | 331 / 2472 | 80/80 |
| dufs 0.49.0 | 6.639 | 0.571 | 4.38 | 0.655 / 0.596 | 0.408 | 328 / 1567 | 80/80 |
| webdav 6.0.2 | 13.141 | 6.225 | 10.63 | 0.742 / 0.360 | 0.409 | 590 / 1702 | 80/80 |
| nginx 1.31.11 | 6.599 | 0.645 | 2.77 | 0.613 / 0.313 | — | 1612 / 1588 | 20/80 |
| rclone 1.76.1 | 45.210 | 1.851 | 56.03 | 0.673 / 0.415 | 0.381 | 242 / 534 | 40/80 |
| WsgiDAV 4.4.1 | 129.773 | 1.438 | 35.78 | 0.885 / 0.650 | 0.739 | 488 / 653 | 70/80 |

Each server had 105 GET launches. Each server supporting PROPFIND had
105 separate launches through XML validation on an empty root. Each group
comprised three passes of 35 processes with shuffled server order. The first
successful TCP connection carried the request. Setup preceded the clock.
One Apache process served a valid GET but missed the five-second SIGTERM
deadline. It counts toward startup. The Apache stop median covers 104
completed exits. During the lifecycle trials, dufs and WsgiDAV exited by
signal. Rclone returned 143 in 209 trials and zero once. Exit latency alone
cannot establish graceful shutdown.

The run used a fresh HTTP/1.1 connection for each request, rotated workload order
and discarded two warmups per timed batch. Each server completed 200 verified
4 KiB pairs, 50 at 1 MiB and 25 at 4 MiB. GET timing includes a byte comparison.
Each pair also passed an untimed disk read. Each supported warm PROPFIND
had 200 samples with DAV XML validation. The 4 MiB results include client
overhead. These short sequential transfers do not establish sustained disk
bandwidth, write durability or concurrent throughput.

## Server CPU

Each cell gives mean server CPU milliseconds per PUT/GET pair or PROPFIND
and the ratio to blood-dav in the same column. The driver measured the change
in user plus system CPU time across each batch. The client ran separately.

| Server | 4 KiB | 1 MiB | 4 MiB | Depth 0 PROPFIND |
| --- | ---: | ---: | ---: | ---: |
| blood-dav 6a0db19 | 0.692 / 1.00× | 2.233 / 1.00× | 6.152 / 1.00× | 0.095 / 1.00× |
| Apache 2.4.67 | 0.665 / 0.96× | 3.704 / 1.66× | 10.081 / 1.64× | 0.154 / 1.62× |
| dufs 0.49.0 | 1.002 / 1.45× | 5.818 / 2.60× | 14.613 / 2.38× | 0.230 / 2.41× |
| webdav 6.0.2 | 0.916 / 1.32× | 2.792 / 1.25× | 6.487 / 1.05× | 0.286 / 3.00× |
| nginx 1.31.11 | 0.558 / 0.81× | 1.653 / 0.74× | 3.402 / 0.55× | — |
| rclone 1.76.1 | 0.962 / 1.39× | 8.296 / 3.71× | 23.315 / 3.79× | 0.178 / 1.86× |
| WsgiDAV 4.4.1 | 1.099 / 1.59× | 5.136 / 2.30× | 11.521 / 1.87× | 0.535 / 5.61× |

## Correctness

Each of eight checks ran ten times. PROPFIND required a DAV multistatus
with successful properties for the root at Depth 0 and the seeded child
at Depth 1. PUT covered create-only on absent and existing paths, a matching
or incorrect If-Match tag, and stale tags after a different-size or equal-size
replacement. Rejections required HTTP 412 and unchanged bytes over GET and
on disk.

- Blood-dav, Apache, dufs and webdav passed all 80 checks each.
- WsgiDAV reused the previous ETag after equal-size replacement and accepted
  the stale write in all ten trials.
- Rclone and nginx replaced bytes in all four rejection cases, returning
  201 and 204 respectively. Stock nginx returned 405 at both PROPFIND depths.
  Failed rejection warmups and unsupported operations have no timing results.

These checks cover a subset of WebDAV. The class discovery flag was unset.
The [comparison CSV](comparison.csv) includes sample counts, overwrite
statuses, CPU, percentiles, memory, sizes and rejection timings. The driver
timed 200 duplicate-create rejections and 200 incorrect-tag rejections per
server that passed those warmups.

## Blood-dav lifecycle and size

Times are milliseconds. The driver uses the median and nearest-rank p95
and p99. Each stop follows the completed first exchange.

| Measurement | Trials | p50 | p95 | p99 |
| --- | ---: | ---: | ---: | ---: |
| Start through GET | 105 | 5.856 | 10.375 | 14.591 |
| Stop after GET | 105 | 0.703 | 2.120 | 5.895 |
| Start through PROPFIND | 105 | 5.730 | 10.196 | 11.986 |
| Stop after PROPFIND | 105 | 0.754 | 2.158 | 4.577 |

All 210 blood-dav lifecycle trials ended with exit status zero. Three stops
exceeded 5 ms in this run. Two followed GET and one followed PROPFIND.
The longest was 5.948 ms. The separate paired run below had no such stops.
The two runs had different shutdown distributions. The paired results alone
cannot establish a 5 ms bound.

Idle resident memory was 3.859 MiB and the macOS physical footprint was
2.282 MiB. Both are medians of five processes one second after GET.
The timed release was 1,880,134 bytes, 963,004 bytes in a normalized
single-file tar.gz and 962,905 bytes with plain gzip. A separate stripped
copy was 1,880,152 bytes or 963,021 bytes as tar.gz. The timed executable
linked only libSystem. The [standalone macOS package](../../../docs/conformance.md#standalone-packages)
also includes notices, instructions and checksums, bringing it to 974,874 bytes.

## Paired shutdown after GET

A separate run randomized order within 1,000 pairs of the prior and current
releases on this M4. Each process completed a validated GET before SIGTERM.
Every process exited with status zero. All times are milliseconds.

| Revision | Trials | p50 | p95 | p99 | Maximum | At least 5 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| bbb60b8 | 1000 | 0.331 | 0.444 | 0.552 | 1.112 | 0 |
| 6a0db19 | 1000 | 0.340 | 0.459 | 0.650 | 2.867 | 0 |

In [shutdown.csv](shutdown.csv), `before` means
`bbb60b87566aa306fbdf6901fea6b8170e489cf4` and `after` means `6a0db19`.
Only the paired rows use the [new paired samples](paired.jsonl) for both
revisions. The GET and PROPFIND rows use the [earlier run](../samples.jsonl)
and [this run](samples.jsonl) recorded separately.

## Reproduce

Regenerate both CSVs from the repository root using the Python standard library.

```sh
m4=benchmarks/m4
run=$m4/6a0db19
python3 -B "$m4/summarize.py" "$run/samples.jsonl" | diff -u "$run/comparison.csv" -
python3 -B "$m4/shutdown.py" --before "$m4/samples.jsonl" --after "$run/samples.jsonl" \
  --pairs "$run/paired.jsonl" | diff -u "$run/shutdown.csv" -
```

For new measurements, use the
[original environment and server recipes](../README.md#audit-and-rerun),
including Python 3.11.17, psutil 7.2.2 and Cheroot 11.1.2. Keep the macOS
temporary directory at its default so system Apache can read its configuration.
Build each revision above with `make release`. Set `PREVIOUS` and `CURRENT`
to their executables and `DAV_BIN` to the comparison server directory.
Run one smoke pass first to warm file caches. Each measured
process starts fresh. The tables exclude the smoke pass.

```sh
m4=benchmarks/m4
trial=$(mktemp -d)
python3 -B "$m4/rerun.py" --blood "$CURRENT" --bin-dir "$DAV_BIN" --smoke --out "$trial/smoke.jsonl"
python3 -B "$m4/rerun.py" --blood "$CURRENT" --bin-dir "$DAV_BIN" --out "$trial/samples.jsonl"
python3 -B "$m4/shutdown.py" --measure "$PREVIOUS" "$CURRENT" --pairs "$trial/paired.jsonl"
```
