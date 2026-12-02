# Remote file browsing and directory model

**Status:** Research/design contract; no production browser, metadata cache or protocol listing adapter is claimed.

## 1. Goals

Remote browsing should feel immediate without pretending every server exposes the same filesystem semantics. The engine is authoritative for protocol operations and remote metadata; the PWA renders a normalized, owner-scoped view and requests pages or refreshes. A directory view must remain usable with large listings, unusual names, partial metadata and transient disconnections.

Core requirements:
- Navigate directories, go to parent, refresh, and jump to a known path.
- Display files, directories and supported special entries with type, name, size, modified time and available permissions.
- Sort and filter without corrupting the original server name or path.
- Support large directories without blocking the UI or exhausting engine memory.
- Handle server-specific path semantics, encodings, timestamp precision and incomplete metadata.
- Never turn a remote filename into a local filesystem path or shell command.
- Make permission and unsupported-operation states explicit rather than guessing.

## 2. Normalized remote entry model

Each listing entry should expose:
- Opaque entry ID scoped to the directory snapshot; not a reusable authority token.
- Parent directory ID and opaque remote root/connection ID.
- Exact server-returned name representation, plus a safe display string.
- Entry type: file, directory, symlink, or unknown/special.
- Optional size in bytes, modified timestamp, timestamp precision/timezone confidence, permissions/capabilities, owner/group and protocol-specific facts.
- Optional server-provided stable identity (FTP unique fact where available) and a weak/strong metadata version where the protocol permits.
- Flags for unavailable, approximate, inferred or stale values.

Preserve the original pathname bytes or protocol-safe representation where supported. Display normalization must never silently rewrite the identifier used for later operations. Treat names as opaque path components; encode them safely for API transport and UI rendering. Escape control characters, bidirectional overrides and invisible formatting characters so filenames cannot spoof UI labels or breadcrumbs. The UI may offer a reveal-characters view for ambiguous names.

Do not assume:
- Dot and dot-dot are ordinary entries or safe navigation instructions.
- Filenames are unique after Unicode normalization or case folding.
- Every server is case-sensitive.
- Size and modification time are always available.
- A displayed permission bit maps exactly to a particular operation.
- Directory order from the server is stable.

## 3. Directory identity and navigation

The engine maintains connection-scoped remote working-directory state. The API should expose opaque directory handles/snapshot IDs and a canonical display path, not trust a client-supplied absolute path as authority.

Navigation contract:
1. User selects a directory entry or enters a path.
2. Engine resolves the child relative to the current authorized directory context, applies protocol-specific path rules and destination/network policy, then performs the change/list operation.
3. A successful response creates a new directory snapshot and returns its opaque ID, display path and parent/navigation metadata where known.
4. The PWA changes the active pane only after the operation succeeds; failed navigation leaves the previous listing intact.
5. Refresh creates a new snapshot/version. Stale entry IDs from older snapshots must be rejected or re-resolved by name within the current directory; they must not be treated as durable capabilities.

Path handling rules:
- Keep path operations in the protocol adapter; do not use host OS path join/normalize functions for remote paths.
- Preserve server path separators, root semantics, relative-path rules and current working directory behaviour.
- FTP TVFS semantics are optional; absent TVFS, do not assume a universal absolute-path syntax.
- SFTP paths are POSIX-like at the protocol level, but server chroot and implementation-specific roots mean slash is the user's visible root, not necessarily the host root.
- Reject path traversal outside configured roots for any engine-local staging or local-file operation. For remote paths, enforce the user's configured remote-root policy using the server's actual semantics; string-prefix checks are insufficient.
- A symbolic link is a distinct entry. Following it, displaying its target, deleting it or transferring through it are separate operations subject to explicit policy and server capability. Never assume a symlink target remains inside an allowed root.

## 4. Listing strategy by protocol

### FTP and explicit FTPS

Preferred order:
1. Use MLSD when the server advertises/supports it and the response parses correctly. It provides machine-oriented facts such as type, size, modify, perm and unique.
2. Use MLST for metadata about a single object where useful.
3. Fall back to LIST only when MLSx is unavailable or unusable; parse using a server/system-specific strategy selected from observed fixtures, not one universal regular expression.
4. NLST is a last-resort names-only option and cannot reliably classify entries or supply metadata.

FTP listings use a separate data connection. The listing is incomplete until the data stream is fully read and the final control-channel completion response is received. Bound data bytes, entry count, per-line length, total duration and concurrent listings. Cancellation closes the data socket and drains/cleans protocol state safely.

