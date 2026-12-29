# Local clients and access boundaries

The development listener binds IPv4 loopback only. Run one process per private, disposable directory. With no arguments it makes the current directory writable to other local processes. Prefer an explicit, empty directory or `--memory --port 0`. Use `--read-only` to block PUT, DELETE, MKCOL, COPY, MOVE, PROPPATCH, LOCK and UNLOCK. A read-only listener can still reveal data. Never forward this port or serve sensitive files.

The default has no identity checks. For isolated client tests, an ephemeral `BLOOD_DAV_AUTH` value containing a test username and password separated by a colon selects HTTP Basic. One account shares all files, locks and properties. The connection is unencrypted. A local process with access to the environment or traffic could read those credentials. Discard them after the test. The [authentication and transport review](https://github.com/blood-labs/blood-dav/issues/47) remains open. There is no multi-user authorization or TLS listener. See [conformance](conformance.md) for the scope of the development DAV header.

The root reserves `.blood-dav` for stages and properties. Keep other processes from changing the served tree. The filesystem backend uses paths and assumes an exclusive writer, stable directory components and unambiguous names. Avoid case and Unicode aliases. Locks are in memory for the life of the server. A disk restart preserves published files and dead properties. See [recovery](property-recovery.md) before intervening after an interrupted operation.

## Client results

Tested on macOS 27.2.1 arm64 against the release build of [8ef96ac](https://github.com/blood-labs/blood-dav/commit/8ef96ac). Connections were anonymous, over loopback, using disposable data. The rclone and Cyberduck runs used default class settings. The file system test opts into `BLOOD_DAV_EXPERIMENTAL_CLASSES=1` because macOS uses class discovery for writable mounts. The test creates a new server for each backend and uses independent HTTP reads to verify client-visible changes.

| Client | Disk | Memory | Exercise |
| --- | --- | --- | --- |
| rclone 1.76.1, WebDAV vendor other | Pass | Pass | Create, sync, list, edit, sync again, move, sync into a fresh replica, verify content and remove |
| Cyberduck CLI 9.7.0.46636 | Pass | Pass | Create, upload, list, overwrite, move, download, verify and delete across separate invocations |
| macOS WebDAV filesystem via mount_webdav | Pass | Pass | Mount, create, write, edit, rename, unmount, remount, list, verify bytes, delete, unmount |

To repeat the mount test manually, run `BLOOD_DAV_EXPERIMENTAL_CLASSES=1 ./build/blood-dav --memory --port 0`. This explicitly enables experimental class 1 and 2 advertisements. See the [class matrix](conformance.md) for remaining gaps.

The last two rows exercise the Cyberduck CLI and the system filesystem used by Finder. Graphical client behavior remains untested. The mount check suppresses dialogs and uses a temporary, non-browsable mount. It requires permission to mount user filesystems. No client is a server dependency.

```sh
make release
python3 tests/clients.py build/blood-dav --rclone "$(command -v rclone)"
python3 tests/clients.py build/blood-dav --duck "$(command -v duck)"
python3 tests/clients.py build/blood-dav --mount-webdav
python3 tests/files.py build/blood-dav
```

## Two editors

Each client reads the same ETag then submits its new bytes with If-Match. Exactly one PUT replaces the file and returns 204. The other receives 412, rereads the new bytes and must reconcile before retrying. For a new file use `If-None-Match: *`. The winner gets 201. A DELETE guarded by the same tag can also race with a PUT. Only the winner takes effect. Recreating the same bytes after deletion gives a new ETag.

[The two-client tests](../tests/files.py) use independent HTTP connections, synchronization barriers, six rounds per race and a control file on each backend. They also hold a partial PUT open while a second client publishes, then check that the stale upload cannot replace the winner. These tests measure server preconditions. A client that sends unconditional writes can still overwrite a later edit.
