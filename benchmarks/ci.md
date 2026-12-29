# WebDAV fixtures on a Linux runner

The hosted job records the [runner](runner.py) separately in `runner.json` before timing. The model comes from the guest CPU description, the logical CPU count from process affinity, RAM from Linux MemTotal and the filesystem from the directory holding the fixtures. These values describe one job. Host hardware and performance can vary between jobs. Earlier reports include architecture, CPU count, kernel and runner image only.

Use `python3 benchmarks/ci_table.py --columns build/ci.json` for the comparison layout in the Actions summary. Omit `--columns` to regenerate the archive layout. Both formats verify the samples with the same driver.

Use Python 3.10+ on an unprivileged Linux runner with pidfds, a writable workspace and a release build. The driver uses Python's standard library. Pass absolute paths for a privately extracted [Ubuntu Apache package](https://packages.ubuntu.com/noble/apache2-bin) and [rclone](https://packages.ubuntu.com/noble/rclone). If needed, point `LD_LIBRARY_PATH` at their matching architecture-specific library directory.

```sh
python3 benchmarks/ci.py --binary build/blood-dav \
  --rclone "$tools/usr/bin/rclone" --apache "$tools/usr/sbin/apache2" \
  --modules "$tools/usr/lib/apache2/modules" --apache-mpm prefork --cycles 36 --output build/ci.json
```

Each cycle runs three fresh processes sequentially on one runner. The driver shuffles all six possible orders once per block of six cycles using seed 4918. The file records the actual order and every sample. At 36 cycles each program runs first, second and last 12 times. Report each architecture and run separately. Shared CPU, filesystem cache and noisy neighbors affect the measurements.

All three use a new directory beside the output file, an ephemeral IPv4 loopback port, anonymous HTTP and the server's default ETag policy. No password hashing or TLS handshake is timed. [Apache -X](https://httpd.apache.org/docs/2.4/programs/httpd.html) runs a private mod_dav setup in a single process. For sequential requests, the hosted comparison selects prefork to avoid starting an event thread pool. Use `--apache-mpm event` to repeat the original configuration. Two Arm64 jobs each recorded an abnormal event process exit during shutdown in [#74](https://github.com/blood-labs/blood-dav/issues/74). Each report records its MPM. Keep the results separate. Rclone uses `serve webdav` with an empty config. The driver does no installation and does not modify the machine's service configuration.

## What a sample measures

- **Readiness** starts just before process launch. All servers get the same Depth 0 PROPFIND probe. Refused connections are retried after waiting up to 250 microseconds for a possible process exit. The timer stops after the client verifies the 207 DAV XML and collection type.
- **Work** creates ten distinct 4 KiB files, checks the Depth 1 listing and resource types, and checks every GET byte, DELETE status and subsequent 404. The client verifies file removal on disk. Each of the 42 requests including readiness uses a separate connection.
- **Full fixture** includes workspace setup, launch, readiness, work, resource sampling, SIGTERM, process exit, port rebind and removing the temporary tree. The shutdown timer covers signal through reaping. Provisioning, version probes, build, the separate validator probes and report writing are excluded. This is a local test inside the job. It does not predict billed minutes or the full workflow duration.
- **Server CPU** is user plus system time from wait4 for the server process. The Python client is excluded. Linux reports the process's VmRSS immediately after the first validated response and VmHWM after the final check before shutdown. Both values include resident shared pages and are reported in bytes. Using the running process's VmHWM avoids including Python pages inherited before exec.

Nearest-rank p50, p95 and p99 are computed only for complete, failure-free fixture sets. With 36 samples p99 is the maximum. Do not rank a run with missing samples, failed checks or forced shutdowns. Keep the raw JSON and inspect startup errors before rerunning.

## Separate correctness probes

Before timing, each server gets one fresh process for conditional writes. Check duplicate creation, a deliberately unmatched If-Match, then a current and a stale ETag. Both the returned status and stored bytes matter. When a fresh file has a weak or missing ETag, the report explicitly skips the current/stale pair. Do not infer that these checks establish general WebDAV conformance.

The validator object's `result` records whether the probe ran and cleaned up. Its separate `passed` flag records whether every condition held. Timing validity describes the common unconditional fixture. A server can complete that fixture while failing conditional writes. Compare its timings only for workloads that require those unconditional operations and include the validator outcome alongside them.

## Hosted runs

The [benchmark workflow](../.github/workflows/benchmarks.yml) runs on standard Ubuntu 24.04 x86-64 and Arm64 runners when a pull request into `integration` changes the measurement scripts or the workflow. It also supports manual dispatch once it is on the default branch. Each job verifies the pinned compiler, builds the release, extracts the distribution packages into a temporary directory and logs the package hashes. The driver records server versions, binary hashes, the runner image and the precise GitHub merge commit. Each architecture has its own job summary and JSON artifact.

To check a table, use the [report script](ci_table.py) at the tested revision with one or more raw reports. It checks the driver digest, fixture counts, cleanup and percentile summaries before printing Markdown.

```sh
python3 benchmarks/ci_table.py build/ci.json
```
