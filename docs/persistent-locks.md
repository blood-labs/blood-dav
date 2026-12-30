# Keep disk locks across restarts

By default a restart ends every lock. To keep unexpired locks, start the same disk folder with `--persist-locks` each time. Run this example from the extracted [v0.5.0 preview](https://github.com/blood-labs/blood-dav/releases/tag/v0.5.0) folder.

```sh
root=$(mktemp -d)
./blood-dav "$root" --port 0 --persist-locks
```

After stopping the server, rerun only the second command so it reuses the same folder. The flag is incompatible with `--memory`. To switch it off, release live locks first or wait for their timeouts. Startup refuses to silently drop a saved live lock.

## What survives

A restart restores each unexpired token, shared or exclusive scope, depth, owner XML and authenticated creator. The clock keeps running while the server is down. Each grant or refresh lasts at most one hour. The server uses monotonic time while running and subtracts elapsed wall time at restart. Keep a stable system clock.

Each disk root has a private `.blood-dav/locks.v1` snapshot. Keep it private along with any backups. It contains paths, tokens, usernames and owner XML. The server checks the root's device and inode, access mode (anonymous, shared or [per-user](user-roots.md)) and creator account. The username identifies the account across password changes. Release locks before reassigning usernames, moving data across filesystems or changing mappings.

DELETE removes locks rooted in the deleted tree. MOVE drops locks rooted at the source. COPY leaves source locks in place. Neither transfers locks to a new location. Overwriting a destination drops its old locks. Locks inherited from surviving ancestors still apply.

## Recovery

Run one server per root. Keep outside writers away, including during downtime. Replacing a file externally at the same name can attach its lock to different data. The scheme assumes a trusted local filesystem and clock. It cannot coordinate multiple servers or guarantee recovery after power loss.

- LOCK, refresh and UNLOCK replace a checksummed snapshot under the request mutex before reporting success. A snapshot is limited to 64 MiB. A failed save can return `507`. If the outcome is uncertain the root can return `503` until restart. An interrupted LOCK may have created an empty file or granted a token before the client got its reply.
- Before changing a tree with affected locks, the server writes the surviving locks to `locks.pending`. On restart it processes [property recovery](property-recovery.md) first, then prefers the pending lock snapshot. This can lose an affected lock even if the tree change never ran. It keeps old tokens from protecting newly created files.
- If startup refuses the snapshot, stop the server and preserve the entire root, including hidden files. Check the flag, clock, root, account mapping, referenced files and permissions. Correct the cause before retrying. For corrupt or missing state, reconcile files and properties offline and start with a fresh disposable root. Treat all old locks as lost. Never restore a stale lock file on its own.
- After an interruption, read `DAV:lockdiscovery` with PROPFIND. If refresh returns `412` or the token is gone, fetch the current file and ETag, reconcile changes, acquire a new lock and submit its token with `If-Match` on the edit.

## Local cost

Run `python3 -B benchmarks/lock_cost.py ./build/blood-dav` after a release build. The [fixture](../benchmarks/lock_cost.py) alternates modes for 35 pairs after one warm-up pair on anonymous loopback. A prior process locked one of two files. Startup includes validating Depth 0 PROPFIND and checking whether that lock survived. The next three requests use the other file on the same connection.

| Median / p95 in ms | Default | Persistent |
| --- | ---: | ---: |
| Startup + PROPFIND | 6.466 / 9.205 | 6.476 / 9.343 |
| LOCK | 0.274 / 0.462 | 4.620 / 7.777 |
| Refresh | 0.196 / 0.405 | 4.977 / 5.081 |
| UNLOCK | 0.157 / 0.262 | 4.953 / 6.033 |

One M4 run on macOS 27.2.1 with Blood 0.0.26. Persistent changes rewrite and flush the live snapshot. Cost varies with storage and the number of locks. See the [restart tests](../tests/persistent_locks.py) for the functional checks.
