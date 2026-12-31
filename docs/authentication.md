# Authentication and transport

blood-dav listens on 127.0.0.1 by default. Use synthetic data and temporary credentials on an isolated development machine or CI worker. No third-party library is required at runtime.

## When to reassess experimental HTTPS

**Upstream TLS.** The [pinned Blood packages](../package.lock) provide TLS 1.3. Blood describes [its implementation](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/tls/README.md) as pre-alpha and unaudited. Blood publishes an [audit guide](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/tls/tls-audit-onboarding.md) but lists no [production milestone](https://github.com/anomalyco/blood/milestones) for TLS.

**Server integration.** blood-dav [loads one server identity at startup](../server/tls.blood) and serves HTTP/1.1. [All 24 HTTPS workflows passed on macOS in v0.6.0](clients.md#what-worked-on-macos). Those results establish compatibility for the clients and settings tested. [Public, proxied and production deployments remain unsupported](../SECURITY.md).

**When to revisit.** Look for updated [upstream guidance](https://github.com/anomalyco/blood/tree/dev/pkg/tls) and an independent review covering the version we would ship. Review blood-dav’s certificate loading, authentication and connection handling separately, then rerun the [HTTPS tests](../tests/tls.py) and client matrix before changing the support policy.

The [32-client benchmark issue](https://github.com/blood-labs/blood-dav/issues/153) involved Digest over plain HTTP. The [fix](https://github.com/blood-labs/blood-dav/pull/166) changed the benchmark driver. Those requests never negotiated TLS.

## Choose a listener

Omit `--bind` to keep the default. The following command explicitly selects loopback and prints the URL with the assigned port.

```sh
./build/blood-dav --memory --bind 127.0.0.1 --port 0
```

`--bind IPV4` accepts one dotted decimal IPv4 address with no leading zeros. The [loopback range](https://www.iana.org/assignments/iana-ipv4-special-registry/iana-ipv4-special-registry.xhtml) (`127.0.0.0/8`) keeps all local modes below. The OS must accept the requested address and port. Wildcards including `0.0.0.0`, public addresses, hostnames, IPv6, CIDR notation and duplicate flags fail at startup. A failed bind never retries on a different address or port.

**Private interface preview.** For a trusted development network, specify one IPv4 address assigned to an active interface. The server accepts [RFC 1918](https://www.rfc-editor.org/rfc/rfc1918.html#section-3) ranges (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`) and [RFC 6598](https://www.rfc-editor.org/rfc/rfc6598.html#section-7) shared space (`100.64.0.0/10`), which [Tailscale also uses](https://tailscale.com/docs/concepts/tailscale-ip-addresses). The prefix alone cannot establish that a connection is from a trusted network. Restrict reachability to the intended peers.

Before binding off loopback, configure **all three** of `BLOOD_DAV_AUTH`, `BLOOD_DAV_TLS_CERT` and `BLOOD_DAV_TLS_KEY` as described below. Use a certificate valid for the address or hostname that clients use. Startup fails if authentication or TLS cannot be initialized. Read-only mode and [CORS](#browser-access-with-cors) leave these requirements in place.

The [policy tests](../server/bind_tests.blood) use synthetic addresses and simulated settings. The [HTTP](../tests/bind.py) and [HTTPS](../tests/tls.py) fixtures open sockets only on loopback. The [isolated Linux guest](../scripts/linux/README.md#toolchain-and-guest) also exercises private and shared addresses assigned to guest loopback. The [isolated Ethernet test](../CONTRIBUTING.md#test-a-private-listener-on-disposable-linux) sends requests between separate Linux network namespaces. These fixtures do not test a real LAN, VPN or another device.

## Choose a local mode

| Configuration | Discovery and authentication |
| --- | --- |
| No environment settings | HTTP, anonymous. All requests share one anonymous identity. |
| `BLOOD_DAV_AUTH` | HTTP Digest with SHA-256. The server refuses Basic and never offers it on HTTP. File contents, paths and DAV metadata remain visible on the wire. |
| `BLOOD_DAV_TLS_CERT` plus `BLOOD_DAV_TLS_KEY` | HTTPS only, TLS 1.3, HTTP/1.1. No client identity is required unless you also set the account variable. |
| Both TLS settings plus `BLOOD_DAV_AUTH` | HTTPS with a Digest challenge followed by a separate Basic challenge. |

Use a disposable account pair in the form `username:password` for `BLOOD_DAV_AUTH`. Set one pair per line for multiple users. A password can contain a colon. Usernames must be unique. Empty or malformed settings fail startup. Accounts share the same root by default. Set [`BLOOD_DAV_USER_ROOTS`](user-roots.md) to assign each account a separate folder and read-only or read/write access. A read-only server rejects writes from every account. There is no WebDAV ACL support, administrative unlock or remote account database. Keep the environment, certificates, private keys and credentials out of logs and the served directory.

For a temporary HTTPS session, supply existing local PEM paths. Use a leaf-first certificate chain and matching unencrypted key. The certificate must cover the host used by the client. Keep the key in a private location outside the root. The listener rejects incomplete settings and invalid pairs before printing a URL. No fallback to plaintext occurs.

```sh
BLOOD_DAV_TLS_CERT=/path/to/loopback-chain.pem \
BLOOD_DAV_TLS_KEY=/path/to/loopback-key.pem \
./build/blood-dav --memory --port 0
```

Have the client trust the test CA explicitly and verify the hostname. The [TLS test](../tests/tls.py) creates its own throwaway certificate for 127.0.0.1 and never changes system trust.

### Generate a loopback certificate on macOS

Apple’s LibreSSL 3.3.6 can encode P-256 with explicit parameters. Blood 0.0.26 expects a named curve. Use `-pkeyopt ec_param_enc:named_curve` when creating the certificate and key. In source builds, the server also handles a second LibreSSL 3.3.6 behavior. Some named-curve PKCS#8 keys omit leading zero bytes from the P-256 field. For this specific unencrypted PEM layout, the server restores the 32-byte width in memory and asks Blood TLS to validate the complete identity again. The key file stays unchanged. Explicit parameters remain unsupported.

This example creates a one-day test identity in a private temporary folder. Run it from the repository root after building.

```sh
(
  set -e
  umask 077
  tls_dir=$(mktemp -d "${TMPDIR:-/tmp}/blood-dav.XXXXXXXX")
  trap 'rm -f "$tls_dir/server.key" "$tls_dir/server.crt"; rmdir "$tls_dir"' EXIT
  /usr/bin/openssl req -x509 -newkey ec -nodes -days 1 \
    -pkeyopt ec_paramgen_curve:prime256v1 -pkeyopt ec_param_enc:named_curve \
    -subj /CN=localhost -addext 'subjectAltName=IP:127.0.0.1,DNS:localhost' \
    -addext 'basicConstraints=critical,CA:FALSE' -addext 'extendedKeyUsage=serverAuth' \
    -keyout "$tls_dir/server.key" -out "$tls_dir/server.crt"
  BLOOD_DAV_TLS_CERT="$tls_dir/server.crt" BLOOD_DAV_TLS_KEY="$tls_dir/server.key" \
    ./build/blood-dav --memory --port 0
)
```

The server prints an HTTPS URL. Ctrl-C stops the process and removes the temporary certificate and key. If startup reports `could not load TLS identity`, check both paths and confirm the PEM chain matches the unencrypted key. The named-curve hint is one possible fix for an import error. The server exits before opening a listener or printing a URL.

## Browser access with CORS

CORS is off by default. To let a browser application read responses, set `BLOOD_DAV_CORS_ORIGINS` to the exact origins of trusted **pages**. This example starts an anonymous, disposable collection for two development origins.

```sh
BLOOD_DAV_CORS_ORIGINS='http://localhost:5173, https://app.example' \
./build/blood-dav --memory --port 0
```

Use the page's serialized origin (`location.origin`). The list accepts up to 64 distinct entries and 16 KiB total, separated by commas with optional spaces or tabs. Use lowercase `http` or `https`, a lowercase ASCII DNS name, dotted IPv4 or bracketed IPv6 address, and a decimal port from 1 to 65535 when different from the scheme default. Omit default ports, leading zeros, user information, paths, trailing slashes, queries and fragments. Wildcards, `null`, empty entries and invalid settings stop startup. Unset the variable to disable CORS.

An allowed page can read responses with credentials, including authentication challenges. Trust every script at that origin. [Fetch CORS](https://fetch.spec.whatwg.org/#http-cors-protocol) controls browser sharing. Other clients can send requests without an Origin header. Use authentication and HTTPS for access control and transport protection. Browser trust, mixed content and local network policies still apply.

- A bodyless OPTIONS with `Origin` and `Access-Control-Request-Method` checks only the configured origin, method and optional `Access-Control-Request-Headers`. Success returns 204 before authentication without looking up a path. A disallowed combination returns 403 without a grant. Ordinary OPTIONS keeps its existing authentication and resource discovery.
- Read-only servers allow preflight for OPTIONS, GET, HEAD and PROPFIND. If any account can write, preflight also allows PUT, [PATCH](partial-uploads.md), MKCOL, DELETE, COPY, MOVE, PROPPATCH, LOCK and UNLOCK. The actual request still checks the authenticated user’s folder and permissions.
- The [header lists](../cors/policy.blood) include Authorization, Content-Type, Depth, Destination, Overwrite, If, Lock-Token, Timeout, Range, X-Update-Range and HTTP validators. Actual responses expose ETag, Lock-Token, Accept-Patch, DAV, Allow, WWW-Authenticate and range metadata even on challenges or conditional failures. The server varies responses by Origin and OPTIONS by both preflight request fields as well.

Run `make check` for [HTTP exchanges](../tests/cors.py) and `make check-tls` for [verified HTTPS](../tests/tls.py). These fixtures send browser-shaped requests on loopback and check the wire responses. They do not exercise a browser engine.

## Protocol decisions

- [RFC 4918 §20.1](https://www.rfc-editor.org/rfc/rfc4918.html#section-20.1) requires Digest and protects Basic credentials in transit. The [verifier](../auth/challenges.blood) implements [RFC 7616](https://www.rfc-editor.org/rfc/rfc7616.html#section-3) using Blood's SHA-256, constant-time comparison and system randomness. It accepts `qop=auth`, with the exact method and request target. It supports hashed usernames. It does not negotiate MD5, auth-int or session algorithms.
- Each challenge has a random nonce, a five-minute lifetime and a 64-count window for concurrent requests. The process holds at most 512 challenges. A valid response to an expired or evicted challenge receives a fresh challenge with `stale=true`. Restart invalidates the entire store. Authentication runs once per actual request, before a 100 response, PUT staging or access to the target.
- [RFC 4918 §6.4](https://www.rfc-editor.org/rfc/rfc4918.html#section-6.4) binds write privileges to the authenticated creator **and** the lock token. Client-supplied owner XML is descriptive. Independent shared lock holders must use their own tokens. Anonymous callers share one identity and cannot be distinguished by account. Locks end on restart unless you enable [disk persistence](persistent-locks.md).
- TLS termination runs inside the server with the official [tls](https://github.com/anomalyco/blood/tree/v0.0.26/pkg/tls) and [tls.io](https://github.com/anomalyco/blood/tree/v0.0.26/pkg/tls/io) packages locked in [package.lock](../package.lock). The direct HTTP path does not initiate a TLS handshake.

## Client selection

The [macOS matrix](clients.md#swift-and-authentication) records verified HTTP and HTTPS outcomes. Swift URLSession on the tested system used Basic over trusted HTTPS and stopped at 401 over Digest-only HTTP. For a local authenticated session, set `BLOOD_DAV_AUTH` alongside the two TLS variables in the same process environment. Give the client the matching temporary credentials and a verified test CA. No change to system trust is needed.

## Reproduce

Run `make check` for the HTTP tests and `make check-tls` for HTTPS. Python and the openssl command-line tool are fixture dependencies. The [authentication suite](../tests/auth.py) uses two principals and independent requests on both storage backends. It checks challenges, request targets, out-of-order counts, protected writes, refresh and unlock. The native SHA-256 test uses the published RFC example with [verified erratum 4495](https://www.rfc-editor.org/errata/eid4495). HTTPS tests cover verified certificates, refusal before upload, streaming, keep-alive, interrupted transfers and shutdown.
