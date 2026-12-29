# WebDAV conformance and interoperability

[RFC 4918 §18](https://www.rfc-editor.org/rfc/rfc4918.html#section-18) defines compliance per resource. This review covers [a575de0](https://github.com/blood-labs/blood-dav/commit/a575de0) and identifies the HTTP-date change separately. The historical Litmus run below predates these changes. A passing suite establishes only the behavior it exercises.

## Discovery at a575de0

[OPTIONS](../app.blood) returns a resource-specific Allow header. Asterisk-form OPTIONS covers the server. The default omits DAV class tokens. For writable compatibility fixtures, `BLOOD_DAV_EXPERIMENTAL_CLASSES=1` adds `DAV: 1, 2` to successful OPTIONS responses. Read-only mode omits DAV, denies writes and reports an empty supportedlock. The [client driver](../tests/clients.py) accepts `--classes default`, `enabled` or `disabled`.

| Class | Requirements | Review status |
| --- | --- | --- |
| [1](https://www.rfc-editor.org/rfc/rfc4918.html#section-18.1) | HTTP/1.1, all applicable mandatory DAV behavior and `1` on all OPTIONS responses. | Withheld by default. Verify the remaining items below, including OPTIONS error paths. |
| [2](https://www.rfc-editor.org/rfc/rfc4918.html#section-18.2) | Class 1, LOCK, supportedlock, lockdiscovery, Time-Out responses, Lock-Token requests and `1, 2` on OPTIONS. | Experimental. Principal checks and both timeout spellings are implemented. Class 1 remains a prerequisite. |
| [3](https://www.rfc-editor.org/rfc/rfc4918.html#section-18.3) | Class 1 and the RFC 4918 revisions to RFC 2518. Advertise `1, 3` or `1, 2, 3`. | Never advertised at this revision. |

## Requirements and evidence

Section links refer to RFC 4918. The [verified errata](https://www.rfc-editor.org/rfc/inline-errata/rfc4918.html) restore mandatory MKCOL support (1430), correct whitespace in an If example (1068), and clarify that the matching-prefix rule applies to multistatus references, while dot segments remain forbidden in all Simple-ref values (1519).

| Sections | Behavior and checks | Limits or follow-up |
| --- | --- | --- |
| [4–5](https://www.rfc-editor.org/rfc/rfc4918.html#section-4), 8.3, 10.3 | [URI tests](../tests/aliases.py) cover same-origin destinations, encoded names, collection slashes, case and Unicode variants. [Storage](../storage.blood) resolves native macOS names before locks, properties and conditions. | One process owns the disk tree. No alias guarantee on case-folding Linux mounts. Remote COPY and MOVE are refused. |
| [6–7](https://www.rfc-editor.org/rfc/rfc4918.html#section-6), 9.10–9.11, 15.8, 15.10 | [Lock ownership](https://github.com/blood-labs/blood-dav/pull/64) binds writes, refresh and unlock to the authenticated creator. [Tests](../tests/auth.py) exercise independent shared owners, collection membership and both sides of a move. | Anonymous callers share one principal. Locks expire on restart. A deep LOCK conflict reports a 423 member in a 207 response, with 424 for a dependent root. |
| [8.1–8.5](https://www.rfc-editor.org/rfc/rfc4918.html#section-8.1), 17, 19 | [Body tests](../tests/bodies.py) cover UTF-8, UTF-16, unsupported bodies and encodings. [Property tests](../properties_tests.blood) check inherited xml:lang, namespaces, mixed content and extensions. | XML is limited to 1 MiB before and after conversion. DTDs are rejected. Recheck declaration and extension handling after XML changes. |
| [8.6–8.8](https://www.rfc-editor.org/rfc/rfc4918.html#section-8.6), 12 | [File tests](../tests/files.py) exercise validators, ranges and competing writes. [Restart tests](../tests/prop_client.py) check replacement timestamps. The [HTTP-date follow-up](../dates.blood) accepts IMF-fixdate, RFC 850 and asctime, including the [50-year rule](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.7). | HTTP dates have one-second precision. Use ETags for changes within one second. Unsigned timestamps clamp dates before 1970 to zero. |
| [9.1–9.2](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.1), 11, 13–14, 16 | [PROPFIND](../properties.blood) supports propname, selected names and allprop plus include. [Listing tests](../discovery_tests.blood) distinguish empty and unreadable collections. [PROPPATCH](../properties_patch.blood) applies changes in order and reports protected, dependent and persistence failures per property. | Discovery stops at 50,000 entries. Interrupted storage changes can require [journal review](property-recovery.md). |
| [9.3–9.5](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.3), 9.7, 15 | [Representation metadata](https://github.com/blood-labs/blood-dav/pull/65) carries media type and language through PUT, GET, HEAD, properties, copies and restarts. [HTTP checks](../tests/prop_client.py) include rollback and persistence failures. | No collection GET representation or POST. Creation time is unavailable. An unset display name falls back to the path. |
| [9.6](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.6), 9.8–9.9, 10.2, 10.6 | [Collection changes](https://github.com/blood-labs/blood-dav/pull/68) handle shallow COPY, file Depth, Overwrite, member errors and [recursive COPY/MOVE conditions](../storage_conditions.blood). [Storage tests](../storage_tests.blood) check rollback and private cleanup. | At a575de0, recursive DELETE still needs member HTTP conditions. Disk publication requires same-filesystem rename and, for replacements, atomic exchange. |
| [10.1–10.7](https://www.rfc-editor.org/rfc/rfc4918.html#section-10), 16 | [Lock tests](../tests/locks.py) exercise tagged If alternatives, token submission, DAV errors and timeouts. [LOCK](../locks.blood) emits the granted timeout in XML, Time-Out and Timeout. | Verify case-insensitive header keywords under [§2](https://www.rfc-editor.org/rfc/rfc4918.html#section-2), including Not, Overwrite and LOCK Depth. |
| [18](https://www.rfc-editor.org/rfc/rfc4918.html#section-18) | [Transport tests](../tests/transport.py) exercise Date, chunked uploads, connection reuse, Continue and interrupted writes. | At a575de0, check DAV class tokens on challenges and rejected OPTIONS, [absolute-form targets and Host validation](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2). |
| [20.1–20.8](https://www.rfc-editor.org/rfc/rfc4918.html#section-20.1) | [Digest](https://github.com/blood-labs/blood-dav/pull/63) uses SHA-256. [TLS](https://github.com/blood-labs/blood-dav/pull/66) enables Basic only over HTTPS. [TLS tests](../tests/tls.py) cover certificate checks, startup failures and refusal before upload. | [Local modes](authentication.md) share one root and lack per-user ACLs. Digest alone leaves content visible. The Blood TLS implementation is pre-alpha. |

## Reproduce the checks

Use Blood 0.0.26, Python 3 and [Litmus 0.18](https://notroj.github.io/litmus/litmus-0.18.tar.gz) on PATH. The Litmus source archive SHA-256 is `efb3a1b91472760f66f2fcb4ca2b58af19c024fb0263ca725f1f1b44182fd8ca`. The TLS fixture uses the openssl CLI for disposable certificates. Run from the repository root.

```sh
make check
make check-tls
python3 tests/litmus_matrix.py ./build/blood-dav --json build/litmus.json
```

The [driver](../tests/litmus_matrix.py) validates the Litmus version and runs each group against a fresh, writable loopback instance with experimental class discovery enabled. Preserve the JSON with the server digest, configuration and suite output. Record [client checks](clients.md) separately.

## Historical Litmus results at 8ef96ac

The [saved report](litmus-8ef96ac.json) covers [8ef96ac](https://github.com/blood-labs/blood-dav/commit/8ef96ac) on macOS 27.2.1 arm64 with experimental class headers. The release executable SHA-256 was `2c46093397573a8a41920473b23d57e96d59bc9f7771d3559c3e9b78ae512cef`. These results do not describe the current binary.

| Litmus 0.18 group | Memory passed / scheduled | Disk passed / scheduled |
| --- | ---: | ---: |
| basic | 16 / 16 | 16 / 16 |
| copymove | 13 / 13 | 13 / 13 |
| props | 33 / 33 | 33 / 33 |
| locks | 40 / 40 | 40 / 40 |
| http | 4 / 4 | 4 / 4 |
| **Total** | **106 / 106** | **106 / 106** |

Both runs recorded zero failures, skips, unrun cases and warnings. Counts include setup, repeats and cleanup. The five default groups exclude large-file, protected-subtree and lock stress programs. Authentication, TLS and third-party clients require separate evidence.
