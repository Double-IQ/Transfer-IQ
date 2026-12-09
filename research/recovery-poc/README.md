# TransferIQ database lifecycle proof of concept

**Status:** Expanded experiment passed on Ubuntu, Windows and macOS in GitHub Actions run 46862297586; not production-ready.

## Purpose

Prove two prerequisites before selecting the production migration/restore implementation:

1. An OS-held exclusive lock serialises engine processes and is released by the operating system after process termination.
2. SQLite's Online Backup API produces a consistent, independently verifiable database snapshot while the source uses WAL mode.

This experiment deliberately does not implement migrations, credentials, transfer jobs, encryption, production restore orchestration or a readiness API.

## Test scope

- Exclusive lock acquisition and bounded contention timeout.
- A second process cannot acquire a held lock.
- Terminating the lock owner releases the OS lock without age-based lock stealing.
- The same lock file can be acquired again after owner termination.
- SQLite backup API captures committed data in WAL mode.
- The backup can be reopened independently and passes integrity and foreign-key checks.
- Versioned database directories are selected through a same-directory atomic JSON pointer replacement.
- Injected interruption before pointer replacement retains the old database; interruption after replacement recovers the new database.
- Candidate identity is journalled before the verified version directory is published; recovery discards a digest-matching candidate that was published but never activated.
- A SQLite Online Backup API snapshot taken from a WAL-mode source can be promoted as a standalone database without carrying source WAL/SHM sidecars.
- Candidates are copied into unique staging directories, verified, and renamed into immutable version directories before pointer publication.
- Recovery removes orphaned staging directories and unpublished atomic-metadata temporary files only after verifying the active database.
- Killing a child process during candidate copying leaves the old active database recoverable; startup removes the abandoned partial staging directory.
- Killing a child process immediately after the verified version directory is published leaves the old database active; recovery validates and removes the unactivated candidate.
- Active database resolution rejects symlinked version directories and database files.
- Corrupt candidates, malformed version identifiers, malformed active-pointer shapes/digests, invalid journal digests and active-pointer/journal disagreement are rejected.

## Run

Python 3.10+:

```sh
python -m pip install -r research/recovery-poc/requirements.txt
python -m pytest -q research/recovery-poc/tests
```

GitHub Actions runs the suite on Windows, Ubuntu and macOS. Record the runner OS and Python version with results.

## Interpretation

A passing test demonstrates only the tested OS/Python/filesystem combination. The promotion experiment is a first crash-recovery model, not proof of power-loss durability or universal filesystem semantics. Staging interruption is represented by an orphaned partial directory; the recovery path verifies the active database before deleting such staging debris. A process-local handle-registry experiment now demonstrates that an open SQLite connection remains attached to its original versioned database after the active pointer changes: the old connection can still commit to the retired generation while new clients resolve the new generation. The registry blocks new opens, waits for registered handles to close with a bounded timeout, and permits promotion only inside its quiesced window. A timeout fails closed and reopens normal handle admission. The test also confirms that an uncheckpointed WAL sidecar belongs to the old database path. This registry is deliberately process-local: it cannot see connections opened outside it or in another process, so it is not sufficient for a production engine. The real restore coordinator must stop and fence every worker, acquire the engine-wide OS lock, close all database handles across processes, and only then perform the offline swap. Never delete or independently move WAL/SHM files while a connection may still be using them. Two subprocess tests now exercise the gap directly: a live worker can write to the retired database after pointer replacement, while a cooperative worker shutdown closes the connection and checkpoints WAL before promotion. The 29-test worker-process suite passed on Ubuntu and Windows in run 46865326653. The latest 33-test suite adds killed-worker WAL recovery, live-database mutation validation and the restore-coordinator sequence; it passed on Ubuntu and Windows in run 46866287247, with macOS still queued. This does not establish credential recovery, encryption, application-level migration correctness, hard power-loss durability or production worker supervision. Windows directory durability differs from POSIX and requires additional platform-specific verification.