MLSD facts are extensible, can vary by entry and need not be returned in a fixed order. Parse facts case-insensitively, tolerate unknown facts, preserve unknown fact values safely, and treat malformed lines as a partial-listing warning rather than crashing the entire view. Handle cdir/pdir entries wherever they occur; do not assume they are first or unique. Avoid sorting assumptions.

FTP filenames may be UTF-8 or raw octet sequences. Negotiate/use UTF-8 where supported, but preserve raw names when decoding is not valid. Never replace undecodable bytes with a question mark in the operation identity. The display layer can show an escaped fallback while retaining exact bytes for commands.

### SFTP

Use the SFTP protocol's directory iteration and attribute records. Do not assume all servers return the same attribute flags or extensions. File type, size, timestamps, permissions, owner/group and extended attributes may be missing or server-specific. Preserve unknown extension data only within strict size limits.

SFTP symlinks and server-side path canonicalisation require deliberate handling. Realpath results are useful server observations, not proof that the server's namespace maps to the host filesystem in a particular way. Do not follow symlinks automatically during recursive traversal.

If the server supports a stable extension or operation such as POSIX rename/statvfs, record it as a capability and use only after a safe feature check. Basic directory browsing must not depend on optional extensions.

## 5. Large directories, paging and caching

Many FTP/SFTP servers stream a complete directory listing rather than supporting server-side pagination. Do not claim true server paging where the protocol does not provide it.

Engine strategy:
- Stream and parse entries incrementally into a bounded listing store.
- Return an initial page quickly, then allow the client to fetch subsequent pages by snapshot cursor.
- Use stable engine-side ordering for the snapshot so pages do not duplicate or omit entries while the client scrolls.
- Cap listing bytes, entry count, memory, parse time and concurrent listing jobs. Exceeding a cap returns an explicit listing-truncated/limit result with a way to narrow the view; never silently present a partial result as complete.
- For very large listings, persist snapshot metadata or spool entries to bounded disk-backed storage rather than retaining an unbounded Python object graph.
- Sorting/filtering may be performed over the engine snapshot or client-side once bounded data is available. Keep the server's original order as a possible view option.
- A refresh invalidates or versions the previous snapshot. Existing pages remain internally consistent until the new snapshot is ready; then the UI swaps atomically.

Caching:
- Cache by owner, connection/profile version and canonical directory identity.
- Use a short configurable freshness window; cached data is visibly marked stale/offline.
- Revalidate on refresh and after mutations affecting that directory.
- Do not reuse a cache across changed credentials, host-key identity, TLS identity, server identity or profile security policy.
- Avoid caching sensitive directory names in global logs or diagnostics. Apply retention limits and clear cache on disconnect/profile deletion according to policy.
- A failed refresh must not erase the last known-good listing; show the error and retain the stale view with a clear timestamp.

The initial cache TTL, entry/byte caps and page size are benchmark values, not fixed product promises. Candidate starting points: 30-second freshness for active browsing, page size 200 entries, 50,000 entries and 32 MiB parsed listing cap; tune through fixtures and load tests.

## 6. Sorting, filtering and presentation

- Default sort: directories first, then names using locale-aware display collation with a deterministic tie-breaker on original encoded name. Offer name, type, size and modified-time sort.
- Sort must not change the remote identity or path used for actions.
- Unknown size/time sorts consistently at the end; show an em dash rather than inventing values.
- Human-readable sizes are display-only; retain exact integer bytes internally.
- Timestamp presentation distinguishes UTC, known server timezone, inferred timezone and unknown timezone. Do not silently convert ambiguous server-local times as if UTC.
- Filename search is local to the loaded snapshot by default. Clearly distinguish local filtering from a server-side search, which is not generally available.
- Hidden files are shown by default unless server semantics or user settings specify otherwise; dot-prefix is not a universal hidden-file attribute.
- Special entries and symlinks receive distinct icons/labels and safe action menus.
- Permissions are advisory capabilities, not a guarantee that an operation will succeed; the server remains authoritative.

## 7. Metadata refresh and mutation consistency

After upload, download-to-remote, mkdir, rename, delete or permission changes:
- Invalidate or update the affected directory snapshot and any relevant parent/child cache entries.
- Prefer an authoritative refresh after ambiguous outcomes.
- Do not optimistically remove/rename an entry permanently before the server confirms success.
- For rename across directories, refresh both source and destination parents.
- If a connection drops after a mutation command may have reached the server, mark the result as outcome-unknown and reconcile by listing/stat before offering retry.
- Use available unique IDs/metadata versions to detect replacement where possible; never infer that same filename means same object.

