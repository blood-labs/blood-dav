# Choosing a WebDAV server

The [client tests](../benchmarks/parity/README.md#capability-matrix) show what worked on seven servers with disk storage. The [deployment options](#documented-deployment-options) include features that were disabled during testing.

## What we tested

| Client capability | What the test checked |
| --- | --- |
| File transfers | Create a folder, upload and retrieve identical binary data, then delete the file and folder. |
| Folder listings | Discover the folder and its child through WebDAV, including their names in the XML response. An HTML directory page alone cannot do this. |
| Copy and move | Verify the source and destination after copying and moving a file, then repeat with overwrite disabled. |
| Byte ranges | Download just the requested part of a file and check the returned bytes and range. |
| Custom properties | Save client-defined metadata and read back the same value. WsgiDAV offers this option but had it disabled in the test. |
| Exclusive locks | Acquire and refresh an exclusive write lock, block a competing writer and restore write access on release. [Shared locks](../benchmarks/parity/README.md#capability-matrix) have separate results. |
| Conflict detection | Reject a duplicate create and five stale saves while preserving the current file. |

[WebDAV](https://www.rfc-editor.org/rfc/rfc4918.html#section-9) defines collection management, properties and locking. [Class 2](https://www.rfc-editor.org/rfc/rfc4918.html#section-18.2) adds locking to the base requirements. [Conditional writes](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1) and [byte ranges](https://www.rfc-editor.org/rfc/rfc9110.html#section-14) come from HTTP.

## Measured behavior

The [M4 comparison](../benchmarks/parity/README.md#capability-matrix) used anonymous HTTP, writable disk folders and one fresh server per trial. All seven returned an ETag without the weak `W/` prefix, allowing a reread after 1.15 seconds for an initially weak tag. The test then checked whether the tag actually protected a save. A client saved new bytes of the same size, then tried to save again using the old ETag. We required rejection and unchanged bytes over HTTP and on disk.

- **blood-dav, dufs, hacdias/webdav and Apache** rejected duplicate creation and all five stale saves.
- **WsgiDAV** rejected duplicate creation but reused the old tag in the five immediate edits. In a separate preliminary check it rejected a stale save when the tag changed.
- **nginx and rclone** allowed both kinds of overwrite. Rclone changed the ETag but still accepted the stale write.

The [M4 results](../benchmarks/parity/m4-3299ba8.jsonl) used blood-dav at `3299ba8`. [That build](../benchmarks/parity/m1-3299ba8.jsonl), [v0.1.0](../benchmarks/parity/m1-v0.1.0.jsonl), [v0.2.0](../benchmarks/parity/m1-v0.2.0.jsonl), [v0.3.0](../benchmarks/parity/m1-v0.3.0.jsonl), [v0.5.0](../benchmarks/parity/m1-v0.5.0.jsonl), [v0.6.0](../benchmarks/parity/m1-v0.6.0.jsonl) and [v0.7.0](../benchmarks/parity/m1-v0.7.0.jsonl) each passed all 19 trials on an M1 Pro. See the [test client](../benchmarks/parity/check.py) and [server settings](../benchmarks/m4/servers.py). The [hosted Linux benchmark](../benchmarks/hosted/README.md) used different versions of Apache and rclone.

For larger transfers, see the separate [4 MiB runs](../benchmarks/m4/6a0db19/README.md). Blood-dav limits files to 16 MiB in memory and 8 GiB on disk, including [resumed uploads](partial-uploads.md). See also [client workflows](clients.md) and the [standards review](conformance.md).

## Documented deployment options

This comparison covers the [releases listed below](#versions-and-sources), including optional bundled modules. It excludes third-party DAV extensions and external reverse proxies.

- **Password login and HTTPS** mean a server can use password authentication and can offer an HTTPS endpoint. Supported challenges, TLS implementations and client behavior differ. In particular, [Swift URLSession](clients.md#swift-and-authentication) used Basic over trusted HTTPS and did not negotiate blood-dav’s Digest-only HTTP challenge.
- **Read-only DAV** means a client can list a folder through WebDAV and download files with writes disabled. Stock nginx can serve read-only HTTP downloads but lacks DAV directory discovery.
- **LAN access** means listening on a non-loopback interface. **Per-user folders** means different accounts can access different directories or shares. This does not imply support for client-managed [WebDAV ACLs](https://www.rfc-editor.org/rfc/rfc3744.html).
- **Browser CORS** means a built-in setting for cross-origin web apps. The [available settings](#cors-settings) differ, especially for requests with credentials.
- **Persistent locks** survive a server restart through disk storage. Apache uses a [lock database](https://httpd.apache.org/docs/2.4/mod/mod_dav_fs.html#davlockdb). WsgiDAV offers [optional persistent storage](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L289-L303). The client trials tested live locks within one server session.
- A **browser upload form** lets users select and upload a local file from the built-in folder page. [Dufs includes a file picker](https://github.com/sigoden/dufs/blob/v0.49.0/assets/index.html#L41-L50). Uploads from external WebDAV clients, custom pages or separate web apps do not count.

### CORS settings

- [blood-dav](authentication.md#browser-access-with-cors), [hacdias/webdav](https://github.com/hacdias/webdav/blob/v6.0.2/README.md#L181-L223) and [WsgiDAV](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L221-L247) support lists of allowed origins and credentialed requests.
- [rclone](https://github.com/rclone/rclone/blob/v1.76.1/lib/http/middleware.go#L203-L221) accepts one origin. [dufs](https://github.com/sigoden/dufs/blob/v0.49.0/src/server.rs#L2835-L2854) offers a wildcard without credential support.
- [Apache](https://httpd.apache.org/docs/2.4/mod/mod_headers.html) and [nginx](https://nginx.org/en/docs/http/ngx_http_headers_module.html) can set response headers. We have not verified a complete WebDAV preflight configuration for either.

## Versions and sources

### blood-dav

[**v0.7.0**](https://github.com/blood-labs/blood-dav/releases/tag/v0.7.0) serves a disk folder or an in-memory store. Local access is the default. **Private** means one assigned [private or shared IPv4 address](authentication.md#choose-a-listener), with authentication and experimental HTTPS required. Accounts share one root by default or can each have [a dedicated folder](user-roots.md) with read-only or read/write access. There are no per-file ACLs.

Both stores support [incremental collection sync](clients.md#sync-a-collection), [compact property responses](clients.md#compact-responses) and [creation dates](clients.md#creation-dates). Sync tokens expire when the server restarts.

The [HTML file list](clients.md#browse-a-folder) supports browsing and downloading. Add `--upload` for a [browser upload form](clients.md#upload-from-the-browser) that creates new files in writable folders. A compatible DAV client can [resume from a committed prefix](partial-uploads.md) but cannot overwrite arbitrary ranges.

Locks end on restart by default. With [`--persist-locks`](persistent-locks.md), the same disk root retains unexpired locks. [Request logs](request-logging.md) and [CORS](authentication.md#browser-access-with-cors) are opt-in.

### rclone

[**1.76.1**](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/commands/rclone_serve_webdav.md) can serve [S3](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/s3.md), [memory](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/memory.md) and many other backends over WebDAV. Its [browser page](https://github.com/rclone/rclone/blob/v1.76.1/lib/http/templates/index.html#L216-L268) offers directory listings and ZIP downloads. To select a root per user, [`--auth-proxy`](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/commands/rclone_serve_webdav.md#L778-L806) runs an external program.

The [server options](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/commands/rclone_serve_webdav.md#L924-L958) include a listening address, TLS, authentication and [read-only mode](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/commands/rclone_serve_webdav.md#L587-L592). It uses [in-memory locks](https://github.com/rclone/rclone/blob/v1.76.1/cmd/serve/webdav/webdav.go#L310-L316), [request logging](https://github.com/rclone/rclone/blob/v1.76.1/cmd/serve/webdav/webdav.go#L572-L576) and [whole-file uploads](https://github.com/golang/net/blob/v0.62.0/webdav/webdav.go#L273-L294). Its [property handler](https://github.com/rclone/rclone/blob/v1.76.1/cmd/serve/webdav/webdav.go#L689-L746) can update modification time but does not save arbitrary properties.

### nginx

[**1.31.11**](https://github.com/nginx/nginx/tree/release-1.31.11) with the [official DAV module](https://nginx.org/en/docs/http/ngx_http_dav_module.html) supports a subset of WebDAV. It can provide [HTTPS](https://nginx.org/en/docs/http/ngx_http_ssl_module.html), [HTML indexes](https://nginx.org/en/docs/http/ngx_http_autoindex_module.html), [password files per location](https://nginx.org/en/docs/http/ngx_http_auth_basic_module.html#auth_basic_user_file) and [access logs](https://nginx.org/en/docs/http/ngx_http_log_module.html). It [rejects partial uploads](https://github.com/nginx/nginx/blob/release-1.31.11/src/http/modules/ngx_http_dav_module.c#L167-L171). WebDAV directory discovery and locking require an extension such as [nginx-dav-ext](https://github.com/arut/nginx-dav-ext-module), which is outside this comparison.

### dufs

[**0.49.0**](https://github.com/sigoden/dufs/blob/v0.49.0/README.md#L11-L22) includes a web file manager with drag-and-drop uploads, search and ZIP downloads. It supports [HTTPS](https://github.com/sigoden/dufs/blob/v0.49.0/README.md#L81-L82), [passwords](https://github.com/sigoden/dufs/blob/v0.49.0/README.md#L200-L204), [read-only access by default](https://github.com/sigoden/dufs/blob/v0.49.0/README.md#L89-L96), [path rules per user](https://github.com/sigoden/dufs/blob/v0.49.0/README.md#L230-L251) and [configurable logs](https://github.com/sigoden/dufs/blob/v0.49.0/README.md#L328-L355). Clients can [resume uploads with `PATCH`](https://github.com/sigoden/dufs/blob/v0.49.0/src/server.rs#L547-L590). The server rejects partial `PUT` requests. The [lock handler](https://github.com/sigoden/dufs/blob/v0.49.0/src/server.rs#L684-L697) issues a token, but the server allowed a second writer in our test.

### hacdias/webdav

[**6.0.2**](https://github.com/hacdias/webdav/blob/v6.0.2/README.md) supports [HTTPS](https://github.com/hacdias/webdav/blob/v6.0.2/README.md#L102-L106), [read-only access](https://github.com/hacdias/webdav/blob/v6.0.2/README.md#L145-L159), [passwords, separate user directories and path rules](https://github.com/hacdias/webdav/blob/v6.0.2/README.md#L242-L280), [optional HTML listings](https://github.com/hacdias/webdav/blob/v6.0.2/README.md#L225-L241) and [partial updates](https://github.com/hacdias/webdav/blob/v6.0.2/README.md#L74-L85) using either the SabreDAV extension or ranged uploads. It [keeps locks in memory and logs requests at debug level](https://github.com/hacdias/webdav/blob/v6.0.2/internal/lib/handler.go#L43-L48).

### Apache HTTP Server

[**2.4.67**](https://github.com/apache/httpd/tree/2.4.67) with [mod_dav](https://httpd.apache.org/docs/2.4/mod/mod_dav.html) and [mod_dav_fs](https://httpd.apache.org/docs/2.4/mod/mod_dav_fs.html) stores properties and locks on disk and handles [partial uploads](https://github.com/apache/httpd/blob/2.4.67/modules/dav/main/mod_dav.c#L1051-L1094). Other bundled modules provide [HTTPS](https://httpd.apache.org/docs/2.4/mod/mod_ssl.html), [password login](https://httpd.apache.org/docs/2.4/mod/mod_auth_basic.html), [method restrictions](https://httpd.apache.org/docs/2.4/mod/mod_authz_core.html#reqmethod), [directory indexes](https://httpd.apache.org/docs/2.4/mod/mod_autoindex.html), [per-directory user rules](https://httpd.apache.org/docs/2.4/mod/mod_authz_user.html) and [request logs](https://httpd.apache.org/docs/2.4/mod/mod_log_config.html).

### WsgiDAV

[**4.4.1**](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml) supports [TLS via Cheroot](https://github.com/mar10/wsgidav/blob/v4.4.1/wsgidav/server/server_cli.py#L449-L458), [password authentication](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L162-L169), [per-share users](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L185-L199), a [directory browser with Office links](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L342-L375) and [request logs](https://github.com/mar10/wsgidav/blob/v4.4.1/wsgidav/wsgidav_app.py#L547-L596). Its optional [property manager](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L255-L266) and [lock store](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L289-L303) can use memory or disk. The [filesystem provider](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L117-L145) stores file contents on disk. The server [rejects partial uploads](https://github.com/mar10/wsgidav/blob/v4.4.1/wsgidav/request_server.py#L758-L763).

## Server order

After blood-dav, the [server notes](#versions-and-sources) list projects by GitHub stars on 2026-12-29. The [GitHub API](https://docs.github.com/en/rest/repos/repos#get-a-repository) reported 62,038 for rclone, 34,746 for nginx, 11,392 for dufs, 6,073 for hacdias/webdav, 4,057 for Apache httpd and 1,262 for WsgiDAV.

Stars measure interest in the whole project. WebDAV usage may differ. [Apache httpd](https://httpd.apache.org/dev/devnotes.html) and [nginx](https://blog.nginx.org/blog/nginx-open-source-moves-to-github) both began development outside GitHub.
