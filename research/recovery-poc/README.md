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
- Injected interruption before pointer replacement retains the old database; interruption after replacement recovers the new database.\n- Candidate identity is journalled before the verified version directory is published; recovery discards a digest-matching candidate that was published but never activated.\n- A SQLite Online Backup API snapshot taken from a WAL-mode source can be promoted as a standalone database without carrying source WAL/SHM sidecars.
- Candidates are copied into unique staging directories, verified, and renamed into immutable version directories before pointer publication.\n- Recovery removes orphaned staging directories and unpublished atomic-metadata temporary files only after verifying the active database.\n- Killing a child process during candidate copying leaves the old active database recoverable; startup removes the abandoned partial staging directory.\n- Killing a child process immediately after the verified version directory is published leaves the old database active; recovery validates and removes the unactivated candidate.\n- Active database resolution rejects symlinked version directories and database files.\n- Corrupt candidates, malformed version identifiers, invalid journal digests and active-pointer digest tampering are rejected.

## Run

Python 3.10+:

```sh
python -m pip install -r research/recovery-poc/requirements.txt
python -m pytest -q research/recovery-poc/tests
```

GitHub Actions runs the suite on Windows, Ubuntu and macOS. Record the runner OS and Python version with results.

## Interpretation

A passing test demonstrates only the tested OS/Python/filesystem combination. The promotion experiment is a first crash-recovery model, not proof of power-loss durability or universal filesystem semantics. Staging interruption is represented by an orphaned partial directory; the recovery path verifies the active database before deleting such staging debris. A process-local handle-registry experiment now demonstrates that an open SQLite connection remains attached to its original versioned database after the active pointer changes: the old connection can still commit to the retired generation while new clients resolve the new generation. The registry blocks new opens, waits for registered handles to close with a bounded timeout, and permits promotion only inside its quiesced window. A timeout fails closed and reopens normal handle admission. The test also confirms that an uncheckpointed WAL sidecar belongs to the old database path. This registry is deliberately process-local: it cannot see connections opened outside it or in another process, so it is not sufficient for a production engine. The real restore coordinator must stop and fence every worker, acquire the engine-wide OS lock, close all database handles across processes, and only then perform the offline swap. Never delete or independently move WAL/SHM files while a connection may still be using them. Two subprocess tests now exercise the gap directly: a live worker can write to the retired database after pointer replacement, while a cooperative worker shutdown closes the connection and checkpoints WAL before promotion. The expanded 29-test suite passed on Ubuntu in Actions run 46865326653; Ubuntu and Windows passed the expanded suite in run 46865326653; macOS remains queued. Cross-platform worker/sidecar behaviour is not yet accepted. It does not establish credential recovery, encryption, application-level migration correctness, or safe live-process restore. Windows directory durability differs from POSIX and requires additional platform-specific verification. Those remain separate experiments. The next test must exercise worker-process shutdown and engine-wide lock ownership around WAL/SHM cleanup and restore, rather than treating the in-process registry as a global barrier.

The lock implementation uses `fcntl.flock` on POSIX and a one-byte `msvcrt.locking` region on Windows. The handle remains open for the lock lifetime. Metadata is intentionally not used to decide lock ownership. This is a candidate primitive, not a final library decision.

Never point this prototype at a production database or expose it as a service.
