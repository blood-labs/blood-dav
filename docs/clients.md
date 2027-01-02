# Local clients and access boundaries

The development listener defaults to IPv4 loopback. See the [private interface preview](authentication.md#choose-a-listener) before using `--bind`. Run one process per private, disposable directory. With no arguments it makes the current directory writable to other local processes. Prefer an explicit, empty directory or `--memory --port 0`. Use `--read-only` to block PUT, PATCH, DELETE, MKCOL, COPY, MOVE, PROPPATCH, LOCK and UNLOCK. A read-only listener can still reveal data. Never forward this port or serve sensitive files.

By default all callers share an anonymous identity. For local tests, set `BLOOD_DAV_AUTH` to a temporary `username:password` pair or multiple pairs separated by newlines. Plain HTTP supports Digest SHA-256 and leaves payloads visible. Basic is refused on plain HTTP. Accounts share one root unless you [assign a separate folder to each user](user-roots.md). Use only throwaway credentials. See the [authentication review](authentication.md) and [conformance matrix](conformance.md) before testing clients.

The root reserves `.blood-dav` for staging, properties and optional lock state. Keep other processes from changing the served tree. The filesystem backend uses paths and assumes an exclusive writer, stable directory components and unambiguous names. The server uses macOS volume lookup for case and Unicode spellings. Use a case-sensitive Linux filesystem. By default locks end on restart. Use [persistent locks](persistent-locks.md) to keep them on disk. A disk restart preserves published files and dead properties. See [recovery](property-recovery.md) before intervening after an interrupted operation.

## Sync a collection

On either store, request `DAV:supported-report-set` and `DAV:sync-token` explicitly with PROPFIND. The [RFC 6578 sync report](https://www.rfc-editor.org/rfc/rfc6578.html#section-3.2) works on writable and read-only collections. Send REPORT to the collection with `Depth: 0`, `Content-Type: application/xml` and this body.

```xml
<sync-collection xmlns="DAV:">
  <sync-token/><sync-level>1</sync-level>
  <prop><getetag/><getlastmodified/></prop>
</sync-collection>
```

The first report lists children. Use `infinite` for all descendants. Save the top-level token from the 207 response and send it inside `sync-token` next time to get changes. A 404 response for an href removes that member and any descendants. A missing property inside a propstat only concerns that property. A tagged WebDAV `If` condition can require the collection’s current token before a write.

- Each root retains up to 4,096 path changes in memory once sync starts. A restart, lost history or replacement of the collection can produce 403 with `DAV:valid-sync-token`. Restart with an empty token. Tokens are specific to the root and collection.
- Reports are atomic, with at most 50,000 results. If a `DAV:limit/DAV:nresults` value is too small, retry with a larger limit after 507 with `DAV:number-of-matches-within-limits`. This version has no pagination.
- Only server-managed changes are tracked. Lock refreshes, expiry and quota changes alone do not produce updates. Use [the loopback tests](../tests/collection_sync.py) to check the contract.

## Compact responses

With [RFC 8144](https://www.rfc-editor.org/rfc/rfc8144.html) `Prefer: return=minimal`, PROPFIND and sync REPORT omit missing properties and PROPPATCH returns 204 on complete success. Failures retain their per-property detail. Add `depth-noroot` to a Depth 1 or infinity PROPFIND to list just the descendants. For example, use `Prefer: return=minimal, depth-noroot`. Check `Preference-Applied` to see which choices the server honored.

## Preserve upload times

Send [`X-OC-Mtime`](https://docs.nextcloud.com/server/latest/developer_manual/client_apis/WebDAV/basic.html#special-headers) with a PUT on either store. Use whole Unix seconds from 0 through the current second. Invalid or future values return 400. A successful response with `X-OC-Mtime: accepted` confirms that `Last-Modified` and `DAV:getlastmodified` use the supplied time.

For a replacement, supply a time later than the current file date. Otherwise the write uses server time and omits the acknowledgement to [keep dates advancing](https://www.rfc-editor.org/rfc/rfc4918.html#section-8.8). COPY and MOVE still refresh destination dates. Use ETags for conflict checks.

With rclone 1.76.1, set `--webdav-vendor rclone` for this extension. In a local sync test, the second run skipped an unchanged file and a same-size edit with a later timestamp transferred once.

## Creation dates

[DAV:creationdate](https://www.rfc-editor.org/rfc/rfc4918.html#section-15.1) records when the server created a file or collection in UTC. Edits and MOVE preserve it. COPY and path reuse start a new date. The property is protected and survives a disk restart. Existing disk paths without a recorded date return a 404 property status. Changing the upload time never sets the creation date.

Before an upgrade, [back up the disk root](property-recovery.md#upgrading-a-prerelease-disk-root). Releases before v0.6.0 cannot load property snapshots containing creation dates. v0.6.0 cannot read [incremental records](property-recovery.md#incremental-file-changes-in-v070) written by v0.7.0.

## Serve under a URL prefix

Run `./blood-dav --memory --port 0 --prefix /dav/files` and give the client the printed URL, including the trailing slash. The default is `/`. The same option works on disk and with per-user roots. The prefix changes the URL only. For example, a PUT to `/dav/files/note.txt` creates `note.txt` directly in the selected root.

Use a case-sensitive absolute path up to 1,024 bytes with letters A–Z or a–z, digits, `-`, `.`, `_` or `~` in each segment. A final slash is optional. Empty segments, `.`, `..`, `.blood-dav` and percent escapes are invalid. Include the literal prefix in requests, Destination and tagged If URLs. An authenticated request outside it returns 404 and an outside destination on the same origin returns 403.

## Test a storage quota

Run `./blood-dav --memory --port 0 --quota 1048576` for a 1 MiB limit. Omit `--quota` for unlimited storage or set it to `0` to allow only empty files. Each root has its own allowance. Accounts sharing a root share its limit.

Every collection reports the root’s [RFC 4331](https://www.rfc-editor.org/rfc/rfc4331.html) properties `DAV:quota-used-bytes` and `DAV:quota-available-bytes` on explicit PROPFIND or `include`. The names appear in `propname` and the values are omitted from plain `allprop`. A write that exceeds the limit returns 507 with `DAV:quota-not-exceeded` and leaves the previous data intact.

The limit counts published file lengths, including each copy. Temporary uploads, metadata and filesystem overhead consume extra space. Large requests can still be staged before the quota check. Keep the disk root exclusive to one server. Startup recounts existing files. If you lower the limit below current usage, clients can still read, delete and replace files without increasing usage.

## Browse a folder

Add `--browse` to show an HTML index when you open a collection URL. For example, start a disposable directory in read-only mode and open the URL printed by the server.

```sh
./build/blood-dav ./example-folder --browse --read-only --port 0
```

The view also works with `--memory`. It lists direct children, folders first, with links to files, subfolders and the parent within the served root. It omits the reserved `.blood-dav` directory, symlinks and special files. Ordinary dotfiles are visible. With `--browse` alone the page has no scripts, external assets or upload controls. The server returns `507` if a listing reaches 50,000 children or exceeds 16 MiB of HTML.

Without the flag, GET and HEAD on collections still return `405`. With it, HEAD reports the HTML length and the same ETag as GET. The tag tracks the rendered listing. PROPFIND returns that same tag, HTML content type and byte length. WebDAV If conditions also use the listing tag. Use the file's own ETag for edits. Authentication, DAV properties and write permissions are unchanged. Use `--read-only` to block writes from DAV clients.

## Upload from the browser

Combine `--browse` and `--upload` on a disposable disk folder or in memory. Run this example from the extracted [v0.7.0 preview](https://github.com/blood-labs/blood-dav/releases/tag/v0.7.0) folder.

```sh
./blood-dav --memory --browse --upload --port 0
```

Open the printed URL, navigate to a folder, choose one file and select **Upload**. The page shows progress and a **Cancel** button. Select **Refresh folder** to see the result. A late cancellation or lost connection can follow a completed write, so check the folder before retrying.

The self-contained page uses JavaScript and a same-origin PUT with `If-None-Match: *`. Existing names are protected. Rename a duplicate locally and try again. The usual account, lock and [quota](#test-a-storage-quota) checks apply, with a file limit of 16 MiB in memory or 8 GiB on disk. Read-only folders hide the form and reject writes. Other DAV clients retain their usual write permissions. No CORS setting is needed for this page.

The [HTTP tests](../tests/browser_upload.py) cover both stores. On macOS 27.2.1, WebKit uploaded a binary file to a nested folder and WebDAV returned identical bytes. Loopback HTTP checks included duplicate names, cancellation, quotas and locks. Separate writable and read-only accounts were tested over verified loopback HTTPS.

On one M4, adding the form increased the Blood 0.0.26 release executable from 2,012,758 to 2,029,238 bytes. With both browser flags off, the median first exchange was 2.54 ms before and 2.57 ms after (p95 2.81 and 2.92 ms). The comparison alternated the two binaries for 35 pairs after a warm-up pair using [the disk fixture](../benchmarks/lock_cost.py) with `persistent=False`. It timed launch through a verified Depth 0 PROPFIND. One run cannot establish a startup regression.

## Browser access from a different origin

On v0.2.0, macOS WebKit completed 13 requests on each backend. A page on another loopback port used Fetch with credentials, a temporary Basic account, a [dedicated root](user-roots.md) and a verified HTTPS certificate. It listed a folder, created a collection, uploaded and read binary data, then used an ETag to update the file. A stale save returned `412`. The page checked the length, [appended bytes](partial-uploads.md), locked, unlocked and moved the file, verified its bytes and deleted the collection.

With CORS disabled or a different origin configured, the browser stopped at the initial `PROPFIND`. See the [origin settings](authentication.md#browser-access-with-cors) and the [automated HTTP checks](../tests/cors.py).

## What worked on macOS

On an M4 with macOS 27.2.1, [v0.7.0](conformance.md#release-check-for-v070) and [v0.6.0](conformance.md#release-check-for-v060) each passed **24/24 HTTPS and 14/16 HTTP workflows** across disk and memory. curl passed 14/14, Python Requests 10/10, rclone 6/6 and Swift URLSession 8/10. [Swift Digest-only HTTP](#swift-and-authentication) still stopped at OPTIONS 401 on both stores. The rclone resync case changed the file length. See [same-size edits](#same-size-edits-with-rclone) for the distinction.

On an M4, [v0.5.0](conformance.md#release-check-for-v050) passed **24/24 HTTPS and 14/16 HTTP workflows**. Both failures were [Swift URLSession with Digest-only HTTP](#swift-and-authentication). All 12 WebKit scenarios passed. In a separate check, a saved disk lock blocked a browser upload after restart. After unlocking and restarting again, the upload succeeded and the downloaded bytes matched.

The [v0.3.0 preview](conformance.md#release-check-for-v030) passed **24/24 HTTPS and 14/16 HTTP workflows** on an M4 with macOS 27.2.1. The two failures were [Swift URLSession with Digest-only HTTP](#swift-and-authentication). Anonymous WebDAVFS mounts and remounts passed on both stores. On an M1 Pro, rclone and Cyberduck CLI passed their anonymous HTTP checks with the extracted macOS binary on disk and in memory.

Swift URLSession also passed four verified HTTPS tests with `--log-compact`, covering disk and memory with ETags enabled and omitted. Conditional saves returned 201, 412, 204 and 412 in order. A new client process read back the saved bytes in all four cases.

### Same-size edits with rclone

The rclone resync test changes the file length. In a separate M4 test, rclone 1.76.1 with WebDAV vendor `other` skipped four same-size edits without sending a PUT, even though it reported success. The old bytes remained on the server. Adding `--checksum` also skipped these edits. For disposable fixtures, `--ignore-times` forced all four edits through with both `rclone sync` and `rclone copy`. This also transfers unchanged files.

### Earlier releases

The [v0.2.0 executable](conformance.md#release-check-for-v020) produced the same results as the earlier tests below. On an M4, **24/24 HTTPS and 14/16 HTTP workflows passed**. Swift URLSession still returned 401 on Digest-only HTTP for both stores. Anonymous WebDAVFS mounts passed on disk and in memory. On the M1 Pro, the executable extracted from the macOS archive passed all six combinations of rclone, Cyberduck CLI and WebDAVFS with the two storage modes.

A separate M4 test used verified TLS 1.3, `--browse`, `--log` and three dedicated account roots on each storage backend. The HTML and WebDAV listings showed only that account’s files. A conditional append changed the bytes and ETag. A stale validator, incorrect offset and read-only user received 412, 409 and 403 respectively.

### Original client matrix

Tested [3299ba8](https://github.com/blood-labs/blood-dav/commit/3299ba8242467aa17cc9a16206ce4e4133047b08) on macOS 27.2.1 arm64, Blood 0.0.26, over loopback with disposable data. Unless indicated otherwise, each check passed on both disk and memory.

| Client | Verified setup | Exercise |
| --- | --- | --- |
| rclone 1.76.1, WebDAV vendor other | Anonymous HTTP and HTTPS, user and password over HTTPS | Create, sync, list, change and resync, rename, restore, verify bytes and purge |
| Cyberduck CLI 9.7.0.46636 | Anonymous HTTP | Create, upload, list, overwrite, move, download, verify and delete across separate invocations |
| Apple WebDAVFS 3.0.0 | Anonymous HTTP | Mount, create, edit, rename, verify through HTTP, unmount, remount, read, delete and unmount |
| System curl 8.7.1 | Anonymous and SHA-256 Digest over HTTP and HTTPS, Basic over HTTPS | Challenge selection, collections, binary transfers, escaped names, PROPFIND, LOCK, UNLOCK, ETag edit, MOVE and DELETE |
| Python Requests 2.34.2 | Anonymous and Digest over HTTP and HTTPS, Basic over HTTPS | Independent DAV read/write and authentication sequences |
| Swift 6.4.4 URLSession | Anonymous HTTP and HTTPS, Basic over HTTPS | Challenge handling, binary bytes, collection XML, conditional writes, rename and deletion. **Digest-only HTTP returned 401** on both stores. |

The M4 repeated the earlier 6a0db19 client matrix with identical results. **38 of 40 workflows passed** with default discovery. All 24 HTTPS workflows passed. HTTP passed 14 of 16. By client, curl passed 14/14, Requests 10/10, rclone 6/6 and Swift 8/10. Each HTTPS client trusted a temporary CA with a certificate for the 127.0.0.1 IP address. There was no change to system trust.

Separately, anonymous WebDAVFS mounts and remounts passed on both M4 stores. On an M1 Pro, all six anonymous HTTP combinations of rclone, Cyberduck and WebDAVFS with disk and memory passed. Both Macs ran an executable with the [same SHA-256 digest](litmus-3299ba8.json). The M1 Pro also repeated all [19 disk behavior trials](../benchmarks/parity/m1-3299ba8.jsonl) successfully.

### Swift and authentication

For local Swift clients needing credentials, use a trusted HTTPS endpoint and the [TLS settings](authentication.md) together with a temporary account. URLSession selected Basic when challenged over HTTPS. Validate the test certificate and keep Basic credentials off HTTP. On HTTP, Foundation 5027.1.8 and CFNetwork 3896.200.61 returned 401 with no Digest callback for GET, OPTIONS and PROPFIND on both stores. An independent local responder showed the same result with and without the optional userhash parameter. curl successfully negotiated the same SHA-256 scheme on the server. See [#70](https://github.com/blood-labs/blood-dav/issues/70).

### Why discovery is on by default

Before the change, [a575de0](https://github.com/blood-labs/blood-dav/commit/a575de0) omitted DAV by default and emitted `1, 2` when enabled. On the M1 Pro both rclone and Cyberduck passed each setting and each store. WebDAVFS returned exit 19 before mounting without the header on both the M1 Pro and M4. Enabling it allowed writable mounts and remounts.

The release build of [6a0db19](https://github.com/blood-labs/blood-dav/commit/6a0db197e5a28bdaf3dccfec7eae83b9c76c64df) passed all 12 M1 Pro combinations of the three clients, two stores and default or explicit enablement. On the M4, all 12 combinations of HTTP or HTTPS, two stores and three discovery settings produced the expected header for both the 401 challenge and the authenticated 200 OPTIONS response. WebDAVFS passed by default and with explicit enablement. With `BLOOD_DAV_EXPERIMENTAL_CLASSES=0` it still exited 19 on each store. See the [class matrix](conformance.md).

### Reproduce the anonymous HTTP checks

Use `--classes enabled` or `--classes disabled` with the [client driver](../tests/clients.py) to force a setting. The macOS mount check suppresses dialogs, creates a fresh non-browsable mount and requires permission to mount user filesystems. These checks cover the command-line clients and filesystem used by Finder. These anonymous checks did not exercise a GUI or HTTPS filesystem mounts.

```sh
make release
python3 tests/clients.py build/blood-dav --rclone "$(command -v rclone)"
python3 tests/clients.py build/blood-dav --duck "$(command -v duck)"
python3 tests/clients.py build/blood-dav --mount-webdav
python3 tests/files.py build/blood-dav
```

## Desktop filesystem checks

The [desktop driver](../tests/desktop_clients.py) starts a new loopback process per store. A writable check lists files, creates, edits and renames a binary file, reconnects, compares bytes and deletes it. Independent HTTP reads check the writes. Add `--read-only` to test listing and refusal of writes. Exit 1 reports a failed client operation and 77 an unavailable client. Exit 78 records a specific read-only mount refusal after OPTIONS, with successful independent HTTP listing and write-denial controls.

On macOS 27.2.1 with WebDAVFS 3.0.0, anonymous writable HTTP passed on disk and memory. Digest HTTP stopped after OPTIONS 401, and anonymous read-only stopped after OPTIONS 200 without DAV discovery. Both exited 19 before mounting. The Digest HTTP control succeeded with the same disposable account. The mount uses [Apple’s URLMount descriptor](https://github.com/apple-oss-distributions/webdavfs/blob/main/mount.tproj/webdav_agent.c) and suppresses prompts. No Keychain accounts or certificate trust changes are needed.

```sh
python3 -B tests/desktop_clients.py build/blood-dav webdavfs
python3 -B tests/desktop_clients.py build/blood-dav webdavfs --digest
python3 -B tests/desktop_clients.py build/blood-dav webdavfs --read-only
```

On [Ubuntu 24.04 with kernel 7.0.0-1020-azure](https://github.com/blood-labs/blood-dav/actions/runs/52665339294), GVfs 1.54.4 with GLib 2.80.0 and davfs2 1.7.0 passed anonymous writable checks on both stores. Each refused read-only mounts after OPTIONS 200. HTTP controls for all three tested clients confirmed listing (207) and write denial (403). The [initial davfs2 run](https://github.com/blood-labs/blood-dav/actions/runs/52665010111) returned OS error 22. The passing run used `buf_size 64`, `ask_auth 0` and `delay_upload 0` in a private mount namespace. Windows Server 2022 (20348) and 2025 (26100) had no available WebClient service, so Windows interoperability remains unverified.

Use a **fresh disposable VM** for the other clients. The [hosted checks](../.github/workflows/desktop-clients.yml) run Linux in a private loopback namespace and first check for an existing [Windows WebDAV redirector](https://learn.microsoft.com/en-us/iis/publish/using-webdav/using-the-webdav-redirector). Linux needs GVfs backends, gio, D-Bus and davfs2 with noninteractive sudo for its mount helpers. Windows needs a local Windows build and WebClient. No drive letter is assigned.

```sh
dbus-run-session -- python3 -B tests/desktop_clients.py build/blood-dav gvfs --disposable
python3 -B tests/desktop_clients.py build/blood-dav davfs2 --disposable
python -B tests/desktop_clients.py blood-dav.exe windows --disposable
```

## Test a client without ETags

Run this example from the extracted [v0.7.0 preview](https://github.com/blood-labs/blood-dav/releases/tag/v0.7.0) folder to test how a client reopens a saved file when the server returns no ETag. Replace `--memory` with a temporary folder for the disk backend.

```sh
./blood-dav --memory --port 0 --omit-etags --log-compact
```

Save a file, edit it, then make an unconditional GET and compare the bytes with the last confirmed edit. The [compact log](request-logging.md#method-and-status-only) lets you check for a redundant PUT without recording filenames.

- `--omit-etags` suppresses the HTTP ETag header, including on writes, byte ranges, conditional responses and HTML listings. Strong ETags remain the default.
- PROPFIND omits `DAV:getetag` in `allprop` and `propname`. An explicit request for it gets a `404` property status inside `207 Multi-Status`. Other properties keep their usual status.
- The server still evaluates HTTP preconditions, WebDAV `If`, range validators and concurrent PATCH requests against the stored revision. A duplicate `If-None-Match: *` create still returns `412` and preserves the file.
- `Last-Modified` and `DAV:getlastmodified` remain available. Two edits can share a timestamp within one second, so a date alone cannot confirm identical content.

## Test a lost PUT response

For development and CI, run `./build/blood-dav --memory --port 0 --drop-after-put` from a [source build](../CONTRIBUTING.md#build-from-source). For disk storage, replace `--memory` with an empty temporary directory.

The first successful PUT saves the file and closes its connection before sending the final 201 or 204 response. This happens once per server process, across all connections. Rejected writes and other methods leave the flag armed. Restart with the flag to repeat the test.

After the disconnect, GET the file on a new connection and compare its bytes before deciding whether to retry. Use the current ETag with `If-Match` for the next edit. The [loopback tests](../tests/drop_after_put.py) check both storage modes.

## Two editors

Each client reads the same ETag then submits its new bytes with If-Match. Exactly one PUT replaces the file and returns 204. The other receives 412, rereads the new bytes and must reconcile before retrying. For a new file use `If-None-Match: *`. The winner gets 201. A DELETE guarded by the same tag can also race with a PUT. Only the winner takes effect. Recreating the same bytes after deletion gives a new ETag.

[The two-client tests](../tests/files.py) use independent HTTP connections, synchronization barriers, six rounds per race and a control file on each backend. They also hold a partial PUT open while a second client publishes, then check that the stale upload cannot replace the winner. These tests measure server preconditions. A client that sends unconditional writes can still overwrite a later edit.
