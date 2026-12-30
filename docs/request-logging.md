# Request logging

Request logging is off by default. Choose either `--log` or `--log-compact` once. Both write one line per completed HTTP response to standard error, in request order within each connection. Standard output contains only the startup URL. Intermediate responses such as `100 Continue` have no entry. An interrupted transfer may have no entry.

## Method and status only

Use `--log-compact` in the [source build](../CONTRIBUTING.md#build-from-source) to check outcomes without recording filenames. The v0.2.0 download supports only the full `--log` format.

```sh
./build/blood-dav --memory --port 0 --log-compact 2>requests.log
```

A create, a rejected duplicate, an update and a rejected stale write produce these four lines.

```text
PUT 201
PUT 412
PUT 204
PUT 412
```

Each line contains the method, one space and the final HTTP status. The compact logger skips the timer and path formatting. It omits paths, queries, headers, credentials and bodies.

## Request details

Use `--log` to include the encoded path and timing.

```sh
./build/blood-dav --memory --port 0 --log 2>requests.log
```

An example session might produce the following lines.

```text
201 PUT /work%20notes 412us
207 PROPFIND / 160us
412 PUT /work%20notes 98us
```

The columns are HTTP status, method, encoded path and elapsed microseconds. The clock starts when request bytes are available and ends after the server writes the response, including streamed data. Idle time between requests, TLS setup and the log write are excluded.

The detailed logger omits the host, query, headers and body. It uses `[long-path]` for paths longer than 400 bytes. **Paths can contain sensitive filenames.** Keep logs outside the served folder and limit who can read them.

Both formats use `-` for unparsed fields and methods longer than 32 bytes. Logging is synchronous, so drain standard error when capturing it in a test process.
