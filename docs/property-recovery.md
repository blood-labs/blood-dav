# Recovering property metadata

A disk root has one owning server. Stop it before inspecting that directory or changing its files with other tools. Keep a recoverable backup of both the data and the hidden `.blood-dav` directory. The journal handles process interruption and filesystem errors. It does not coordinate independent writers or guarantee durability after power loss.

## Upgrading a prerelease disk root

Earlier builds could save malformed property XML, including names like `<p:1name/>`. The server validates each snapshot it loads. If it cannot parse a record, it exits before opening a listening socket.

Stop the old server and back up the entire root, including `.blood-dav`. Test the new build on a separate, isolated copy. Startup can replay the journal even with `--read-only`. If a snapshot fails validation, keep the original and backup intact. Restore a consistent backup on a separate copy or rebuild a fresh root from known-good files and property values. Verify file contents with GET and properties with PROPFIND before switching.

Starting with v0.6.0, new resources include protected creation dates. Earlier builds cannot read snapshots with these records. Retain a separate backup before upgrading. The full property store, including creation dates, has a 64 MiB limit.

<a name="incremental-file-changes-source-builds"></a>

## Incremental file changes in v0.7.0

v0.7.0 reads v0.6.0 snapshots. Keep an untouched backup of the whole root before upgrading. v0.6.0 and earlier releases reject snapshots containing incremental records. To roll back, restore the matching backup of files and metadata together while the server is stopped.

A regular file with just a creation date can be created or removed without copying unrelated properties. In the same properties.v1 file a zero path length introduces a versioned record. Its length, operation, path, recovery evidence and checksum precede a reserved decision byte. The server writes the complete proposal before changing files. It marks completion only after storage succeeds. A rejected operation truncates its proposal. A failed journal write stops service on the affected root.

At startup a completed record replays in order. A pending creation can be discarded only while its target remains absent. A pending deletion can be discarded only if the target and its ancestor identities still agree. A changed target, a torn record, invalid checksum or an unknown operation stops startup for manual review. Preserve the original and use a known-good complete backup in that case. The snapshot marker renaming procedure below does not apply to incremental records.

History is consolidated by atomic replacement before another incremental write once it reaches 16 KiB and exceeds 128 bytes per live property-bearing resource. Near the 64 MiB limit a deletion can fall back to a full replacement snapshot. An addition can reclaim space from obsolete records. Rich metadata and tree operations retain the full journal.

## New resources

A new PUT with representation metadata, MKCOL or LOCK stages only the new resource’s records and the original snapshot length in `create.pending`. This avoids a full rewrite on each upload. On success the server renames the marker to `create.committed`, appends the records to `properties.v1` and removes the marker. Restart can finish an interrupted append when the original snapshot is valid and any appended bytes agree. A pending marker with an existing target, conflicting journals or inconsistent data requires manual review as below. Never restore a snapshot separately from its files.

## How publication works

The application holds its request mutex across the following steps.

1. Compute the complete next property snapshot for COPY, MOVE, a deletion outside the incremental path or an edit to a file’s representation fields. When the snapshot changes, write evidence of the original property-bearing paths and the two snapshots to `.blood-dav/properties.before`, then stage the complete next snapshot as `properties.pending`. Abort before touching storage if staging fails. An empty memory backend or an unchanged property set needs no journal.
2. Run the storage operation. If storage rejects it, remove the staged snapshot only when the evidence still matches. This includes identity and change information for current and prospective property paths, plus their ancestors below the root. A failed recursive operation can have changed some of those paths.
3. Once storage reports success, rename `properties.pending` to `properties.committed`. This records the successful transition. Atomically rename that file over `properties.v1`, then switch in-memory state. A leftover `properties.before` has no effect by itself.
4. An unresolved publication error blocks further requests until restart. A client receiving an error should refresh the affected paths before deciding whether to retry.

## Restart and manual review

- A valid `properties.committed` file is replayed automatically. If publishing it still fails, correct the filesystem problem and retry startup.
- A `properties.pending` file is discarded automatically only if the original evidence matches. An interruption after a tree change and before the success marker can leave the outcome ambiguous. The server refuses startup instead of guessing which properties belong to a resource.
- Conflicting markers, unreadable evidence during pending recovery or malformed snapshots also require review.

For manual review, leave the original stopped. Make a complete copy of the root including hidden files. On the copy, use an independent record of the requested operation, prior and current file contents, and complete directory trees to establish the outcome. Merely finding the destination is insufficient. If the change is proven complete, preserve the existing snapshots and rename the pending file to the committed name on the copy. If the change is proven absent, move the pending file outside the copy and retain the original `properties.v1`. If the result is partial or uncertain, restore a consistent backup or reconcile data and metadata independently first. Never auto-promote an uncertain change.

Start the copy on loopback. Use PROPFIND to verify the source, destination and descendants, including dead properties. Confirm that removed properties have not attached to a replacement at the old path. Keep the original intact until the operator validates the recovered copy.

## Collection staging and cleanup

Disk COPY builds a candidate under a private `.blood-dav/tree-*/tree` path. A directory DELETE retires the collection there by rename. An overwrite MOVE swaps the source and destination, then retires the old destination by unlinking the old file or renaming the old directory into a private slot. A failure to retire after the swap triggers a reverse swap. These operations require a single filesystem with rename support across the served root and atomic exchange for replacement.

The server removes the slot after the operation. Cleanup failures or interruption may leave private files taking up space. A completed publication still succeeds when only private cleanup fails. With the server stopped, back up the whole root, review the public paths and any property journal as above, and remove confirmed obsolete slots. Never discard an unreviewed slot on startup. An interruption between the MOVE swap and retirement can leave both paths present with their contents exchanged.

## Last-Modified during publication

A URL gets its incoming representation’s publication time on COPY and MOVE, including collection members. On disk the server updates modification times on the private copy or the renamed files. MOVE rejects a multiply linked source file to avoid changing the timestamp at another name. A failed timestamp update triggers restoration of earlier timestamps and names. Even a successful rollback can change inode status times, requiring a property journal review.

Timestamp precision for HTTP dates is one second. Use ETags to distinguish edits in the same second. The server assumes a stable system clock and ordinary filesystem timestamps. It keeps no history of future timestamps assigned by outside tools. An interruption during a MOVE can leave a mixture of old and new timestamps requiring manual review along with the data.
