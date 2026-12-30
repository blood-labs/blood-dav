# WebDAV conformance and interoperability

[RFC 4918 §18](https://www.rfc-editor.org/rfc/rfc4918.html#section-18) defines compliance per resource. The original review covered [3299ba8](https://github.com/blood-labs/blood-dav/commit/3299ba8242467aa17cc9a16206ce4e4133047b08). The server implements the core methods, properties, conditional requests and locking in RFC 4918. The class header is the implementation's declaration. Independent clients and automated checks exercise the cases listed below. They do not establish certification, suitability for production or support for separate protocols such as CalDAV, CardDAV, ACL or versioning.

## Discovery

On a writable root, [OPTIONS](../app/dispatch.blood) reports `DAV: 1, 2, 3` by default. The [transport](../server/listener.blood) includes the header on challenges and errors. Allow describes the methods at the requested URL, or the whole server for `OPTIONS *`. Read-only roots omit DAV, deny writes and report an empty supportedlock. Set `BLOOD_DAV_EXPERIMENTAL_CLASSES=0` for a control run without discovery. The previous opt-in value `1` now matches the default. Compare the [client results](clients.md) before and after the change.

| Class | Requirements | Review status |
| --- | --- | --- |
| [1](https://www.rfc-editor.org/rfc/rfc4918.html#section-18.1) | HTTP/1.1, all applicable mandatory DAV behavior and `1` on all OPTIONS responses. | Writable roots. [Challenge and error cases](../tests/auth.py) include 401, 400 and 415. |
| [2](https://www.rfc-editor.org/rfc/rfc4918.html#section-18.2) | Class 1, LOCK, supportedlock, lockdiscovery, Time-Out responses, Lock-Token requests and `1, 2` on OPTIONS. | Writable roots. Tests cover independent authenticated lock holders and both timeout spellings. |
| [3](https://www.rfc-editor.org/rfc/rfc4918.html#section-18.3) | Class 1 and the RFC 4918 revisions to RFC 2518. Advertise `1, 3` or `1, 2, 3`. | Writable roots. Checks include locks on unmapped URLs, refresh, allprop with include, error conditions and property preservation. |

## Findings from the independent review

The [review of PR #35](https://github.com/blood-labs/blood-dav/issues/78) found cases the default Litmus groups did not exercise. The regression tests run against disk and memory.

- [Properties](../tests/prop_client.py) and [request bodies](../tests/bodies.py) cover invalid XML names, namespace rules, duplicate owners, language resets and quoted media parameters. Read the [upgrade note](property-recovery.md) before using a disk store from a prerelease build.
- [Lock tests](../tests/locks.py) distinguish protecting a new member from matching a lock on an unmapped URL. They also cover overlapping shared locks, inheritance on COPY and MOVE and the [error for a failed refresh](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.10.6). A stale ETag alone does not indicate a stale token.
- [Request tests](../tests/files.py) exercise repeated list fields, valid URI forms, ordinary method errors before validators and DAV If on OPTIONS. Percent-encode non-ASCII path bytes. The [If-Range rule](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.5) requires a strong validator. A matching strong tag allows a partial response. A date alone cannot disambiguate same-second replacements here, so the server returns the whole file.

The [seven-server comparison](../benchmarks/parity/README.md) covers a smaller set of observable behaviors. Use the [client matrix](clients.md) to check a particular client and transport.

## Requirements and evidence

Section links refer to RFC 4918. The [verified errata](https://www.rfc-editor.org/rfc/inline-errata/rfc4918.html) restore mandatory MKCOL support (1430), correct whitespace in an If example (1068), and clarify that the matching-prefix rule applies to multistatus references, while dot segments remain forbidden in all Simple-ref values (1519).

| Sections | Behavior and checks | Limits or follow-up |
| --- | --- | --- |
| [4–5](https://www.rfc-editor.org/rfc/rfc4918.html#section-4), 8.3, 10.3 | [URI tests](../tests/aliases.py) cover same-origin destinations, encoded names, collection slashes, case and Unicode variants. [Storage](../storage/store.blood) resolves native macOS names before locks, properties and conditions. | One process owns the disk tree. No alias guarantee on case-folding Linux mounts. Remote COPY and MOVE are refused. |
| [6–7](https://www.rfc-editor.org/rfc/rfc4918.html#section-6), 9.10–9.11, 15.8, 15.10 | [Lock ownership](https://github.com/blood-labs/blood-dav/pull/64) binds writes, refresh and unlock to the authenticated creator. [Tests](../tests/auth.py) exercise independent shared owners, collection membership and both sides of a move. | Anonymous callers share one principal. Locks end on restart by default. [Disk persistence](persistent-locks.md) is optional. A deep LOCK conflict reports a 423 member in a 207 response, with 424 for a dependent root. |
| [8.1–8.5](https://www.rfc-editor.org/rfc/rfc4918.html#section-8.1), 17, 19 | [Body tests](../tests/bodies.py) cover UTF-8, UTF-16, unsupported bodies and encodings. [Property tests](../properties/store_tests.blood) check inherited xml:lang, namespaces, mixed content and extensions. | XML is limited to 1 MiB before and after conversion. DTDs are rejected. Declarations are checked after normalization. Unknown XML extensions are ignored where allowed. |
| [8.6–8.8](https://www.rfc-editor.org/rfc/rfc4918.html#section-8.6), 12 | [File tests](../tests/files.py) exercise validators, ranges and competing writes. [Restart tests](../tests/prop_client.py) check replacement timestamps. The [HTTP-date parser](../dates/http.blood) accepts IMF-fixdate, RFC 850 and asctime, including the [50-year rule](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.7). | HTTP dates have one-second precision. Use ETags for changes within one second. Unsigned timestamps clamp dates before 1970 to zero. |
| [9.1–9.2](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.1), 11, 13–14, 16 | [PROPFIND](../properties/store.blood) supports propname, selected names and allprop plus include. [Listing tests](../app/discovery_tests.blood) distinguish empty and unreadable collections. [PROPPATCH](../properties/patch.blood) applies changes in order and reports protected, dependent and persistence failures per property. | Discovery stops at 50,000 entries. Interrupted storage changes can require [journal review](property-recovery.md). |
| [9.3–9.5](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.3), 9.7, 15 | [Representation metadata](https://github.com/blood-labs/blood-dav/pull/65) carries media type and language through PUT, GET, HEAD, properties, copies and restarts. [HTTP checks](../tests/prop_client.py) include rollback and persistence failures. | Collection GET and HEAD require [`--browse`](clients.md#browse-a-folder). No POST support. Resources that predate [creation dates](clients.md#creation-dates) may lack one. An unset display name falls back to the path. |
| [9.6](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.6), 9.8–9.9, 10.2, 10.6 | [Collection changes](https://github.com/blood-labs/blood-dav/pull/68) handle shallow COPY, file Depth, Overwrite, member errors and [recursive DELETE, COPY and MOVE conditions](../storage/conditions.blood). [Storage tests](../storage/store_tests.blood) check rollback and private cleanup. | A detected member error stops the tree operation before publication. Disk publication requires same-filesystem rename and, for replacements, atomic exchange. |
| [10.1–10.7](https://www.rfc-editor.org/rfc/rfc4918.html#section-10), 16 | [Lock tests](../tests/locks.py) exercise tagged If alternatives, token submission, DAV errors and timeouts. [LOCK](../locks/book.blood) emits the granted timeout in XML, Time-Out and Timeout. | Keywords follow [§2](https://www.rfc-editor.org/rfc/rfc4918.html#section-2). Tokens and opaque ETags retain their exact spelling, even when a quoted tag contains a closing bracket. |
| [18](https://www.rfc-editor.org/rfc/rfc4918.html#section-18) | [Transport tests](../tests/transport.py) exercise Date, chunked uploads, connection reuse, Continue and interrupted writes. | [File tests](../tests/files.py) check [absolute-form targets and Host validation](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2), 8 KiB URI and 16 KiB header limits and method errors before validators. |
| [20.1–20.8](https://www.rfc-editor.org/rfc/rfc4918.html#section-20.1) | [Digest](https://github.com/blood-labs/blood-dav/pull/63) uses SHA-256. [TLS](https://github.com/blood-labs/blood-dav/pull/66) enables Basic only over HTTPS. [TLS tests](../tests/tls.py) cover certificate checks, startup failures and refusal before upload. | [Separate account roots](user-roots.md) are optional. WebDAV ACLs are unsupported. Digest alone leaves content visible. The Blood TLS implementation is pre-alpha. |

## Reproduce the checks

Use Blood 0.0.26, Python 3 and [Litmus 0.18](https://notroj.github.io/litmus/litmus-0.18.tar.gz) on PATH. The Litmus source archive SHA-256 is `efb3a1b91472760f66f2fcb4ca2b58af19c024fb0263ca725f1f1b44182fd8ca`. The TLS fixture uses the openssl CLI for disposable certificates. Run from the repository root.

```sh
make check
make check-release
python3 tests/litmus_matrix.py ./build/blood-dav --json build/litmus.json
```

The [driver](../tests/litmus_matrix.py) validates the Litmus version and runs each group against a fresh, writable loopback instance with the default class settings. Preserve the JSON with the server digest, configuration and suite output. Record [client checks](clients.md) separately.

## Release check for v0.7.0

The [v0.7.0 preview](https://github.com/blood-labs/blood-dav/releases/tag/v0.7.0) passed [106/106 Litmus checks](litmus-v0.7.0.json) on each store and [19/19 disk trials](../benchmarks/parity/m1-v0.7.0.jsonl) on an M1 Pro running macOS 27.2.1. Independent frozen Blood 0.0.26 builds on the M1 Pro and M4 produced identical macOS executables. The [M4 client matrix](clients.md#what-worked-on-macos) passed 38/40 workflows. Both failures involved Swift URLSession and Digest-only HTTP.

All three extracted executables passed 283 HTTP and 11 HTTPS tests each. The source check also runs a [32-client benchmark test](../benchmarks/test_clients.py). The static Linux builds also passed the private listener test in an isolated Arm64 VM, with QEMU for x86-64. On macOS, a copy of a v0.6.0 disk root retained its files and custom properties. A new file retained its creation date across restart. v0.6.0 refused the updated root and reopened the unchanged backup. See the [upgrade guide](property-recovery.md#incremental-file-changes-in-v070).

Use the release’s `SHA256SUMS` for the archives. These SHA-256 digests identify the executables after extraction.

| Target | Executable bytes | SHA-256 |
| --- | ---: | --- |
| macOS Arm64 | 2,129,270 | `2bc1ad5fdf54d4d93efa950949657c3ee53c7480ef113593294edce4933d1ccf` |
| Linux Arm64 (musl) | 2,113,808 | `3c762bfcdb30d44874526eebc72f870a14dc28f28178214a653803ba2bdc05d6` |
| Linux x86-64 (musl) | 2,324,152 | `a3bf24f613713856197fe2ee995228bb880201b93ec82e2b6323b4abfabf11ad` |

## Release check for v0.6.0

The [v0.6.0 preview](https://github.com/blood-labs/blood-dav/releases/tag/v0.6.0) passed [106/106 Litmus checks](litmus-v0.6.0.json) on each store and [19/19 disk trials](../benchmarks/parity/m1-v0.6.0.jsonl) on an M1 Pro running macOS 27.2.1. Frozen Blood 0.0.26 builds on the M1 Pro and M4 produced identical executables. The [M4 client matrix](clients.md#what-worked-on-macos) passed 38 of 40 workflows, including all 24 HTTPS cases.

All three extracted binaries passed 279 HTTP and 11 HTTPS tests each. These include [collection sync](../tests/collection_sync.py), [creation dates](../tests/creation_dates.py), [compact responses](../tests/prefer.py) and [folder metadata](../tests/browse.py). Both static Linux binaries also passed a private listener test in an isolated Arm64 VM. The x86-64 binary ran under QEMU in that guest.

Use the release’s `SHA256SUMS` for the archives. These SHA-256 digests identify the executables after extraction.

| Target | Executable bytes | SHA-256 |
| --- | ---: | --- |
| macOS Arm64 | 2,095,974 | `97342b333fb2753187f48b7602218b0fda5b3f431ba72aafd30e481ad716946e` |
| Linux Arm64 (musl) | 2,086,600 | `5c05e89cafed14f91a6ecc8c628f7ede7bf403c06843f6d1e6b7cdef21e12af5` |
| Linux x86-64 (musl) | 2,293,304 | `81282abbee814028671508ebb28284981d689051a80be80c33aef0d37edb3665` |

## Release check for v0.5.0

The [v0.5.0 preview](https://github.com/blood-labs/blood-dav/releases/tag/v0.5.0) passed [106/106 default Litmus tests](litmus-v0.5.0.json) on each store and [19/19 disk trials](../benchmarks/parity/m1-v0.5.0.jsonl) on an M1 Pro with macOS 27.2.1. Independent M1 Pro and M4 builds with Blood 0.0.26 produced identical macOS executables.

Each extracted executable passed 236 HTTP and 11 HTTPS tests, including the [persistent lock](../tests/persistent_locks.py) and [browser upload](../tests/browser_upload.py) suites. The static Linux builds ran in an isolated Arm64 guest with QEMU for x86-64. The [M4 client tests](clients.md#what-worked-on-macos) also covered WebKit uploads across server restarts and the known Swift Digest limitation.

Use the release’s `SHA256SUMS` for the archives. These SHA-256 digests identify the executables after extraction.

| Target | Executable bytes | SHA-256 |
| --- | ---: | --- |
| macOS Arm64 | 2,029,238 | `88cf4d279526b31fa3a884a87da96fb6f01c742cdba383a465488634d6a5b54b` |
| Linux Arm64 (musl) | 2,013,576 | `8f0d6ed930141de70236107cd7ed1418ca67d5f678b2810b2fc093f012a2e73a` |
| Linux x86-64 (musl) | 2,232,184 | `0b1d2f4561a3dbf22d194686e84938edf58894fe8b8d9462b043ed7d18863e03` |

## Release check for v0.3.0

The [v0.3.0 preview](https://github.com/blood-labs/blood-dav/releases/tag/v0.3.0) passed [106/106 default Litmus tests](litmus-v0.3.0.json) on each store and [19/19 disk trials](../benchmarks/parity/m1-v0.3.0.jsonl) on an M1 Pro with macOS 27.2.1. The M1 Pro and M4 independently built identical macOS executables with Blood 0.0.26.

Each extracted binary passed 197 HTTP and 11 HTTPS tests. The [combined flag test](../tests/request_log.py) checks that `--omit-etags --log-compact` preserves conditional writes, returns the saved bytes and logs only methods and status codes. The [TLS tests](../tests/tls.py) also check the startup diagnostic for explicit EC parameters. The static Linux packages ran in an isolated Arm64 guest with QEMU for x86-64. See the [client results](clients.md#what-worked-on-macos) for interoperability limits.

These SHA-256 digests identify the executables after extraction. Use the release’s `SHA256SUMS` for the archives.

| Target | Executable bytes | SHA-256 |
| --- | ---: | --- |
| aarch64-linux-musl | 1,974,920 | `f4703224ebd0aab4bc90d1e36598e0d973dee34376056a30650b95244479e82b` |
| macos-arm64 | 1,979,670 | `4f72cd64b148b98adc1c1f841048553a57738f26f16c2ea41539d6c401f8588a` |
| x86_64-linux-musl | 2,182,712 | `4fa4dc859ee7453a68ad157f36dbbd7f14d6b0a9bb4760a557cf6b1bbaf85f4d` |

## Release check for v0.2.0

The [v0.2.0 preview](https://github.com/blood-labs/blood-dav/releases/tag/v0.2.0) passed **106/106 default Litmus tests on each backend** and **19/19 disk trials** on an M1 Pro running macOS 27.2.1. The [Litmus output](litmus-v0.2.0.json) and [HTTP trials](../benchmarks/parity/m1-v0.2.0.jsonl) record the SHA-256 of the macOS arm64 executable. It matched the packaged binary byte for byte. Every disk trial reproduced the v0.1.0 result.

The default Litmus groups cover the core protocol. Separate tests exercise [directory browsing](../tests/browse.py), [per-user roots](../tests/user_roots.py), [append-only uploads](../tests/partial_uploads.py), [request logs](../tests/request_log.py) and [private IPv4 access](../tests/lan.py). The network fixture uses isolated Linux interfaces. It does not exercise physical devices or VPN software.

### Preview executables

These digests identify the executables **after extraction**. Use the release’s `SHA256SUMS` to verify the downloaded archives. The Apple Silicon binary links only to libSystem. Both packaged Linux binaries are static musl builds. The native Ubuntu benchmark uses separately built executables.

| Target | Executable bytes | SHA-256 |
| --- | ---: | --- |
| aarch64-linux-musl | 1,997,256 | `afa9c11b8b0ff20c8b148bab9810ca70c26c37d1f888bd4c3dbc0a92b8814453` |
| macos-arm64 | 1,996,502 | `73b902837ccab569eca4bacc90180d57ff50d82a6a3817af629743093213a798` |
| x86_64-linux-musl | 2,192,504 | `a9713a98a385dfad4d5ebf086d5687f35b15052a7ae17b6890c607cff5c48164` |

The [packaging checks](../scripts/README.md#developer-preview-packages) ran 190 HTTP and 10 HTTPS tests on each extracted executable. Linux also ran the private listener fixture. The Linux guest ran Arm64 directly and x86-64 under QEMU. The [native Linux jobs](https://github.com/blood-labs/blood-dav/actions/runs/52640210316) cover both architectures from source.

## Release check for v0.1.0

The macOS arm64 executable from the [v0.1.0 archive](https://github.com/blood-labs/blood-dav/releases/tag/v0.1.0) passed **106/106 default Litmus tests on each storage backend** and **19/19 disk trials** on an M1 Pro. The [Litmus report](litmus-v0.1.0.json) and [HTTP traces](../benchmarks/parity/m1-v0.1.0.jsonl) identify the same executable by SHA-256. Its bytes matched a fresh Blood 0.0.26 release build. The results for every group below and every blood-dav trial in the [seven-server comparison](../benchmarks/parity/README.md) were unchanged.

## Results on 3299ba8

The release build passed **57 native tests, 137 HTTP tests and 8 TLS tests** on macOS 27.2.1 arm64 using Blood 0.0.26. The [native Linux jobs](https://github.com/blood-labs/blood-dav/actions/runs/52618724203) passed on x86-64 and Arm64. The [Litmus report](litmus-3299ba8.json) includes the executable digest and output for each group. Earlier reports cover [6a0db19](litmus-6a0db19.json) with default discovery and [8ef96ac](litmus-8ef96ac.json) with opt-in discovery.

| Litmus 0.18 group | Memory passed / scheduled | Disk passed / scheduled |
| --- | ---: | ---: |
| basic | 16 / 16 | 16 / 16 |
| copymove | 13 / 13 | 13 / 13 |
| props | 33 / 33 | 33 / 33 |
| locks | 40 / 40 | 40 / 40 |
| http | 4 / 4 | 4 / 4 |
| **Total** | **106 / 106** | **106 / 106** |

Both runs recorded zero failures, skips, unrun cases and warnings. Counts include setup, repeats and cleanup. The five default groups exclude large-file, protected-subtree and lock stress programs. Authentication, TLS and third-party clients require separate evidence.

## Standalone packages

The following sizes refer to development snapshots at `3299ba8`. See the [v0.1.0 release](https://github.com/blood-labs/blood-dav/releases/tag/v0.1.0) for the v0.1.0 archives.

Each [development archive](../scripts/README.md) at `3299ba8` passed **145/145 HTTP and HTTPS checks** after unpacking. Two builds in separate clean directories produced byte-identical archives and [matching SHA-256 checksums](snapshots-3299ba8.sha256). All internal checksums, the [project license](../LICENSE) and upstream notices were verified. The macOS executable matched the Litmus binary and the M4 client build byte for byte. No packages were published.

| Target | Executable bytes | Archive bytes | Runtime and test environment |
| --- | ---: | ---: | --- |
| macOS arm64 | 1,913,318 | 992,762 | Ad hoc signature verified, only libSystem. M1 Pro. |
| Linux arm64 | 1,911,160 | 1,120,446 | Static musl. Native architecture in a Linux guest. |
| Linux x86-64 | 2,104,760 | 1,111,125 | Static musl. QEMU user mode in a Linux guest. |

The native Ubuntu workflow checks a separate build from source on each architecture. The static Linux archives have no dynamic interpreter. The pre-alpha TLS dependency and the single-writer disk policy still limit use to isolated, disposable environments.

For comparison, the [earlier 6a0db19 packages](https://github.com/blood-labs/blood-dav/blob/c6ea8e6ba9f8b3fb49500847d4be8264f3a12f8d/docs/conformance.md#standalone-packages) passed 112 tests each. The macOS archive in that report was 974,874 bytes. These earlier snapshots predate the project license.