A further crash test kills a worker after it commits data with `wal_autocheckpoint=0`, leaving an uncheckpointed WAL. Recovery leaves the sidecars to SQLite; reopening the database recovers the committed row, and the old database remains valid. A restore coordinator experiment now serializes the sequence under the OS-held engine lock: request worker shutdown, confirm worker process exit/external handles closed, enter local handle quiescence, then promote. It fails closed if worker shutdown is not confirmed. Coordinator tests verify that a held engine lock prevents worker shutdown from being initiated and unresolved external handles prevent promotion. The WAL crash fixture confirms both WAL and SHM sidecars exist while the worker is alive; it leaves their post-crash handling to SQLite. A separate checkpoint test holds a reader snapshot open, proves TRUNCATE checkpoint is busy, then closes the reader and verifies checkpoint completion. The suite also exposed and corrected a prototype flaw: the activation SHA-256 is an identity for the candidate as verified at promotion, not a checksum of the mutable live database. Normal writes and WAL checkpoints change database bytes, so ongoing validation now uses SQLite integrity/foreign-key checks and checks activation identity against the completed restore journal rather than comparing the live file to its original digest. This distinction is specific to the prototype's pointer metadata and still needs production manifest design.

The 42-test suite passed on Ubuntu and Windows in GitHub Actions run 46868157041; macOS remains queued. New tests cover a shutdown-request timeout while the worker remains alive, an unconfirmed worker exit after a committed WAL write, worker exit while an external reader still prevents WAL checkpointing, repeated/idempotent journal recovery at CANDIDATE_VERIFIED and SWAP_STARTED boundaries, and pointer-swapped/journal-incomplete recovery while a retired-generation WAL connection remains open. Promotion fails closed at each unverified shutdown/handle boundary. The suite proves controlled process termination and restart behaviour only; it does not establish hard power-loss durability, production engine-wide worker supervision, credential recovery, backup encryption or full platform-specific sidecar guarantees.

The lock implementation uses `fcntl.flock` on POSIX and a one-byte `msvcrt.locking` region on Windows. The handle remains open for the lock lifetime. Metadata is intentionally not used to decide lock ownership. This is a candidate primitive, not a final library decision.

Never point this prototype at a production database or expose it as a service.


The next restore-boundary increment adds an explicit checkpoint gate to the coordinator. After acquiring the engine lock, confirming worker shutdown and external handle closure, and entering local handle quiescence, the coordinator opens the active generation and executes `PRAGMA wal_checkpoint(TRUNCATE)`. It checks SQLite's busy flag and frame counts, closes the checkpoint connection, and refuses pointer promotion if the checkpoint is incomplete or errors. This is deliberately independent of any checkpoint a worker may have attempted during shutdown. Two regression tests cover a successful coordinator-owned checkpoint and a deliberately false supervisor acknowledgement while a reader snapshot remains open; SQLite must still block promotion. Source and tests are committed, but the new CI matrix has not completed yet. This remains a controlled PoC, not proof of production engine-wide handle tracking or hard power-loss durability.


The coordinator now exposes a deterministic fault-injection seam immediately after a successful, independently verified WAL TRUNCATE checkpoint and before candidate promotion. A regression test interrupts at this exact boundary, verifies the old active generation and its committed data remain available, runs startup journal recovery, and then retries the restore successfully. This covers the checkpoint-complete / pointer-not-yet-switched window; it is a controlled exception-based interruption test rather than a hard-kill or power-loss simulation. The updated test matrix is queued in GitHub Actions.


A subprocess-level crash test now kills the coordinator process at the exact post-checkpoint/pre-pointer-switch boundary. The child signals only after the coordinator has completed and verified `wal_checkpoint(TRUNCATE)`, then is forcibly terminated while holding the engine lock. The parent performs startup recovery and verifies the original active generation and committed data remain intact. This upgrades the prior exception-based seam test to an actual process-termination test for this boundary. The new test is committed; its cross-platform Actions run is pending.


A further subprocess crash test now kills a worker while it has an uncommitted write transaction open in WAL mode, after an earlier transaction has committed. On restart, SQLite must recover the committed row and discard the uncommitted row. The test verifies the WAL and SHM sidecars existed before termination and that application recovery does not independently unlink either sidecar; SQLite itself owns recovery and sidecar lifecycle. This tests abrupt process death during active WAL use, not a kill at an instrumented internal checkpoint instruction or a hard power cut. CI is pending.


The journal-recovery suite is expanded across the candidate-published, pre-pointer, and post-pointer boundaries. It repeats startup recovery three times and checks that the active generation and completed journal remain stable. It also tests recovery from both CANDIDATE_VERIFIED and SWAP_STARTED while the old pointer remains active, and verifies malformed/unknown/stale journal records or a changed candidate fail closed without changing the live pointer. Journal records now reject unexpected fields rather than silently accepting schema drift. These tests and the stricter parser are committed; cross-platform CI is pending.


