# WebDAV behavior on seven disk servers

All seven configurations completed the binary file round trip, served the
requested byte range and preserved both files with `Overwrite: F`.
Blood-dav and Apache matched every check, including the custom property
round trip. Only those two and WsgiDAV demonstrated two simultaneous shared
locks with distinct tokens and successful releases.

These are observations from anonymous HTTP on writable disk roots using
the [M4 server recipes](../m4/servers.py). The table covers these operations
and settings only. An optional module or different configuration could
change a result.

## Capability matrix

**Yes** means the observed outcome met the stated check. **No** means a
tested outcome differed. **405** and **501** show the actual HTTP refusal.
**Blocked** means a prerequisite failed before the named operation could be
verified. Fractions count successful trials. The [JSON Lines report](m4-3299ba8.jsonl)
records the ordered HTTP responses and the reason for each difference.

| Test | blood-dav | Apache | dufs | hacdias/webdav | nginx | rclone | WsgiDAV |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| MKCOL, binary PUT/GET, DELETE | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| Depth 1 XML | Yes | Yes | Yes | Yes | 405 | Yes | Yes |
| Byte range | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| COPY | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| MOVE | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| COPY with Overwrite F | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| MOVE with Overwrite F | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| Dead property round trip | Yes | Yes | No | No | 405 | No | No |
| Exclusive lock grant | Yes | Yes | No | Yes | 405 | Yes | Yes |
| Locked write rejected | Yes | Yes | No | Yes | Blocked | Yes | Yes |
| UNLOCK then write | Yes | Yes | Blocked | Yes | Blocked | Yes | Yes |
| Two shared locks | Yes | Yes | No | 501 | 405 | 501 | Yes |
| Refresh existing lock | Yes | Yes | No | Yes | Blocked | Yes | Yes |
| Create only | Yes | Yes | Yes | Yes | No | No | Yes |
| Stale same-size edit rejected | 5/5 | 5/5 | 5/5 | 5/5 | 0/5 | 0/5 | 0/5 |

## What the checks establish

- **Files.** MKCOL uses a trailing slash. A 1 KiB binary PUT must round-trip
  through GET and disk. DELETE must remove the file from both, then remove
  the empty directory on disk. Dufs returned 200 for the deleted directory's
  trailing-slash URL even though the directory was gone. Depth 1 must return
  DAV multistatus XML identifying the root collection and seeded file.
  The range check requires 206, matching Content-Range and the exact 70 bytes.
- **COPY and MOVE.** Each uses a new destination and verifies both paths.
  Dufs and nginx returned 204 instead of 201. Both count here because the
  resulting bytes and source state matched. Separate tests prefill the
  destination and require 412 plus two unchanged files with `Overwrite: F`.
- **Dead property.** PROPPATCH sets a namespaced marker on a file. A
  successful property status and exact PROPFIND readback are both required.
  Rclone reported 200 for the property write and 404 for its readback.
  Dufs, hacdias/webdav and WsgiDAV reported 403 inside the 207 write response.
  Stock nginx returned 405. A 207 alone does not prove a property was stored.
- **Locks.** A grant requires a Lock-Token and matching active write lock
  in the XML. A conflicting PUT without the token must return 423 and leave
  the file unchanged. The UNLOCK test first confirms this conflict in its
  own fixture, then requires 204 and a successful write. Shared locks require
  two distinct grants on one file and two releases. Refresh sends a bodyless
  LOCK with the current token and checks the returned active lock. It does
  not test expiry. Dufs returned a token but omitted scope and type in the
  XML. Its conflicting PUT returned 201 and changed the bytes, so release
  after an enforced lock could not be verified. Nginx declined the initial
  lock, blocking conflict, release and refresh.
- **Conditional writes.** Create-only uses `If-None-Match: *` on an absent
  path and again on the existing file. Nginx and rclone replaced the bytes.
  Each stale-edit trial creates a new file after startup, reads its strong
  ETag, replaces it with different bytes of the same size and immediately
  submits a third version using the original `If-Match` tag. Both rejection
  checks require 412 and unchanged bytes on GET and disk. An initially weak
  ETag gets one reread after 1.15 seconds. In these five immediate edits,
  nginx and WsgiDAV reused the old tag and accepted the write. Rclone
  changed the tag but also accepted the write. Results can depend on timing.
  A preliminary WsgiDAV check using a file created before startup rejected
  a stale edit when the tag changed.

