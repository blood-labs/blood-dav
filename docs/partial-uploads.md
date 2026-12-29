# Resume a file upload

A writable file accepts an [HTTP PATCH](https://www.rfc-editor.org/rfc/rfc5789.html) that appends bytes to a **previously committed prefix**. Send a regular PUT to create that prefix. An interrupted PUT or PATCH leaves the last committed version in place. Resume from its size, even if the client sent more bytes before the connection broke.

## Try it with curl

Start a disposable server with `./build/blood-dav --memory --port 0`. Set `dav` to the printed URL, including its trailing slash. In a second terminal run the following commands.

```sh
file="${dav}example.txt"
printf 'hello' | curl -fsS -T - "$file"
headers=$(curl -fsSI "$file" | tr -d '\r')
size=$(printf '%s\n' "$headers" | awk 'tolower($1)=="content-length:" {print $2}')
tag=$(printf '%s\n' "$headers" | awk 'tolower($1)=="etag:" {print $2}')
curl -fsSi -X PATCH "$file" \
  -H 'Content-Type: application/x-sabredav-partialupdate' \
  -H "X-Update-Range: bytes=${size}-" \
  -H "If-Match: ${tag}" \
  --data-binary ' world'
curl -fsS "$file"
```

Expect **204 No Content** with the new ETag, then `hello world`. Reusing the original tag fails with **412**. Use a strong ETag from a known version and verify the prefix belongs to your upload. After an uncertain result, check the current version before retrying.

## Wire format

The server implements the append subset of [SabreDAV partial updates](https://sabre.io/dav/http-patch/). The offset form also matches [dufs 0.49.0 at end of file](https://github.com/sigoden/dufs/blob/v0.49.0/src/server.rs#L3153-L3188). It does not advertise full SabreDAV support. A writable file's OPTIONS response includes PATCH in Allow and the media type in Accept-Patch.

- Set `Content-Type: application/x-sabredav-partialupdate`. Send a nonempty suffix with Content-Length or HTTP/1.1 chunked framing.
- Set `X-Update-Range: bytes=N-` with the exact current length in bytes, or `X-Update-Range: append` to use the current end. Blind retries with `append` can duplicate data. Use If-Match with either form.
- The target must already exist. The server rejects gaps, in-place edits, explicit end positions and multiple ranges. A regular PUT still replaces the whole file. It rejects Content-Range. Use Range on GET for partial downloads.
- The usual authentication, read-only, WebDAV lock, If and HTTP validator checks apply. Existing media type, language and custom properties survive the append.

| Status | Meaning |
| --- | --- |
| 400 | Invalid range syntax, unsupported range form or empty suffix |
| 404 / 405 | Missing file or target is a directory |
| 409 | Wrong offset or the file changed while the body was arriving |
| 411 | Neither Content-Length nor chunked framing |
| 412 | A supplied precondition failed |
| 413 | Combined file exceeds 16 MiB in memory or 8 GiB on disk |
| 415 | Unsupported patch media type or content encoding |
| 423 | A required lock token is absent |

Only the suffix crosses the network. For atomic publication the disk store copies the existing bytes into a private staging file in 64 KiB blocks, streams the suffix into that file, verifies the original version and publishes with a rename. The stage requires space for the **entire result**. Repeated small appends copy the prefix each time. Prefer larger chunks and use a single PUT for new files when possible.

Run `python3 tests/partial_uploads.py build/blood-dav` for both stores, including interrupted bodies, competing edits, lock changes, byte limits and metadata.
