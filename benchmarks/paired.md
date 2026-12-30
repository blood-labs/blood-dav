# Compare blood-dav releases on one runner

Use the [paired workflow](../.github/workflows/paired.yml) for a candidate PR into `integration`. Put `[perf]` in the PR title. Edits and new commits trigger the job. Branches under `bench/` also run it automatically, including when stacked on another benchmark branch. A manual run is available once the workflow reaches the default branch.

Each Ubuntu 24.04 job builds [v0.5.0](https://github.com/blood-labs/blood-dav/commit/a1814c3052e0a24dae73284f373866b3a432be61), [v0.6.0](https://github.com/blood-labs/blood-dav/commit/d8f181db7f4ad34e1e6b1f465d7163e92e077556) and the PR merge commit with the same digest-checked Blood 0.0.26 and frozen package locks. Read each architecture separately. The artifacts retain the binaries’ identities, runner details, execution order, validation outcomes, raw timings and summaries for 14 days.

See the [v0.7.0 candidate results and individual timings](hosted/52747807145/README.md) for a comparison with both releases.

## Local run

Use an unprivileged account on Linux with pidfds or macOS. Build each revision separately [in release mode](../CONTRIBUTING.md#build-from-source). With Python 3.10 or newer, run this from the candidate checkout.

```sh
python3 -B benchmarks/paired.py --baseline ../v0.5.0/build/blood-dav \
  --previous ../v0.6.0/build/blood-dav --candidate build/blood-dav \
  --cycles 36 --output build/paired.json
```

Omit `--previous` for two builds. The tool checks release version strings and records SHA-256 hashes. Local paths alone cannot prove which source produced a binary. Use the exact linked commits for the reference builds. The candidate commit comes from `GITHUB_SHA` in CI.

## Storage and upload controls

The job runs the command above four times in separate batches. Each batch has its own temporary roots, validation, 36 trials per build and report. Append these options to reproduce one batch, choosing a different output file each time.

| Report | Additional options | PUT Content-Type |
|---|---|---|
| `paired.json` | none | omitted |
| `memory.json` | `--storage memory` | omitted |
| `typed-disk.json` | `--typed` | `text/plain` |
| `typed-memory.json` | `--storage memory --typed` | `text/plain` |

All four use the same file bytes and request sequence. The typed control adds just the PUT header that causes v0.5.0 to persist representation metadata on disk. Memory mode starts the server with `--memory` and checks the unused disk root stays empty. Compare revisions within a batch. Keep the original plain disk result separate when reporting changes.

## Reading the measurements

- Each build has a separate untimed conditional-write check. Then each cycle runs every build once. A seeded shuffle uses all six permutations before repeating, or both orders for two builds. Use complete blocks.
- The disk run imports the [original fixture](ci.py) unchanged. It starts a fresh process and empty temporary root for every trial. The first validated Depth 0 PROPFIND ends readiness. Work includes ten untyped 4 KiB PUTs, a validated Depth 1 PROPFIND, then GET with a byte check, DELETE and GET 404 for each file. All 42 requests use separate anonymous loopback connections.
- Full time includes setup, launch, work, shutdown, port rebind and cleanup. CPU is child user plus system time from wait4. Linux also samples RSS before and after work. macOS uses a process exit event from kqueue and omits Linux RSS. Request timers include the connection and response. Method percentiles pool individual requests by method and status. Compare the instrumented builds within this job. The [historical comparison](ci.md) uses its original driver without those timers.
- Percentiles use nearest rank. With 36 trials the lifecycle p99 is the maximum. The paired deltas subtract each reference from the candidate within each cycle before taking percentiles. Negative values favor the candidate. Inspect tails and win counts alongside the median. Timings never fail a job. Incomplete samples, wrong bytes, failed validators or unclean exits invalidate the comparison and fail the command.

## One file in a large disk root

The same job runs an independent [disk check](large_roots.py) and saves `large-roots.json`. To repeat it with local release builds, run

```sh
python3 -B benchmarks/large_roots.py --baseline ../v0.5.0/build/blood-dav \
  --previous ../v0.6.0/build/blood-dav --candidate build/blood-dav \
  --cycles 36 --output build/large-roots.json
```

Each build owns an empty root and one with 1,000 neighbors created through typed PUTs. This gives even v0.5.0 persistent properties. Setup is excluded. Each cycle visits both roots in alternating order, rotating builds as above. The roots persist between cycles so the check also exercises path reuse. All neighbor bytes are verified on disk at the end.

Each trial starts a server, creates a 4 KiB file with If-None-Match, reads it, edits it with a current If-Match and rejects a stale same-size overwrite. The client checks bytes and strong ETags. A new process reopens that root. The client verifies the saved bytes and creation date across the edit and restart (dates start with v0.6.0), deletes with the current ETag and checks HTTP 404 and disk absence.

Request times include connection and response. Restart measures launch of the second process through Depth 0 discovery. CPU covers both server processes, including verification. Each phase reports p50, p95 and p99 for each size and the paired growth from empty to large.

A review flag looks for a sustained increase against each reference separately. In at least three quarters of paired cycles, the candidate must take over 25% longer on the large root **and** its growth from empty to large must exceed the reference growth by over 25% of the reference large-root time. At least 12 cycles are required. This heuristic prompts inspection of raw samples and another run. It never fails a build on timing alone.
