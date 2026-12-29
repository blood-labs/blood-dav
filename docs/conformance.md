# WebDAV conformance and interoperability evidence

**No class is ready for a release claim.** The [RFC 4918 compliance rules](https://www.rfc-editor.org/rfc/rfc4918.html#section-18) apply per resource. A successful Litmus run demonstrates compatibility with those requests. It leaves mandatory behavior untested.

This snapshot covers [b2d2c4d](https://github.com/blood-labs/blood-dav/commit/b2d2c4d), Blood 0.0.26, macOS 27.2.1 on arm64. Track further review in [#26](https://github.com/blood-labs/blood-dav/issues/26), [client interoperability](https://github.com/blood-labs/blood-dav/issues/27) and [native Linux verification](https://github.com/blood-labs/blood-dav/issues/45). Recheck the evidence whenever the handler or its advertisements change.

## What clients see

[The handler](../app.blood) sends `DAV: 1, 2` for writable OPTIONS. [The loopback test](../tests/loopback.py) checks that exact response. Read-only OPTIONS omits the DAV header and limits Allow to OPTIONS, GET, HEAD and PROPFIND. A direct request confirmed both modes. The writable response overstates the evidence. Withhold unverified class tokens in release configurations. If development testing depends on the current advertisement, record that mode with the test run.

| Class | Requirement and minimum OPTIONS values | Decision at this revision |
| --- | --- | --- |
| [1](https://www.rfc-editor.org/rfc/rfc4918.html#section-18.1) | HTTP/1.1 and every applicable mandatory WebDAV requirement. Include `1`. | Blocked by request bodies, XML encodings, validators, error reporting and authentication below. |
| [2](https://www.rfc-editor.org/rfc/rfc4918.html#section-18.2) | Class 1 plus locking, discovery, supported lock types and lock headers. Include `1, 2`. | Blocked by class 1, conditional processing and recursive lock errors. Resolve the timeout wording below. |
| [3](https://www.rfc-editor.org/rfc/rfc4918.html#section-18.3) | Explicitly support the RFC 4918 revisions to RFC 2518. Include `1, 3`, or `1, 2, 3` with class 2. | Never emitted here. Revisit after the applicable requirements pass review, including unmapped locks, refresh, `include` and error semantics. |

## Reproducing the results

Install the [Litmus 0.18 source release](https://notroj.github.io/litmus/litmus-0.18.tar.gz) as a separate test tool. The archive SHA-256 is `efb3a1b91472760f66f2fcb4ca2b58af19c024fb0263ca725f1f1b44182fd8ca`. The [driver](../tests/litmus_matrix.py) checks the executable version. Run from the repository root with `litmus` on PATH.

```sh
make check
make release
python3 tests/litmus_matrix.py ./build/blood-dav --json build/litmus.json
```

The local checks passed 37 Blood tests and 25 Python checks. The release binary SHA-256 was `219967813c4e9b7b562160bed28eecdaff43a9d8bed8ec1aea0d0d14018d10e1`. Each Litmus group starts a fresh writable loopback process with a disposable root. The JSON records the platform, binary digest, suite output, counts and errors. A missing tool, runner error or incomplete group fails the run.

| Litmus 0.18 default group | Memory passed / scheduled | Disk passed / scheduled | Failed | Skipped | Unrun | Warnings |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| basic | 16 / 16 | 16 / 16 | 0 | 0 | 0 | 0 |
| copymove | 13 / 13 | 13 / 13 | 0 | 0 | 0 | 0 |
| props | 33 / 33 | 33 / 33 | 0 | 0 | 0 | 0 |
| locks | 40 / 40 | 40 / 40 | 0 | 0 | 0 | 0 |
| http | 4 / 4 | 4 / 4 | 0 | 0 | 0 | 0 |
| **Total** | **106 / 106** | **106 / 106** | **0** | **0** | **0** | **0** |

Counts include setup, repeated cases and cleanup. The last four columns combine both runs. The five groups are the complete default Litmus selection. Additional programs for large files, protected subtrees and lock stress were outside this run. A globally read-only fixture cannot exercise the protected-subtree program's writable setup. No authenticated, TLS or third-party client result is implied.

## Section traceability

Section numbers refer to [RFC 4918](https://www.rfc-editor.org/rfc/rfc4918.html). Test names identify concrete evidence. **Observed** identifies additional manual checks against the above build, outside the automated counts. Gaps include both observed mismatches and work still needed to establish coverage.

### Resources, properties and HTTP

| Sections | Implementation and evidence | Remaining checks and gaps |
| --- | --- | --- |
| [4](https://www.rfc-editor.org/rfc/rfc4918.html#section-4), 14, 17 | [XML](../xml.blood) and [properties](../properties.blood) preserve expanded names, mixed content, inherited language and nested markup. [Blood tests](../properties_tests.blood) and Litmus `prophighunicode`, `propvalnspace`, `propmanyns`. | Check unknown extensions inside recognized elements and duplicate expanded attributes. |
| [5](https://www.rfc-editor.org/rfc/rfc4918.html#section-5), 8.3 | [Paths](../paths.blood) encode href segments and check local authority. [Storage tests](../storage_tests.blood) cover both trees. [File tests](../tests/files.py) exercise escaped names, missing parents and hierarchy changes. | Check aliases on case-insensitive volumes and collection URLs without a trailing slash. |
| [8.1–8.5](https://www.rfc-editor.org/rfc/rfc4918.html#section-8.1), 19 | Authorization precedes conditional checks in the handler. [Transport](../tests/transport.py) covers framing, reuse and Continue. Litmus `mkcol_with_body`, `propfind_invalid`, `expect100`. | **Observed** OPTIONS with content returned 200 instead of 415, UTF-16 PROPFIND returned 400 and Date was absent. Reject bodies a method ignores and verify both XML byte orders [#48](https://github.com/blood-labs/blood-dav/issues/48). |
| [8.6–8.8](https://www.rfc-editor.org/rfc/rfc4918.html#section-8.6), 12 | [Conditions](../conditions.blood) and [file tests](../tests/files.py) cover cache replies, ranges, one winner per revision and a slow writer. [Storage tests](../storage_tests.blood) exercise content-based tags after same-size edits. | **Observed** MOVE of an older file over a newer one moved the destination Last-Modified backwards on both backends. Check COPY and reuse after DELETE too. Preserve validators per URL across replacements. |
| [9.1](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.1), 10.2, 13, 14 | `discover` handles depths 0, 1 and infinity. [PROPFIND tests](../properties_tests.blood) cover propname, named and missing properties. [Loopback](../tests/loopback.py) parses 207 and collection type. | Exercise allprop with include, multi-level traversal with omitted depth and listing failures. [Disk listing](../storage.blood) can turn a failed directory read into an empty result. |
| [9.2](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.2), 11, 16 | [HTTP property tests](../tests/prop_client.py) verify 403 and 424 rollback, content and ETag preservation, restarts and failed publication. [Journal tests](../properties_tx_tests.blood) verify [recovery](property-recovery.md) after tree changes. | Test constraints under limited disk space and per-property error reporting when persistence fails. |
| [9.3–9.5](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.3), 9.7 | Litmus basic exercises MKCOL conflicts, missing parents, PUT, GET and binary equality. [File tests](../tests/files.py) cover HEAD and ranges. Collections have no GET representation and POST is unsupported. | Verify resource-specific Allow on every 405. Review PUT representation metadata alongside §15. |
| [9.6](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.6), 9.8–9.9, 10.3, 10.6, 13 | Litmus `delete_coll`, `copy_shallow`, `copy_overwrite`, `move_coll`. [Storage tests](../storage_tests.blood) and [property tests](../tests/prop_client.py) check tree changes and metadata. | [#44](https://github.com/blood-labs/blood-dav/issues/44) covers failure isolation. Return 207 with the child URL and error for COPY and MOVE member failures. DELETE must preserve ancestors of an undeleted child and may use 207. Check per-member conditions. |
| [15.1–15.7](https://www.rfc-editor.org/rfc/rfc4918.html#section-15.1), 15.9 | [Live properties](../properties.blood) cover displayname, resourcetype, file length, type, ETag and modification date. Litmus `propgetlastmod` and [HTTP tests](../tests/prop_client.py). | **Observed** disk mtime zero yielded a GET Last-Modified but no getlastmodified. Creation dates are unavailable. The displayname fallback follows the path. Content-Language is absent on GET. |

### Locking, conditions and deployment

| Sections | Implementation and evidence | Remaining checks and gaps |
| --- | --- | --- |
| [6](https://www.rfc-editor.org/rfc/rfc4918.html#section-6), 7.1–7.4, 15.8, 15.10 | [Locks](../locks.blood) implement shared and exclusive writes, UUID tokens, depth, owner XML and expiry. [HTTP tests](../tests/locks.py) check parent membership, descendants and shared writers. Litmus `discover`, `double_sharedlock`, `unmapped_lock`. | Test several authenticated principals independently of possession of tokens. Locks are process-local. Check supportedlock on read-only resources. |
| [7.5–7.7](https://www.rfc-editor.org/rfc/rfc4918.html#section-7.5), 10.4 | [HTTP tests](../tests/locks.py) combine tokens with ETags. Litmus `cond_put_with_not`, `complex_cond_put`, `fail_complex_cond_put`. | **Observed** a false tagged group followed by a true group returned 412. Evaluate alternatives across groups. Count submitted tokens independently of whether a condition succeeds or is negated [#46](https://github.com/blood-labs/blood-dav/issues/46). |
| [9.10–9.11](https://www.rfc-editor.org/rfc/rfc4918.html#section-9.10), 10.5, 10.7 | Litmus `refresh`, `indirect_refresh`, `unlock` and [HTTP tests](../tests/locks.py) exercise new locks, refresh and token-specific release. The server reads Timeout and emits the granted interval in XML. | **Observed** an exclusive infinity LOCK blocked by a locked child returned bare 423. §9.10.3 requires 207 identifying a blocker. §18.2 names a Time-Out response header while §10.7 defines a Timeout request header. Document the interpretation before a class 2 claim. |
| [10.1](https://www.rfc-editor.org/rfc/rfc4918.html#section-10.1), 18 | [Loopback](../tests/loopback.py) and Litmus `options` exercise writable discovery. | Verify each supported mode, including authentication errors, against the class decisions above. |
| [11–13](https://www.rfc-editor.org/rfc/rfc4918.html#section-11), 16 | The handler and [server](../server.blood) support status responses including 412, 423 and 507. Property tests check 207 propstat grouping and protected-property errors. | Add resource-level multistatus tests, DAV error elements for lock failures and coverage for URI length errors. |
| [20.1](https://www.rfc-editor.org/rfc/rfc4918.html#section-20.1) | [Read-only access test](../tests/files.py) checks anonymous 401, authorized PROPFIND and denied PUT against an optional single Basic account on loopback. | [#47](https://github.com/blood-labs/blood-dav/issues/47) blocks release. The RFC requires Digest support and a secure connection for Basic use and challenges. The reviewed HTTP listener lacks both capabilities. |
| [20.2–20.8](https://www.rfc-editor.org/rfc/rfc4918.html#section-20.2) | [Parser](../xml.blood) rejects DTDs and unresolved entities. The handler bounds traversal and the [transport tests](../tests/transport.py) cover interrupted uploads and shutdown. | Review deployment limits, lock and property visibility, untrusted content handling and confidential transport under [#25](https://github.com/blood-labs/blood-dav/issues/25). |

Before upgrading any claim, add regression cases for the observed mismatches, rerun both backends and record the exact build and configuration. A section with passing examples still needs review of its other applicable requirements.
