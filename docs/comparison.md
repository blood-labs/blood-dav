# Choosing a WebDAV server

**For a local test**, `blood-dav --memory --port 0` starts an empty server on a free port. The process prints its URL and discards the files on exit. To test persistence, give it a dedicated folder instead. Both modes support [conditional writes, properties and locks](conformance.md).

**For another device**, the [source build](../CONTRIBUTING.md#build-from-source) can listen on [one private IPv4 address](authentication.md#choose-a-listener) with HTTPS and authentication. All accounts share one root and the same permissions. TLS is experimental. Use disposable data. The [v0.1.0 release](https://github.com/blood-labs/blood-dav/blob/v0.1.0/server.blood#L164-L178) accepts local connections only.

**For a web app on another origin**, the source build supports [CORS for a list of trusted origins](authentication.md#browser-access-with-cors). Even a different port on the same host counts as a different origin. The v0.1.0 release lacks the [preflight support](https://github.com/blood-labs/blood-dav/issues/101) a browser needs for `PROPFIND` and `PUT`.

## Measured behavior

The [README comparison](../README.md#webdav-feature-comparison) covers selected [WebDAV methods in RFC 4918 §9](https://www.rfc-editor.org/rfc/rfc4918.html#section-9). Establishing a [compliance class (§18)](https://www.rfc-editor.org/rfc/rfc4918.html#section-18) requires checking all applicable requirements for each resource.

The [M4 report](../benchmarks/parity/m4-3299ba8.jsonl) records 19 trials per server. For each trial, the [test client](../benchmarks/parity/check.py) started a fresh server with its own folder and checked the HTTP responses and files on disk. Blood-dav and Apache passed all 19. On an M1 Pro, both [the same blood-dav build](../benchmarks/parity/m1-3299ba8.jsonl) and [the v0.1.0 macOS release](../benchmarks/parity/m1-v0.1.0.jsonl) passed all 19 trials.

- **Files and folders.** One trial covered `MKCOL`, binary `PUT` and `GET`, then `DELETE` for the file and empty folder. Separate `COPY` and `MOVE` trials checked both file paths. The folder listing required `PROPFIND` with `Depth: 1` to identify the folder and its file.
- **Custom properties.** The client set a file property with `PROPPATCH` and requested the same value with `PROPFIND`. Only blood-dav and Apache returned it in these configurations. WsgiDAV ran with [property storage disabled by default](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L255-L266). It also offers in-memory and persistent property managers.
- **Locks.** The client checked that the `Lock-Token` header matched the write lock in the XML. Dufs omitted the scope and type and allowed a write without the token, so the client could not verify that `UNLOCK` restored write access. The stock nginx DAV module returned 405 for `LOCK`, blocking the write, refresh and release checks. The refresh test checked the returned lock without waiting for expiry.

The [full results](../benchmarks/parity/README.md#capability-matrix) include byte ranges, overwrite protection and conditional writes. See the [server settings](../benchmarks/m4/servers.py) to reproduce the configurations. In the separate [M4 disk benchmark](../benchmarks/m4/6a0db19/README.md#correctness), blood-dav, Apache, dufs and hacdias/webdav each passed all 80 listing and conditional write checks. The [hosted Linux benchmark](../benchmarks/hosted/README.md) used different versions of Apache and rclone.

## Column order

After blood-dav, the README lists projects by GitHub stars on 2026-12-29. The [GitHub API](https://docs.github.com/en/rest/repos/repos#get-a-repository) reported 62,036 for rclone, 34,746 for nginx, 11,392 for dufs, 6,073 for hacdias/webdav, 4,057 for Apache httpd and 1,262 for WsgiDAV.

Stars measure interest in the whole project. WebDAV usage may differ. [Apache httpd](https://httpd.apache.org/dev/devnotes.html) and [nginx](https://blog.nginx.org/blog/nginx-open-source-moves-to-github) both began development outside GitHub.

## Documented deployment options

The projects document these options separately from the WebDAV tests. Some require extra modules or explicit settings.

- **Browser requests.** [rclone](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/commands/rclone_serve_webdav.md#L135-L140) accepts an origin with `--allow-origin`. [hacdias/webdav](https://github.com/hacdias/webdav/blob/v6.0.2/README.md#L181-L223) and [WsgiDAV](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml#L221-L247) document origin, method and header lists. [dufs](https://github.com/sigoden/dufs/blob/v0.49.0/README.md#L71) offers a wildcard option.
- **Directory pages.** [Apache](https://httpd.apache.org/docs/2.4/mod/mod_autoindex.html) and [nginx](https://nginx.org/en/docs/http/ngx_http_autoindex_module.html) use separate modules for HTML listings. A WebDAV client lists a folder with `PROPFIND`.

| Server | Storage | Listener and HTTPS | Access rules | Useful features |
| --- | --- | --- | --- | --- |
| **🩸 [blood-dav](../README.md)** | Folder or memory | Loopback by default. [Private IPv4 with TLS and authentication](authentication.md#choose-a-listener) in source | Read-only or writable for all accounts | One native binary, automatic port selection |
| [rclone 1.76.1](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/commands/rclone_serve_webdav.md) | Local, [memory](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/memory.md) or cloud storage | IP or Unix socket, optional TLS | Password file or client certificates | Serve a cloud remote with `serve webdav` |
| [nginx 1.31.11](https://nginx.org/en/docs/http/ngx_http_dav_module.html) | Filesystem via optional DAV module | [IP or Unix socket](https://nginx.org/en/docs/http/ngx_http_core_module.html#listen), [SSL module](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) | [Basic auth](https://nginx.org/en/docs/http/ngx_http_auth_basic_module.html) and method restrictions | Stock DAV module handles PUT, DELETE, MKCOL, COPY and MOVE |
| [dufs 0.49.0](https://github.com/sigoden/dufs/blob/v0.49.0/README.md) | Folder or file | IP or Unix socket, optional TLS | Per-user path rules within enabled operations | Browser uploads, search and ZIP downloads |
| [hacdias/webdav 6.0.2](https://github.com/hacdias/webdav/blob/v6.0.2/README.md) | One or more folders per user | Configurable address, optional TLS | Create, read, update and delete by user and path | Optional HTML listings and partial uploads |
| [Apache 2.4.67](https://httpd.apache.org/docs/2.4/mod/mod_dav.html) | Filesystem via `mod_dav_fs` | [Configurable addresses](https://httpd.apache.org/docs/2.4/bind.html), [`mod_ssl`](https://httpd.apache.org/docs/2.4/mod/mod_ssl.html) | Rules by directory, method and user | [Lock database](https://httpd.apache.org/docs/2.4/mod/mod_dav_fs.html) and integration with an existing site |
| [WsgiDAV 4.4.1](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml) | Folders or custom providers | Configurable host, TLS via the WSGI server | User mappings and read-only settings per share | Directory browser and [Python middleware](https://github.com/mar10/wsgidav/blob/v4.4.1/README.md) |