A deterministic checkpoint-entry hook now supports a subprocess test that kills the restore coordinator while its WAL TRUNCATE checkpoint is blocked by a pinned reader snapshot. The test checks that the process does not reach the post-checkpoint boundary, the old active pointer remains authoritative, WAL/SHM are not independently unlinked, committed data remains readable after SQLite recovery, and a subsequent coordinator can acquire the released engine lock and complete restore after the reader closes. This is a controlled process-termination test with a deliberately held reader; it is not a hard power-loss test. CI is pending.


The active-pointer parser now also requires an exact two-field JSON object (`version` and `sha256`) and validates the version and digest before resolving a database path. Regression cases cover non-object JSON, missing/extra fields and malformed digests. The implementation and tests are committed; the cross-platform CI run has not yet been observed.


The latest path-validation increment rejects symlinked candidate database inputs and constructs SQLite read-only URIs from resolved, URI-encoded filesystem paths. This covers filenames and parent directories containing characters such as spaces, `#`, `?` and `%`. Regression tests were committed; GitHub Actions has not yet produced a run for these commits, so cross-platform verification remains pending.


The latest path-hardening increment also treats the database-store root and its recovery metadata as security boundaries: the root must be a real directory, while `active.json` and `restore-journal.json` must be regular non-symlink files before parsing. Regression tests cover symlinked root, active pointer and restore journal (skipping only where the runner cannot create symlinks). The source, tests and master-plan tracker are committed; GitHub Actions has not yet started a run for these commits, so this increment is not yet cross-platform verified.


The OS lock acquisition path now closes its open file handle on every unsuccessful exit, including interruption/cancellation during the retry loop. Tests cover KeyboardInterrupt cleanup, timeout cleanup, and reusing the same lock object after a failed attempt. This prevents a descriptor leak when `acquire()` does not return and therefore the caller's context manager cannot run. The changes are committed; fresh cross-platform Actions verification is pending.


The restore coordinator now enforces a single monotonic end-to-end timeout budget. Engine-lock acquisition, worker shutdown, external-handle confirmation, local handle quiescence and the coordinator-owned SQLite checkpoint each receive only the time remaining from the original deadline; an expired stage fails closed before promotion. A regression test makes early stages consume the budget and confirms the later stage is not granted a fresh full timeout and the original active database remains selected. The source and test are committed; fresh Ubuntu/Windows/macOS CI verification is pending.


A registry cleanup edge case is now covered: if a connection's `close()` raises, the registry still releases its active-handle accounting and wakes waiters. The regression test confirms a later quiescence window can be entered rather than hanging behind a stale count. This is committed, but the updated cross-platform workflow has not yet been observed.


The engine-lock opener now uses a low-level file descriptor, requests `O_NOFOLLOW` where the platform provides it, and verifies the opened object is a regular file before attempting the OS lock. This prevents a symlinked lock path from redirecting the lock to an unrelated file on supporting platforms and rejects non-regular lock targets. Regression tests cover symlink preservation on POSIX and non-regular paths. Windows does not expose the same `O_NOFOLLOW` flag through this Python path, so the engine lock directory must remain private to the engine identity and Windows-specific reparse-point handling remains a platform gate. Changes are committed; fresh cross-platform CI is pending. 

Recovery metadata reads now open `active.json` and `restore-journal.json` through file descriptors, request `O_NOFOLLOW` where available, and validate the opened descriptor with `fstat()` before parsing. This closes the prior lstat-then-read path replacement window on supporting platforms and rejects FIFOs/devices without blocking. A POSIX FIFO regression test verifies rejection. Windows reparse-point semantics still require dedicated platform hardening and remain an explicit gate; the change is committed but awaits cross-platform CI. 

The OS lock's `release()` cleanup now clears the lock object's ownership reference in a nested `finally`, even if closing the underlying file handle raises. A regression test injects a close failure, verifies the reference is cleared, and confirms a subsequent process can acquire the OS lock. This is committed; fresh cross-platform CI is pending. 

Failed lock acquisition cleanup is now exception-safe even if closing the newly opened file handle itself raises: the lock object's ownership reference is cleared in a nested `finally`. A regression test injects both an interrupted acquisition and a close failure, then verifies the object does not retain a stale handle reference. This complements the release-path cleanup test. The changes are committed; fresh cross-platform CI is pending. 

Atomic restore-metadata publication now tracks ownership of the raw temporary-file descriptor until descriptor wrapping succeeds. If wrapping fails, the raw descriptor is closed; if serialization or file fsync fails, the temporary file is removed and the previously published pointer/journal remains unchanged. Regression tests inject each failure and verify descriptor/temp-file cleanup and preservation of the old metadata. A failure after atomic replacement during directory fsync is different: the new file may already be visible, so recovery must validate the journal/pointer rather than assume rollback. This increment is committed; cross-platform CI is pending, and it does not establish hard power-loss durability.


