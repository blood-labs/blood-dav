# Choosing a WebDAV server

**For a local test**, `blood-dav --memory --port 0` starts an empty server on a free port. The process prints its URL and discards the files on exit. To test persistence, give it a dedicated folder instead. Both modes support [conditional writes, properties and locks](conformance.md).

**For a shared service**, blood-dav has limits. It listens only on the local machine, gives all accounts the same access to one root and has no browser file manager. Its [TLS implementation](authentication.md) is experimental. Use disposable data.

## Documented deployment options

The links describe each server's configuration options. Features such as TLS, browser uploads and access rules may need extra modules or explicit settings.

| Server | Storage | Listener and HTTPS | Access rules | Useful features |
| --- | --- | --- | --- | --- |
| **🩸 [blood-dav](../README.md)** | Folder or memory | Loopback only, experimental TLS 1.3 | Read-only or writable for all accounts | One native binary, automatic port selection |
| [Apache 2.4.67](https://httpd.apache.org/docs/2.4/mod/mod_dav.html) | Filesystem via `mod_dav_fs` | [Configurable addresses](https://httpd.apache.org/docs/2.4/bind.html), [`mod_ssl`](https://httpd.apache.org/docs/2.4/mod/mod_ssl.html) | Rules by directory, method and user | [Lock database](https://httpd.apache.org/docs/2.4/mod/mod_dav_fs.html) and integration with an existing site |
| [dufs 0.49.0](https://github.com/sigoden/dufs/blob/v0.49.0/README.md) | Folder or file | IP or Unix socket, optional TLS | Per-user path rules within enabled operations | Browser uploads, search and ZIP downloads |
| [hacdias/webdav 6.0.2](https://github.com/hacdias/webdav/blob/v6.0.2/README.md) | One or more folders per user | Configurable address, optional TLS | Create, read, update and delete by user and path | Optional HTML listings and partial uploads |
| [nginx 1.31.11](https://nginx.org/en/docs/http/ngx_http_dav_module.html) | Filesystem via optional DAV module | [IP or Unix socket](https://nginx.org/en/docs/http/ngx_http_core_module.html#listen), [SSL module](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) | [Basic auth](https://nginx.org/en/docs/http/ngx_http_auth_basic_module.html) and method restrictions | Stock DAV module handles PUT, DELETE, MKCOL, COPY and MOVE |
| [rclone 1.76.1](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/commands/rclone_serve_webdav.md) | Local, [memory](https://github.com/rclone/rclone/blob/v1.76.1/docs/content/memory.md) or cloud storage | IP or Unix socket, optional TLS | Password file or client certificates | Serve a cloud remote with `serve webdav` |
| [WsgiDAV 4.4.1](https://github.com/mar10/wsgidav/blob/v4.4.1/sample_wsgidav.yaml) | Folders or custom providers | Configurable host, TLS via the WSGI server | User mappings and read-only settings per share | Directory browser and [Python middleware](https://github.com/mar10/wsgidav/blob/v4.4.1/README.md) |

## Measured behavior

The [method matrix](../benchmarks/parity/README.md) records what the tested configurations actually did. The separate [M4 disk benchmark](../benchmarks/m4/6a0db19/README.md#correctness) checked directory listings and conditional writes. Blood-dav, Apache, dufs and hacdias/webdav each passed all 80 checks in that run. The [hosted Linux benchmark](../benchmarks/hosted/README.md) used different versions of Apache and rclone.
