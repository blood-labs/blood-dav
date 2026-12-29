# Request logging

Run `blood-dav --log` to send one line per completed HTTP response to standard error. Standard output still contains just the startup URL. Logging is off by default. Without the flag the server skips the timer and log formatting.

```sh
./build/blood-dav --memory --port 0 --log 2>requests.log
```

An example session might produce the following lines.

```text
201 PUT /work%20notes 412us
207 PROPFIND / 160us
412 PUT /work%20notes 98us
```

The columns are HTTP status, method, encoded path and elapsed microseconds. The clock starts when request bytes are available and ends after the server writes the response, including streamed data. Idle time between requests, intermediate responses, TLS setup and the log write are excluded. An interrupted connection without a completed response may have no entry.

The server omits the host, query, headers and body. Unparsed requests use dashes. Methods longer than 32 bytes and paths longer than 400 bytes use placeholders. **Paths can contain sensitive filenames.** Keep logs outside the served folder and limit who can read them. Logging is synchronous, so drain standard error when capturing it in a test process.
