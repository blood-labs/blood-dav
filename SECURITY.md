# Security and supported use

This project is in development. There is no supported production release.

Run on an isolated development machine or CI worker, using synthetic data and temporary accounts. The default IPv4 loopback listener lets other processes on that host read and modify the served tree. The [private interface preview](docs/authentication.md#choose-a-listener) requires both TLS and authentication. Limit network access to trusted development peers. Use an explicit empty folder or `--memory`. Reserve the directory for one server and keep unrelated writers, credentials and TLS keys outside it. Read-only mode still allows reads.

Do not forward the listener, expose it through a proxy, or share it with untrusted users. Digest authenticates requests without encrypting file contents. Basic requires HTTPS. The first-party TLS code is pre-alpha and unaudited. See the [authentication model](docs/authentication.md) and [client limitations](docs/clients.md).

If you configure [separate account roots](docs/user-roots.md), include the full mapping on every startup. Omitting it shares the parent directory across accounts. The [browser listing](docs/clients.md#browse-a-folder) includes ordinary dotfiles. Serve only trusted test content. [Request logs](docs/request-logging.md) include names and paths. Keep logs private and outside the served directory.

## Reporting a concern

Use GitHub’s [private reporting option](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately) if **Security → Report a vulnerability** is available. Otherwise ask a maintainer for a private contact using an existing private channel or a public issue containing only a contact request.

Keep details out of public issues, discussions and pull requests. Share the affected revision, operating system, storage mode, expected behavior and observed impact privately. Remove private files, identifying paths, account details, tokens and keys before sharing any material.