## Recorded environment

The M4 ran macOS 27.2.1 arm64 and Python 3.11.17. For the
[original run](m4.jsonl), Blood 0.0.26 built
blood-dav 0.1.0-dev from `c6ea8e6ba9f8b3fb49500847d4be8264f3a12f8d`.
The binary matched the release at `6a0db197e5a28bdaf3dccfec7eae83b9c76c64df`
byte for byte. The report includes its SHA-256 digest.

The peer versions came from the executables and Python package metadata.
The peers were Apache 2.4.67 with mod_dav and mod_dav_fs, dufs 0.49.0,
hacdias/webdav 6.0.2, nginx 1.31.11 with its stock DAV module, rclone
1.76.1 with VFS file caching off, and WsgiDAV 4.4.1 with Cheroot 11.1.2.
All used the same loopback client. Each of the 133 trials started a fresh
process in a new temporary directory with one seeded file. The first GET
in each trace verified that file before the test. The driver stopped the
process and removed the fixture after each trial.

## Recheck after the review

The M4 repeated all 133 trials with the [reviewed build](m4-3299ba8.jsonl)
at [3299ba8](https://github.com/blood-labs/blood-dav/commit/3299ba8242467aa17cc9a16206ce4e4133047b08).
Every trial line matched the original. Only the blood-dav executable digest
in the header changed. The 98 matches, 31 differences and four blocked
checks cover all seven servers combined. The updated report has SHA-256
`530364c24b2aa60e3ad9543c6fc2e0d3c1e766488be43a751e351f0c626a8d9b`.

A separate M1 Pro run on macOS 27.2.1 with Python 3.14.6 repeated all
19 blood-dav trials against [3299ba8](https://github.com/blood-labs/blood-dav/commit/3299ba8242467aa17cc9a16206ce4e4133047b08) built with Blood 0.0.26. The
[observed HTTP sequences](m1-3299ba8.jsonl) matched all 19 blood-dav
sequences in the M4 report. The peer columns above come from the M4 run.

On the same M1 Pro, [v0.1.0](m1-v0.1.0.jsonl), [v0.2.0](m1-v0.2.0.jsonl), [v0.3.0](m1-v0.3.0.jsonl) and [v0.5.0](m1-v0.5.0.jsonl) each reproduced all 19 blood-dav trial records. Only blood-dav was rerun for the releases. The other six server columns retain the [original M4 versions](#recorded-environment).

## Run on demand

From the repository root, test just one blood-dav binary. The client uses
the Python 3 standard library and the existing server launcher in this
checkout. It installs nothing and accepts no remote endpoint.

```sh
check=benchmarks/parity/check.py
trial=$(mktemp -d)
python3 -B "$check" --binary build/blood-dav > "$trial/blood.jsonl"
python3 -B "$check" --table "$trial/blood.jsonl"
```

For all seven, use the Python environment and preinstalled servers from
the [M4 setup](../m4/README.md#audit-and-rerun). The driver itself does
not import psutil. Set `DAV_BIN` to the directory containing `dufs`,
`webdav`, `nginx` and `rclone`. The launcher uses system Apache and
the active interpreter's WsgiDAV executable. Leave the default macOS
temporary directory available to Apache.

```sh
python3 -B "$check" --binary build/blood-dav --bin-dir "$DAV_BIN" > "$trial/all.jsonl"
python3 -B "$check" --table "$trial/all.jsonl"
```

To regenerate the published table without running any servers, use
`python3 -B benchmarks/parity/check.py --table benchmarks/parity/m4-3299ba8.jsonl`.

The first JSON line lists the platform and versions. Remaining lines are
keyed by server, case and trial. An unavailable server renders as N/A,
an incomplete series as Partial and an execution failure as Error.
An unavailable executable, execution error or failed teardown gives a
nonzero exit status. Behavior differences and blocked prerequisites are
reported as observations.