Directory durability handling is now stricter on POSIX: directory sync opens with O_DIRECTORY and O_NOFOLLOW where available, then verifies the opened descriptor is a directory before syncing. New failure-injection tests distinguish three publication boundaries: an os.replace failure leaves the previous metadata intact; a directory-fsync failure occurs after replacement, so the new metadata may already be visible and must be reconciled during recovery; and symlinked directory targets are rejected where POSIX flags support it. Windows directory fsync remains unavailable through this implementation and is explicitly not claimed. Cross-platform CI is pending.


Recovery now fails closed if the active pointer and restore journal name the same database version but carry different SHA-256 identities. This is distinct from an unactivated candidate: the directory may already be the live database, so recovery must preserve it and leave the pointer untouched. Regression tests cover both `CANDIDATE_VERIFIED` and `SWAP_STARTED` journal phases and assert the active database remains readable. Implementation `fd81a6c` and tests `d66d15c` are committed; cross-platform CI evidence is pending. This is prototype crash-recovery evidence, not a hard power-loss durability claim.


Recovery now treats a missing restore journal as an unrecoverable metadata-integrity condition, not as a clean state. The promotion protocol writes `SWAP_STARTED` before publishing `active.json`, so a missing journal after a pointer switch cannot safely be interpreted as success. Recovery validates the active SQLite database, then fails closed without changing the pointer or deleting either database version. A regression test simulates interruption immediately after pointer publication, deletes the journal, and verifies both versions and the active pointer remain intact. Implementation `fce5bd3` and test `b757925` are committed; cross-platform CI is pending. Manual recovery is required in this exceptional state; no automatic reconstruction of the missing journal is claimed.


Added post-pointer corruption coverage for the restore journal. Tests now simulate empty, truncated JSON, truncated phase fields, and structurally invalid journal content after `active.json` has switched to the new database. Recovery must fail closed while preserving the exact active pointer bytes and both old and new database versions. The missing-journal policy and malformed-journal policy are therefore both exercised on the post-switch side of the boundary. Test commit `2c3305d` is committed; cross-platform CI is pending. No automatic journal reconstruction or hard power-loss guarantee is claimed.


### Promotion publication-order review

Reviewed the metadata sequence in `promotion.py`: write and sync the `CANDIDATE_VERIFIED` journal, publish the verified version directory, write and sync `SWAP_STARTED`, atomically replace `active.json`, then write and sync `COMPLETE`. The atomic active-pointer replacement is the commit point: before it, the previous database remains active; after it, recovery must retain and validate the new database. Reordering the journal after the pointer would make the crash window less safe, not more safe.

Added end-to-end failure-injection tests for failures while publishing `SWAP_STARTED`, while replacing `active.json`, and while publishing `COMPLETE`. They assert recovery chooses the old database before pointer publication and the new database after pointer publication, while preserving the old version. This tests atomic publication failures, not sudden power-loss durability. Directory fsync is still platform-dependent; the Windows implementation currently has no directory-fsync equivalent, so cross-platform durability remains an explicit gate. The journal remains required evidence under the current fail-closed policy; this review does not relax missing/corrupt-journal handling.


### Windows metadata publication adapter

The promotion PoC now uses a platform-specific publication helper. POSIX retains `os.replace` followed by parent-directory `fsync`. Windows uses the Win32 `MoveFileExW` API with `MOVEFILE_WRITE_THROUGH`; metadata replacement additionally sets `MOVEFILE_REPLACE_EXISTING`. The staged metadata file itself is flushed with Python `os.fsync` before publication. The same write-through move adapter is used to publish the verified version directory. The Windows-specific integration test exercises both replacement of an existing pointer file and same-volume staging-directory publication on the Windows CI runner.

This is a documented Windows durability improvement, not proof of equivalence to POSIX directory `fsync` or a universal power-loss guarantee. Actual persistence depends on the filesystem, storage stack, device cache and hardware honoring flush requests. The implementation must fail closed if the Win32 move call fails; it does not silently fall back to ordinary replacement. Microsoft documents `MOVEFILE_WRITE_THROUGH` as waiting for the move to be completed on disk, and documents write-through metadata handling for NTFS operations. References: [MoveFileExW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-movefileexw), [CreateFile and write-through flags](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew), [FlushFileBuffers](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-flushfilebuffers). Hard power-loss testing on supported Windows filesystems and physical storage remains a release gate.


