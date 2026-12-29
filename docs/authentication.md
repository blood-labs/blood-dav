# Authentication and transport review

**Keep [#47](https://github.com/blood-labs/blood-dav/issues/47) open.** At [bbb60b8](https://github.com/blood-labs/blood-dav/commit/bbb60b8), blood-dav is a loopback development server. Its [handler](../app.blood) offers anonymous access or a single optional Basic account over plain HTTP. Both writable and read-only modes lack transport confidentiality. Use disposable test data only. See the [local access boundaries](clients.md) and [conformance matrix](conformance.md).

## What Blood 0.0.26 provides

| Capability | Evidence | Decision |
| --- | --- | --- |
| HTTP Digest with SHA-256 | The pinned compiler provides [`std.crypto.sha256`](https://github.com/anomalyco/blood/blob/v0.0.26/std/crypto/sha256.blood). The first-party catalog, bundled public signatures and [HTTP package documentation](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/http/README.md) expose no server-side Digest verifier. | A hash function alone cannot verify a Digest exchange. Keep this requirement open pending a reviewed implementation. |
| TLS 1.3 server | [`tls`](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/tls/README.md) provides the server state machine. [`tls.io`](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/tls/io/README.md) provides nonblocking socket handshakes and streams. | Technically feasible in a development experiment without a third-party runtime. Blood [warns against production use](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/README.md) of its unaudited TLS and cryptography. |
| Integration with this server | [`tls` manifest](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/tls/package.blood) and [`tls.io` manifest](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/tls/io/package.blood) require only Blood and its standard library at runtime. Their declared capabilities are Fs and Fs plus Net respectively. | These would add two first-party build dependencies. The current [manifest](../package.blood) still uses only XML. An HTTPS listener would need transport integration for every read and write, including staged uploads, downloads, timeouts and shutdown. |

The [HTTP library](https://github.com/anomalyco/blood/blob/v0.0.26/pkg/http/README.md) also has server TLS entry points. Its stock method handling motivated the [custom DAV parser](../protocol.blood). The low-level socket API would let the project keep that parser. The separate OpenSSL adapters require foreign code and fall outside the zero-external-dependency goal.

## Release criteria

1. [RFC 4918 §20.1](https://www.rfc-editor.org/rfc/rfc4918.html#section-20.1) requires support for Digest. It also forbids Basic authentication and Basic challenges on an insecure connection. Loopback alone provides no encryption. Keep cleartext Basic confined to explicit local interoperability tests and disable it in any release configuration.
2. Evaluate server-side Digest against [RFC 7616 §3](https://www.rfc-editor.org/rfc/rfc7616.html#section-3), including SHA-256, challenge processing, request-target matching, freshness and replay handling. Digest leaves file contents exposed on plaintext HTTP. Verify transport confidentiality separately.
3. [RFC 4918 §6.4](https://www.rfc-editor.org/rfc/rfc4918.html#section-6.4) requires checking the authenticated lock creator when a locked resource changes. The [lock book](../locks.blood) records a client-supplied owner element and tokens. A future multi-user mode must also associate locks with authenticated principals and test authorization independently of token possession.
4. Require reviewed dependencies and end-to-end interoperability evidence before any protected deployment or DAV class claim. The checks below establish package availability only.

## Reproducing the package checks

On macOS arm64 with Blood 0.0.26, `blood pkg search digest` returned no matches and `blood pkg search auth` returned only the unrelated UI authority package. A search of the compiler's `pkg.sig` and `std.sig` found no HTTP Digest server API. This finding is specific to the pinned first-party distribution.

Run the following in a separate scratch directory using that compiler. The package manager fetches the upstream packages during setup. Both resolved to [v0.0.26 at 5e39bf1](https://github.com/anomalyco/blood/tree/5e39bf1df33b6f948a10ad29dc8060682bf0233d) with `allow_ffi: false` in `blood pkg info`.

```sh
blood new review-check --name review
cd review-check
blood pkg add tls --caps Fs
blood pkg add tls.io --caps Fs,Net
```

Replace the generated scratch `main.blood` with this probe.

```blood
namespace review

priv fn empty_configuration_rejected() -> bool {
    let cfg = tls.ServerConfig { identities: [] }
    match try tls.TlsServer.from_config(move cfg) {
        .Err(e) => e == tls.ServerConfigError.EmptyChain,
        .Ok(server) => {
            tls.TlsServer.close(move server)
            false
        },
    }
}

pub fn main() {
    assert empty_configuration_rejected()
}

test "SHA-256 is available for public data" {
    let output = std.crypto.sha256("abc")
    assert std.enc.hex_32(output) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
}

test "the TLS server rejects an empty configuration" {
    assert empty_configuration_rejected()
}

test "the server socket handshake constructor exists" {
    let _ctor: fn(tls.TlsServer, move std.os.Fd, [u8; 32], u64, u64) -> tls.io.Handshake = tls.io.Handshake.server
}
```

```sh
blood check --frozen
blood test --frozen
blood build --release --frozen -o review
./review
otool -L review
```

All three checks passed. The release probe ran successfully and listed only the macOS system library, libSystem. The constructor reference checks the API signature. The probe loads no credentials, opens no sockets and performs no handshake. Certificate validation, encrypted DAV traffic and Digest interoperability remain untested.
