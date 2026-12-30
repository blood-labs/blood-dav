# Separate folders for authenticated accounts

By default, all accounts share one WebDAV root. Set `BLOOD_DAV_USER_ROOTS` together with [`BLOOD_DAV_AUTH`](authentication.md#choose-a-local-mode) to give each account its own root at the same URL.

## Try it on loopback

Use disposable folders and test credentials. The following example uses Digest over HTTP, so file contents and paths travel in cleartext.

```sh
base=$(mktemp -d)
mkdir "$base/work" "$base/notes"
printf 'example\n' > "$base/notes/example.txt"

BLOOD_DAV_AUTH='alice:temporary-a
bob:temporary-b' \
BLOOD_DAV_USER_ROOTS='alice:work:rw
bob:notes:ro' \
./build/blood-dav "$base" --port 0
```

Alice can read and write in `work`. Bob can only read in `notes`. A request for `/example.txt` reads the fixture for Bob and finds no file for Alice. Neither account sees the parent folder. Replace `"$base"` with `--memory` to start with an empty, independent store per user.

## Configuration rules

- Supply one `username:directory:mode` line per account. Usernames match the authentication setting exactly. Each user must appear once. Use `rw` for read/write or `ro` for read-only. The global `--read-only` flag overrides every `rw` grant.
- Use unique directory names even in memory. Names start with an ASCII letter or digit and allow up to 64 letters, digits, underscores and hyphens. Names that differ only by case conflict.
- On disk, pre-create each directory directly inside the parent with the exact spelling. The server refuses missing directories, symlinks and duplicate directory identities before listening. Keep these trees independent, without shared hard links, overlapping mounts or external writers.
- Keep the mapping set on every run that uses this parent. **Omitting the variable restores shared access to the entire parent.** To change accounts or modes, restart with the complete mapping.

The server selects the root for each authenticated request before reading uploads. Listings, copy and move destinations, metadata, validators and locks all use that root. Each disk folder has its own private `.blood-dav` state. Disk files and properties survive restarts. Enable [persistent locks](persistent-locks.md) to keep unexpired locks in each disk folder. Memory stores always start empty.

[CORS preflights](authentication.md#browser-access-with-cors) run before authentication. The listener can allow a write preflight if any account can write. The actual request still checks that account's access, so a read-only user receives `403` for a write.