### Windows reparse-point path screening

The recovery and engine-lock PoCs now inspect Windows `st_file_attributes` for `FILE_ATTRIBUTE_REPARSE_POINT`, in addition to POSIX symlink checks. This catches junctions and other reparse-tagged entries during path screening for the database-store root, version/database paths, recovery metadata, staging cleanup and engine lock file. Regression tests inject both the reparse-point attribute and a combined attribute value; the lock test verifies the lock is rejected before opening it.

**Security boundary still open:** this is an `lstat`-based preflight, not an atomic handle-level guarantee against a hostile process replacing a path between inspection and open/use. Windows production hardening still requires opening security-sensitive paths with appropriate Win32 flags (including `FILE_FLAG_OPEN_REPARSE_POINT` and directory backup semantics), querying the opened handle's attributes/tag, validating each parent under a private ACL-controlled engine directory, and retaining handles where appropriate. The POSIX `O_NOFOLLOW` path is stronger at the final-component open boundary; Windows junction and ancestor traversal races are not declared solved. Windows reparse-point handling remains a release gate.


### Handle-level Windows final-component validation

Added `windows_paths.py` as a Windows-specific file-opening adapter. It opens the final path component with `FILE_FLAG_OPEN_REPARSE_POINT`, queries `FileAttributeTagInfo` on the returned handle, rejects reparse points and directories, and only then converts the verified handle into a Python file descriptor. The engine lock and recovery metadata reader now use this adapter on Windows; POSIX retains its existing `O_NOFOLLOW` open path. The adapter does not rely solely on a prior `lstat` check for the final file component.

This narrows the final-component replacement race for lock and metadata files. It does **not** make the entire path chain race-proof: ancestor directory junctions and hostile concurrent modification still require a private ACL-controlled engine root and a fuller handle-relative directory traversal strategy. The adapter also needs execution on the Windows CI runner before it can be considered validated. No claim of complete Windows path security is made.


### Handle-level Windows final-component validation

Added `windows_paths.py` as a Windows-specific file-opening adapter. It opens the final path component with `FILE_FLAG_OPEN_REPARSE_POINT`, queries `FileAttributeTagInfo` on the returned handle, rejects reparse points and directories, and only then converts the verified handle into a Python file descriptor. The engine lock and recovery metadata reader now use this adapter on Windows; POSIX retains its existing `O_NOFOLLOW` open path. Windows-only tests cover opening a regular file, rejecting a directory, and rejecting a final-component symlink when the runner permits symlink creation.

This narrows the final-component replacement race for lock and metadata files. It does **not** make the entire path chain race-proof: ancestor directory junctions and hostile concurrent modification still require a private ACL-controlled engine root and a fuller handle-relative directory traversal strategy. The adapter needs execution on the Windows CI runner before it can be considered validated. No claim of complete Windows path security is made.


### Windows ancestor-directory screening

The Windows adapter now walks the absolute path's parent components from the volume/share root, opens each directory with `FILE_FLAG_OPEN_REPARSE_POINT`, checks its handle attributes, and retains those handles without `FILE_SHARE_DELETE` while opening the final file. This detects junctions/reparse points in ancestor components and makes ordinary rename/replacement of already-opened parent directories harder during the operation. A Windows-only junction regression test was added.

This remains defence in depth, **not** a fully race-free handle-relative traversal: the path is still resolved by Win32 for each open, and an attacker with sufficient control over ancestors may race the walk. The engine data root must be created with restrictive ACLs owned by the engine identity, and production should use a properly handle-relative/native traversal strategy before claiming protection against a hostile local user. Windows CI execution is still required.


### Windows engine-root ACL provisioning

Added `windows_acl.py` with a native Windows ACL provisioner and verifier. Provisioning is deliberately limited to a **new** engine-state directory: it applies a protected DACL granting inheritable full control only to LocalSystem, local Administrators and the explicitly supplied engine identity SID, then reads the resulting security descriptor back and rejects unexpected principals, non-full-control ACEs, missing inheritance flags or an unprotected DACL. Existing directories are not silently adopted because their descendants may already have broader permissions.

Windows-only tests provision and verify a private root, then deliberately add an Everyone ACE and confirm verification fails. The engine installer must obtain the actual service/user SID, create a fresh root under a trusted parent, run this provisioning before creating database, journal, lock or credential-store files, and fail closed if verification fails. The PoC does not yet integrate this into a production installer or recursively repair existing trees. Windows CI execution remains required.