The transfer queue may continue independently of the currently displayed directory. A PWA navigation or pane refresh must not cancel engine-owned transfers.

## 8. API contract implications

The existing filesystem API routes should follow these rules:
- Listing is asynchronous for large/slow directories and may return 202 with an operation Location.
- Responses include directory snapshot ID, cursor, page size, total count only when known, completeness/truncation state, canonical display path and metadata capability flags.
- Cursor tokens are opaque, owner-bound, snapshot-bound and integrity protected; clients cannot alter offset, owner or directory scope.
- Entry operations accept opaque IDs or exact encoded child names plus a current parent snapshot context; never accept arbitrary host filesystem paths from the PWA.
- All list/stat/navigation/mutation operations enforce owner and connection scope, network policy and remote-root policy in the engine.
- API responses encode names without lossy Unicode replacement. Use a documented byte-safe encoding for non-UTF-8 names.
- Events report listing operation state and snapshot replacement; progress events are coalescible while completion/errors are durable.
- Apply optimistic concurrency where a mutation depends on a previously observed entry version; a stale snapshot returns a conflict/reload response rather than acting on a potentially different object.

## 9. Acceptance-test plan

Build fixture servers and synthetic listings for both protocols. Include large, malformed, slow and adversarial names and metadata.

Minimum cases:

- RB-01 navigation, parent, refresh and failed navigation preserving the old view.
- RB-02 FTP MLSD parsing with reordered/unknown facts, variable fact sets, cdir/pdir anywhere and duplicates.
- RB-03 LIST fallback fixtures across Unix-like, DOS-like and unusual server formats; ambiguous format produces partial/unsupported status, not fabricated metadata.
- RB-04 UTF-8, raw invalid byte sequences, combining marks, emoji, right-to-left names, control characters and visually confusable names preserve operation identity and safe display.
- RB-05 SFTP missing attributes, extension variants, symlinks and canonical path responses.
- RB-06 large directory incremental streaming, paging, stable cursors, caps, truncation and bounded memory.
- RB-07 cancellation, timeout, data-channel failure and final FTP completion-response handling.
- RB-08 cache freshness, stale/offline indication, failed refresh preserving last known-good data and cache isolation after identity/profile changes.
- RB-09 sort/filter correctness with unknown metadata and locale changes.
- RB-10 mutation invalidation for mkdir, upload, rename, delete and permission changes across parent directories.
- RB-11 stale entry/cursor rejection and concurrent refresh/mutation conflict handling.
- RB-12 symlink traversal policy and remote-root escape attempts.
- RB-13 response/banner/name escaping and bounded parser resource consumption.
- RB-14 connection drop after ambiguous mutation reconciles state and never blindly replays.
- RB-15 multiple simultaneous panes/listings remain within per-owner/host/engine resource limits.

These are planned acceptance tests, not implemented or passing runtime controls.

## 10. Standards and references

- RFC 3659, Extensions to FTP: MLST/MLSD, machine-readable facts, pathname and restart semantics: https://www.rfc-editor.org/rfc/rfc3659.html
- RFC 2640, Internationalization of the File Transfer Protocol: https://www.rfc-editor.org/rfc/rfc2640.html
- RFC 959, File Transfer Protocol baseline commands and directory operations: https://www.rfc-editor.org/rfc/rfc959.html
- IANA FTP Commands and Extensions registry: https://www.iana.org/assignments/ftp-commands-extensions/ftp-commands-extensions.xhtml
- IETF SFTP drafts and protocol references are not a single Standards Track RFC; implementation must be validated against the selected maintained SSH/SFTP library and interoperable server fixtures. Do not describe SFTP as an IETF-standardised RFC protocol.

## 11. Decisions still open

- Exact listing-store implementation (memory threshold, SQLite table or temporary spool) after profiling.
- Whether initial page size and caps should vary by engine hardware and remote mode.
- Exact cache TTL and whether remote server notifications are ever supported.
- Which LIST parser compatibility profiles are worth maintaining after fixture evidence.
- Whether advanced server-side search, recursive tree view and metadata columns beyond the basics belong in v1.
- How to represent non-UTF-8 FTP names in all supported browser/API surfaces without lossy conversion.

**Current status:** Research/design contract added. No remote file browser UI, listing adapter, snapshot store, cache or mutation reconciler is implemented.
