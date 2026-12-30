# WebDAV benchmarks

See the [hosted Ubuntu comparison](hosted/README.md) for the anonymous CI fixture, [Apple M4](m4/6a0db19/README.md) for seven local servers and [M1 Pro](m1/README.md) for authenticated workloads. Compare servers within the same run and method. The [WebDAV capability matrix](parity/README.md) checks what each server did with files, custom properties, locks and concurrent edits.

## Authenticated workloads

Run from the repository root on Linux or macOS with Python 3.9 or newer. Only the test driver needs Python. Each sample starts a new loopback child with temporary credentials, an empty private directory or memory backend, and a fresh port. There is no remote URL option.

## Quick check

```sh
make release
python3 -B benchmarks/run.py --version-label "$(git rev-parse HEAD) release" \
  --output build/quick.json
```

The default tests both backends. Use `--mode disk` or `--mode memory` to select one. For example, isolate startup and the 32-client case together with the other concurrency levels using `--only lifecycle mixed --cycles 35`.

## Full run

```sh
python3 -B benchmarks/run.py --mode disk --full \
  --version-label "$(git rev-parse HEAD) release" --output build/disk-full.json
```

Large transfers require a server that accepts 1 GiB requests and enough local capacity for staging. The memory backend limits each upload to 16 MiB. For a full memory run use `--mode memory --full --only lifecycle conditions small listing mixed`. Each row below is an independent process. Each lifecycle iteration starts another process.

| Group | Quick | Full | Validation |
| --- | --- | --- | --- |
| lifecycle | 5 iterations | 1,000 iterations | Unauthenticated and authenticated HEAD, then PUT, verified GET, SIGTERM and port rebind |
| conditions | Two paths | Two paths | Check duplicate creation, current and stale ETags, rejection statuses and final contents independently |
| small | 25 files | 10,000 files | Create, read, replace, read back, delete, verify absence for each 4 KiB file |
| listing | 10, 32 entries × 3 | 10, 1,000, 10,000 entries × 10 | Depth 1, exact href set, DAV namespace, root collection and file sizes |
| transfer | 2 MiB × 2 | 1 GiB × 3 | Generate deterministic 64 KiB segments, upload, compare every downloaded byte, delete |
| mixed | 2 rounds per client | 32 rounds per client | At 1, 8 and 32 clients, each writes a separate file then reads it three times per round |

All requests use one connection per operation. Current blood-dav runs use Digest SHA-256. The reference adapters and the historical M1 run at bbb60b8 use Basic. New cross-server timings using different authentication methods include that difference. Each new sample records its method. The driver measures a protocol round trip including the local client and may limit throughput. The mixed test measures independent client progress. Use the synchronization tests to assess conflicting writers.

### Independent clients in the mixed test

Each Digest worker obtains a separate challenge and verifies a HEAD before the timed workload. All workers share the same disposable account and latency recorder. Readiness and total time include that setup. Earlier driver revisions shared one challenge, so a delayed request could fall outside the server’s 64-count window while other workers continued. The driver never retries a rejected operation.

