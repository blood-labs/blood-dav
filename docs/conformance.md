# WebDAV conformance and interoperability

[RFC 4918 §18](https://www.rfc-editor.org/rfc/rfc4918.html#section-18) defines compliance per resource. This review covers [6a0db19](https://github.com/blood-labs/blood-dav/commit/6a0db197e5a28bdaf3dccfec7eae83b9c76c64df). The server implements the core methods, properties, conditional requests and locking in RFC 4918. The class header is the implementation's declaration. Independent clients and automated checks exercise the cases listed below. They do not establish certification, suitability for production or support for separate protocols such as CalDAV, CardDAV, ACL or versioning.

## Discovery

On a writable root, [OPTIONS](../app.blood) reports `DAV: 1, 2, 3` by default. The [transport](../server.blood) includes the header on challenges and errors. Allow describes the methods at the requested URL, or the whole server for `OPTIONS *`. Read-only roots omit DAV, deny writes and report an empty supportedlock. Set `BLOOD_DAV_EXPERIMENTAL_CLASSES=0` for a control run without discovery. The previous opt-in value `1` now matches the default. Compare the [client results](clients.md) before and after the change.

| Class | Requirements | Review status |
| --- | --- | --- |
| [1](https://www.rfc-editor.org/rfc/rfc4918.html#section-18.1) | HTTP/1.1, all applicable mandatory DAV behavior and `1` on all OPTIONS responses. | Writable roots. [Challenge and error cases](../tests/auth.py) include 401, 400 and 415. |
| [2](https://www.rfc-editor.org/rfc/rfc4918.html#section-18.2) | Class 1, LOCK, supportedlock, lockdiscovery, Time-Out responses, Lock-Token requests and `1, 2` on OPTIONS. | Writable roots. Tests cover independent authenticated lock holders and both timeout spellings. |
| [3](https://www.rfc-editor.org/rfc/rfc4918.html#section-18.3) | Class 1 and the RFC 4918 revisions to RFC 2518. Advertise `1, 3` or `1, 2, 3`. | Writable roots. Checks include locks on unmapped URLs, refresh, allprop with include, error conditions and property preservation. |

## Requirements and evidence

Section links refer to RFC 4918. The [verified errata](https://www.rfc-editor.org/rfc/inline-errata/rfc4918.html) restore mandatory MKCOL support (1430), correct whitespace in an If example (1068), and clarify that the matching-prefix rule applies to multistatus references, while dot segments remain forbidden in all Simple-ref values (1519).

| Sections | Behavior and checks | Limits or follow-up |
| --- | --- | --- |
| [4–5](https://www.rfc-editor.org/rfc/rfc4918.html#section-4), 8.3, 10.3 | [URI tests](../tests/aliases.py) cover same-origin destinations, encoded names, collection slashes, case and Unicode variants. [Storage](../storage.blood) resolves native macOS names before locks, properties and conditions. | One process owns the disk tree. No alias guarantee on case-folding Linux mounts. Remote COPY and MOVE are refused. |
| [6–7](https://www.rfc-editor.org/rfc/rfc4918.html#section-6), 9.10–9.11, 15.8, 15.10 | [Lock ownership](https://github.com/blood-labs/blood-dav/pull/64) binds writes, refresh and unlock to the authenticated creator. [Tests](../tests/auth.py) exercise independent shared owners, collection membership and both sides of a move. | Anonymous callers share one principal. Locks expire on restart. A deep LOCK conflict reports a 423 member in a 207 response, with 424 for a dependent root. |
| [8.1–8.5](https://www.rfc-editor.org/rfc/rfc4918.html#section-8.1), 17, 19 | [Body tests](../tests/bodies.py) cover UTF-8, UTF-16, unsupported bodies and encodings. [Property tests](../properties_tests.blood) check inherited xml:lang, namespaces, mixed content and extensions. | XML is limited to 1 MiB before and after conversion. DTDs are rejected. Declarations are checked after normalization. Unknown XML extensions are ignored where allowed. |
| [8.6–8.8](https://www.rfc-editor.org/rfc/rfc4918.html#section-8.6), 12 | [File tests](../tests/files.py) exercise validators, ranges and competing writes. [Restart tests](../tests/prop_client.py) check replacement timestamps. The [HTTP-date parser](../dates.blood) accepts IMF-fixdate, RFC 850 and asctime, including the [50-year rule](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.7). | HTTP dates have one-second precision. Use ETags for changes within one second. Unsigned timestamps clamp dates before 1970 to zero. |
| [9.1–9.2](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.1), 11, 13–14, 16 | [PROPFIND](../properties.blood) supports propname, selected names and allprop plus include. [Listing tests](../discovery_tests.blood) distinguish empty and unreadable collections. [PROPPATCH](../properties_patch.blood) applies changes in order and reports protected, dependent and persistence failures per property. | Discovery stops at 50,000 entries. Interrupted storage changes can require [journal review](property-recovery.md). |
| [9.3–9.5](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.3), 9.7, 15 | [Representation metadata](https://github.com/blood-labs/blood-dav/pull/65) carries media type and language through PUT, GET, HEAD, properties, copies and restarts. [HTTP checks](../tests/prop_client.py) include rollback and persistence failures. | No collection GET representation or POST. Creation time is unavailable. An unset display name falls back to the path. |
| [9.6](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.6), 9.8–9.9, 10.2, 10.6 | [Collection changes](https://github.com/blood-labs/blood-dav/pull/68) handle shallow COPY, file Depth, Overwrite, member errors and [recursive DELETE, COPY and MOVE conditions](../storage_conditions.blood). [Storage tests](../storage_tests.blood) check rollback and private cleanup. | A detected member error stops the tree operation before publication. Disk publication requires same-filesystem rename and, for replacements, atomic exchange. |
| [10.1–10.7](https://www.rfc-editor.org/rfc/rfc4918.html#section-10), 16 | [Lock tests](../tests/locks.py) exercise tagged If alternatives, token submission, DAV errors and timeouts. [LOCK](../locks.blood) emits the granted timeout in XML, Time-Out and Timeout. | Keywords follow [§2](https://www.rfc-editor.org/rfc/rfc4918.html#section-2). Tokens and opaque ETags retain their exact spelling, even when a quoted tag contains a closing bracket. |
| [18](https://www.rfc-editor.org/rfc/rfc4918.html#section-18) | [Transport tests](../tests/transport.py) exercise Date, chunked uploads, connection reuse, Continue and interrupted writes. | [File tests](../tests/files.py) check [absolute-form targets and Host validation](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2), 8 KiB URI and 16 KiB header limits and method errors before validators. |
| [20.1–20.8](https://www.rfc-editor.org/rfc/rfc4918.html#section-20.1) | [Digest](https://github.com/blood-labs/blood-dav/pull/63) uses SHA-256. [TLS](https://github.com/blood-labs/blood-dav/pull/66) enables Basic only over HTTPS. [TLS tests](../tests/tls.py) cover certificate checks, startup failures and refusal before upload. | [Local modes](authentication.md) share one root and lack per-user ACLs. Digest alone leaves content visible. The Blood TLS implementation is pre-alpha. |

## Reproduce the checks

Use Blood 0.0.26, Python 3 and [Litmus 0.18](https://notroj.github.io/litmus/litmus-0.18.tar.gz) on PATH. The Litmus source archive SHA-256 is `efb3a1b91472760f66f2fcb4ca2b58af19c024fb0263ca725f1f1b44182fd8ca`. The TLS fixture uses the openssl CLI for disposable certificates. Run from the repository root.

```sh
make check
make check-tls
python3 tests/litmus_matrix.py ./build/blood-dav --json build/litmus.json
```

The [driver](../tests/litmus_matrix.py) validates the Litmus version and runs each group against a fresh, writable loopback instance with the default class settings. Preserve the JSON with the server digest, configuration and suite output. Record [client checks](clients.md) separately.

## Results on 6a0db19

Blood 0.0.26 on macOS 27.2.1 arm64 passed 56 native tests, 104 HTTP tests and eight TLS tests. Both [native Linux jobs](https://github.com/blood-labs/blood-dav/actions/runs/52612614393) passed. The [Litmus report](litmus-6a0db19.json) records the default settings and executable SHA-256 `24a7daf8305da8fcf9ee99384c025fcf582e7567c5ecfd2efb5bf154c2a8c6ee`. The [previous report](litmus-8ef96ac.json) used the opt-in header.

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

Each [development archive](../scripts/README.md) was unpacked and passed 112/112 HTTP and HTTPS checks with its own executable. Two independent builds from the same commit produced byte-identical archives and matching checksums. The macOS archive also passed all 212 Litmus checks, rclone and curl on both stores. No package was published.

| Target | Executable bytes | Archive bytes | Runtime and test environment |
| --- | ---: | ---: | --- |
| macOS arm64 | 1,880,134 | 974,874 | Ad hoc signature verified, only libSystem. M1 Pro. |
| Linux arm64 | 1,870,840 | 1,099,644 | Static musl. Native architecture in a Linux guest. |
| Linux x86-64 | 2,063,224 | 1,089,762 | Static musl. QEMU user mode in a Linux guest. |

The native Ubuntu workflow checks a separate build from source on each architecture. The static Linux archives have no dynamic interpreter. The pre-alpha TLS dependency and the single-writer disk policy still limit use to isolated, disposable environments.
