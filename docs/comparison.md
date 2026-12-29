# Choosing a WebDAV server

The [feature table](../README.md#webdav-feature-comparison) compares what you can enable in the releases below. It includes optional modules shipped by each project. It excludes third-party modules, custom code, external storage mounts and reverse proxies. **Helper** marks one case where the server provides an integration but you must supply a separate program.

A check means the feature is available in at least one supported configuration. A cross means we found no built-in implementation in that version. The [compatibility tests](#measured-behavior) cover a smaller set of features with specific settings.

## What the rows mean

| Feature | What you can do |
| --- | --- |
| Browser file list | Open a folder URL and see an HTML page with file links. |
| Web upload form | Upload through controls on a page the server provides. A separate web app that uses CORS is outside this row. |
| Folder ZIPs | Download a whole folder as one ZIP archive. |
| LAN access | Connect from another machine on the local network. |
| Folder permissions | Give different users access to different folders or shares on one server. |
| Partial uploads | Send just part of a file at an offset. The client and server must agree on the mechanism. |
| S3 storage | Serve an Amazon S3 bucket directly as a WebDAV share. |
| In-memory files | Store file contents in the server process without a RAM disk. Caches and metadata stores alone do not qualify. |
| File locking | Prevent a second writer from changing a file while another client holds an exclusive WebDAV lock. |
| Locks on disk | Keep WebDAV lock records in a file-backed database. Expiration and restart behavior can vary. |
| Custom properties | Save an arbitrary client-defined WebDAV property on a file and read it back. |
| Request logs | Record the method and path of requests. Some servers require verbose or debug logging. |

## Versions and sources

### blood-dav

[**v0.1.0**](https://github.com/blood-labs/blood-dav/releases/tag/v0.1.0) serves a local directory or a disposable store in memory. All accounts share one root with the same permissions. It has [file locking and custom properties](conformance.md), but locks expire on restart. It [rejects partial uploads](https://github.com/blood-labs/blood-dav/blob/v0.1.0/tests/files.py#L93). It has no built-in web interface, S3 backend or request log.

The [source build](../CONTRIBUTING.md#build-from-source) adds [private IPv4 access](authentication.md#choose-a-listener) with authentication and experimental TLS, plus [CORS](authentication.md#browser-access-with-cors). Neither option changes the single shared root.

### rclone

[**1.76.1**](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/commands/rclone_serve_webdav.md) can serve [S3](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/s3.md), [memory](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/memory.md) and many other backends over WebDAV. Its [browser page](https://github.com/rclone/rclone/blob/v1.76.1/lib/http/templates/index.html#L216-L268) offers directory listings and ZIP downloads. To select a root per user, [`--auth-proxy`](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/commands/rclone_serve_webdav.md#L778-L806) runs an external program.

The server uses [in-memory locks](https://github.com/rclone/rclone/blob/v1.76.1/cmd/serve/webdav/webdav.go#L310-L316), [request logging](https://github.com/rclone/rclone/blob/v1.76.1/cmd/serve/webdav/webdav.go#L572-L576) and [whole-file uploads](https://github.com/golang/net/blob/v0.62.0/webdav/webdav.go#L273-L294). Its [property handler](https://github.com/rclone/rclone/blob/v1.76.1/cmd/serve/webdav/webdav.go#L689-L746) can update modification time but does not save arbitrary properties.

### nginx

[**1.31.11**](https://github.com/nginx/nginx/tree/release-1.31.11) with the [official DAV module](https://nginx.org/en/docs/http/ngx_http_dav_module.html) supports a subset of WebDAV. It can provide [HTML indexes](https://nginx.org/en/docs/http/ngx_http_autoindex_module.html), [password files per location](https://nginx.org/en/docs/http/ngx_http_auth_basic_module.html#auth_basic_user_file) and [access logs](https://nginx.org/en/docs/http/ngx_http_log_module.html). It [rejects partial uploads](https://github.com/nginx/nginx/blob/release-1.31.11/src/http/modules/ngx_http_dav_module.c#L167-L171). WebDAV directory discovery and locking require an extension such as [nginx-dav-ext](https://github.com/arut/nginx-dav-ext-module), which is outside this comparison.

### dufs

[**0.49.0**](https://github.com/sigoden/dufs/blob/v0.49.0/README.md#L11-L22) includes a web file manager with drag-and-drop uploads, search and ZIP downloads. It also supports [path rules per user](https://github.com/sigoden/dufs/blob/v0.49.0/README.md#L230-L251) and [configurable logs](https://github.com/sigoden/dufs/blob/v0.49.0/README.md#L328-L355). Clients can [resume uploads with `PATCH`](https://github.com/sigoden/dufs/blob/v0.49.0/src/server.rs#L547-L590). The server rejects partial `PUT` requests. The [lock handler](https://github.com/sigoden/dufs/blob/v0.49.0/src/server.rs#L684-L697) issues a token, but the server allowed a second writer in our test.

### hacdias/webdav

[**6.0.2**](https://github.com/hacdias/webdav/blob/v6.0.2/README.md) supports [separate user directories and path rules](https://github.com/hacdias/webdav/blob/v6.0.2/README.md#L252-L280), [optional HTML listings](https://github.com/hacdias/webdav/blob/v6.0.2/README.md#L225-L241) and [partial updates](https://github.com/hacdias/webdav/blob/v6.0.2/README.md#L74-L85) using either the SabreDAV extension or ranged uploads. It [keeps locks in memory and logs requests at debug level](https://github.com/hacdias/webdav/blob/v6.0.2/internal/lib/handler.go#L43-L48).

### Apache HTTP Server

[**2.4.67**](https://github.com/apache/httpd/tree/2.4.67) with [mod_dav](https://httpd.apache.org/docs/2.4/mod/mod_dav.html) and [mod_dav_fs](https://httpd.apache.org/docs/2.4/mod/mod_dav_fs.html) stores properties and locks on disk and handles [partial uploads](https://github.com/apache/httpd/blob/2.4.67/modules/dav/main/mod_dav.c#L1051-L1094). Other bundled modules provide [directory indexes](https://httpd.apache.org/docs/2.4/mod/mod_autoindex.html), [per-directory user rules](https://httpd.apache.org/docs/2.4/mod/mod_authz_user.html) and [request logs](https://httpd.apache.org/docs/2.4/mod/mod_log_config.html).

### WsgiDAV

[**4.4.1**](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml) supports [per-share users](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L185-L199), a [directory browser with Office links](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L342-L375) and [request logs](https://github.com/mar10/wsgidav/blob/v4.4.1/wsgidav/wsgidav_app.py#L547-L596). Its optional [property manager](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L255-L266) and [lock store](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L289-L303) can use memory or disk. The [filesystem provider](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L117-L145) stores file contents on disk. The server [rejects partial uploads](https://github.com/mar10/wsgidav/blob/v4.4.1/wsgidav/request_server.py#L758-L763).

## Documented deployment options

For a web app hosted on a different origin, check CORS settings separately from the built-in file browser. Even a different port on the same machine counts as a different origin.

- [blood-dav source](authentication.md#browser-access-with-cors), [hacdias/webdav](https://github.com/hacdias/webdav/blob/v6.0.2/README.md#L181-L223) and [WsgiDAV](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L221-L247) support lists of allowed origins and credentialed requests.
- [rclone](https://github.com/rclone/rclone/blob/v1.76.1/lib/http/middleware.go#L203-L221) accepts one origin. [dufs](https://github.com/sigoden/dufs/blob/v0.49.0/src/server.rs#L2835-L2854) offers a wildcard without credential support.
- [Apache](https://httpd.apache.org/docs/2.4/mod/mod_headers.html) and [nginx](https://nginx.org/en/docs/http/ngx_http_headers_module.html) can set response headers. We have not verified a complete WebDAV preflight configuration for either.

## Measured behavior

The [M4 comparison](../benchmarks/parity/README.md#capability-matrix) ran 19 trials per server with anonymous HTTP and fresh writable folders on disk. All seven transferred files, served byte ranges and respected overwrite protection during copy and move. Blood-dav and Apache matched all 19 expectations. WsgiDAV ran with property storage disabled, so the custom property check failed even though the project offers that feature.

The [M4 results](../benchmarks/parity/m4-3299ba8.jsonl) used blood-dav at `3299ba8`. Both [that build](../benchmarks/parity/m1-3299ba8.jsonl) and [v0.1.0](../benchmarks/parity/m1-v0.1.0.jsonl) passed all 19 trials on an M1 Pro. The [test client](../benchmarks/parity/check.py) and [server settings](../benchmarks/m4/servers.py) show the exact scope. The [hosted Linux benchmark](../benchmarks/hosted/README.md) used different versions of Apache and rclone.

These checks cover selected behaviors. A [WebDAV compliance class](https://www.rfc-editor.org/rfc/rfc4918.html#section-18) requires meeting all applicable requirements for each resource.

## Column order

After blood-dav, the README lists projects by GitHub stars on 2026-12-29. The [GitHub API](https://docs.github.com/en/rest/repos/repos#get-a-repository) reported 62,038 for rclone, 34,746 for nginx, 11,392 for dufs, 6,073 for hacdias/webdav, 4,057 for Apache httpd and 1,262 for WsgiDAV.

Stars measure interest in the whole project. WebDAV usage may differ. [Apache httpd](https://httpd.apache.org/dev/devnotes.html) and [nginx](https://blog.nginx.org/blog/nginx-open-source-moves-to-github) both began development outside GitHub.