For [#153](https://github.com/blood-labs/blood-dav/issues/153), the quick mixed workload ran 100 times per worker count and backend on an M4 against the same v0.5.0 binary. At 32 clients the original driver saw unexpected 401 responses in 3 disk runs and 1 memory run. The revised driver saw none. All runs at 1 and 8 clients passed with both drivers. These are correctness checks only. Keep the two driver revisions separate in timing comparisons.

## Reference servers

Use the **same driver revision**, hardware, power settings, mode and workload. Pin the server version and record the exact invocation and configuration with the JSON. Run one server at a time. The driver does not install anything.

```sh
# Non-root macOS with system Apache, mod_dav, mod_dav_fs and htpasswd
python3 -B benchmarks/run.py --server apache --mode disk --binary /usr/sbin/httpd \
  --version-label "$(/usr/sbin/httpd -v | head -1) worker 32" --output build/apache.json

# Local rclone binary, no cloud remotes or persistent configuration
python3 -B benchmarks/run.py --server rclone --binary "$(command -v rclone)" \
  --version-label "$(rclone version | head -1) default ETag" --output build/rclone.json
```

The Apple Apache launcher writes its own temporary configuration and password file, uses a foreground worker, and checks the random realm before authentication. rclone uses its default ETag settings and the default VFS cache policy. An unsupported operation or different status can prevent a comparison. Keep those results in the report.

For the other four references, provide an explicit local executable adapter with `--adapter`, `--binary`, `--server`, `--version-label` and `--mode disk`. For example, a suitable locally installed adapter can be invoked with the following arguments.

```sh
python3 -B benchmarks/run.py --server dufs --adapter ./local/launch-dufs \
  --binary "$(command -v dufs)" --mode disk --version-label 'pinned dufs build' \
  --output build/dufs.json
```

| Server | Adapter configuration |
| --- | --- |
| `nginx` | Use a disposable prefix, stock DAV module, temporary auth file and foreground single process. Record unsupported PROPFIND. |
| `hacdias` | Write a temporary configuration with isolated directory, loopback, Basic user and read/write permissions. |
| `dufs` | Enable upload and delete for the isolated tree and require Basic auth. Record the exact flag set. |
| `wsgidav` | Record Python and WSGI host versions. Configure one share at the temporary root with Basic authentication. |

Adapters are trusted test code. The runner passes `BINARY ROOT --port 0` with absolute paths. An adapter must launch that binary on a fresh loopback port using the supplied root, honor `BLOOD_DAV_AUTH` as a temporary `username:password` pair, and print exactly `http://127.0.0.1:PORT/` on its first stdout line once listening. Keep other logs on stderr. Run in the foreground with SIGTERM cleanup, no other services or mounts. Child wrappers affect process timings and resource accounting. Label them separately.

## Reading results

- Exit code 1 indicates a failed workload. Unsupported PROPFIND is explicitly labeled `unsupported`. No failure or unsupported operation qualifies for a performance ranking. A first-sample failure stops further repeats of that workload.
- JSON includes SHA-256 identifiers of the binary, driver, launcher and optional adapter, executable bytes, host details, workload sizes, all raw request times in milliseconds and nearest-rank p50, p95 and p99. Record archive size, installed dependencies and OS cache conditions alongside the report.
- `announce_ms` is time to URL output, when supported. `ready_ms` runs from process launch through authenticated HEAD. `stop_ms` starts at SIGTERM and ends when the driver reaps the process, sampled at 0.2 ms intervals. `release_ms` also includes work and port reuse. `total_ms` additionally includes temporary setup and removal, including any password-file creation. Fresh processes can use warmed OS caches.
- `work_ms` includes client preparation, responses and correctness checks. Request latency includes the HTTP exchange and streaming byte comparisons. XML validation and setup writes for listings are outside the listing latency. Transfer rates use verified payload bytes per measured upload or download. Small and mixed throughput includes verification requests.
- `cpu_ms` and `peak_rss_bytes` come from wait4 for the child lifetime. Idle RSS is sampled via ps immediately after readiness outside lifecycle trials, or null when unavailable. The Python driver is separate. Process RSS includes in-memory file contents. Report concurrent processes, full CI job time and client setup separately.

See [M1 Pro full workloads and CI examples](m1/README.md) for measurements, raw samples, workload boundaries and reproducible invocations.

See the [Apple M4 comparison](m4/README.md) for an anonymous seven-server run and the randomized shutdown retest. Keep absolute timings separate from the authenticated M1 run.

## Native performance budgets

Run these checks in both compiler modes from the repository root.

```sh
blood --frozen test -k 'allocation and copy free'
blood --frozen test --release -k 'allocation and copy free'
```

The ordinary Make and Linux checks include these tests. Private test helpers use Blood’s `@budget` to enforce zero heap allocations and zero buffer copies while scanning a multi-value ETag header, parsing a chunk size and checking a subtree boundary. Inputs are prepared outside the measured calls. The limits cover those operations only. Time, socket I/O and the complete request have separate costs.

To check a regression, substitute the owned `trim()` for the borrowed `trim_view()` in the ETag scanner in a disposable checkout. The long tag should exceed the heap limit. Restore the borrowed version before measuring again. If a new operation legitimately needs a different budget, measure it in both modes, isolate the work in a test helper and record the reason and before/after counts in the PR.

## Measure file and property copies

Run `python3 -B benchmarks/ownership.py /path/to/before /path/to/after` with two frozen release builds. The script alternates launch order over four pairs of disposable memory servers on loopback. It reports median client time through response read in milliseconds. It checks statuses, bytes and listing contents outside the timed interval. One warm-up per operation and process is excluded.

Each server holds an 8 MiB file and 1,000 siblings with representation metadata in a collection. The driver reads a 4 KiB range, copies one child, moves and deletes the copy, and requests all child ETags with Depth 1 PROPFIND. The memory store borrows a file until the response owns its requested slice. A copied subtree needs independent properties. MOVE and DELETE can wait until storage succeeds before changing memory metadata. Disk recovery still needs complete before and after snapshots, so these measurements apply only to memory.
