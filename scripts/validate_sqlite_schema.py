#!/usr/bin/env python3
"""Execute and smoke-test the proposed TransferIQ SQLite baseline schema.

The README remains the master design document. This check requires the
executable migration to match its fenced SQL block exactly, then validates
the DDL and durable event-sequence transaction in an isolated in-memory DB.
"""
from pathlib import Path
import sqlite3
import sys


ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
MIGRATION = ROOT / "database" / "migrations" / "0001_initial_schema.sql"


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def require(condition: bool, message: str) -> None:
    if not condition:
        fail(message)


def read_master_ddl() -> str:
    text = README.read_text(encoding="utf-8")
    heading = text.find("##### 1. Baseline migration: core schema")
    require(heading >= 0, "Could not find baseline migration heading in README")
    fence_start = text.find("```sql", heading)
    require(fence_start >= 0, "Could not find baseline SQL fence in README")
    content_start = fence_start + len("```sql")
    fence_end = text.find("```", content_start)
    require(fence_end >= 0, "Could not find end of baseline SQL fence in README")
    return text[content_start:fence_end].strip() + "\n"



def expect_integrity_error(db: sqlite3.Connection, sql: str, params: tuple, label: str) -> None:
    try:
        db.execute(sql, params)
    except sqlite3.IntegrityError:
        return
    fail(f"Expected SQLite integrity rejection: {label}")


def main() -> None:
    require(MIGRATION.exists(), "Baseline migration file is missing")
    master_ddl = read_master_ddl()
    migration_ddl = MIGRATION.read_text(encoding="utf-8")
    require(migration_ddl == master_ddl,
            "Executable migration differs from the master README SQL block")

    require(sqlite3.sqlite_version_info >= (3, 38, 0),
            f"SQLite 3.38+ required; found {sqlite3.sqlite_version}")

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        db.executescript(migration_ddl)
        require(db.execute("PRAGMA foreign_keys").fetchone()[0] == 1,
                "Foreign-key enforcement is not enabled")

        tables = {
            row["name"]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        for table in (
            "schema_migrations", "engine_metadata", "owners", "sessions",
            "connection_profiles", "transfer_jobs", "transfer_attempts",
            "worker_leases", "engine_events", "job_events", "event_outbox",
            "api_idempotency", "audit_events",
        ):
            require(table in tables, f"Expected schema table is missing: {table}")

        migration_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(schema_migrations)")
        }
        require(migration_columns == {
            "version", "name", "checksum", "applied_at", "engine_version"
        }, "schema_migrations must record version, name, checksum, applied time and engine version")
        db.execute(
            """INSERT INTO schema_migrations
               (version, name, checksum, applied_at, engine_version)
               VALUES (?, ?, ?, ?, ?)""",
            (1, "0001_initial_schema.sql", "a" * 64, 1, "0.1.0-test"),
        )
        expect_integrity_error(
            db,
            """INSERT INTO schema_migrations
               (version, name, checksum, applied_at, engine_version)
               VALUES (?, ?, ?, ?, ?)""",
            (1, "0001_duplicate.sql", "b" * 64, 2, "0.1.0-test"),
            "duplicate migration version",
        )
        expect_integrity_error(
            db,
            """INSERT INTO schema_migrations
               (version, name, checksum, applied_at, engine_version)
               VALUES (?, ?, ?, ?, ?)""",
            (2, "0001_initial_schema.sql", "c" * 64, 2, "0.1.0-test"),
            "duplicate migration filename",
        )
        expect_integrity_error(
            db,
            """INSERT INTO schema_migrations
               (version, name, checksum, applied_at, engine_version)
               VALUES (?, ?, ?, ?, ?)""",
            (2, "0002_bad_checksum.sql", "not-a-sha256", 2, "0.1.0-test"),
            "invalid migration checksum format",
        )

        owner_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(owners)")
        }
        require("event_sequence" in owner_columns,
                "owners.event_sequence is required for durable stream cursors")

        # A committed resource event and its outbox row must advance the
        # owner's sequence atomically.
        db.execute(
            """INSERT INTO owners
               (owner_id, password_hash, created_at, updated_at, version, event_sequence)
               VALUES (?, ?, ?, ?, ?, ?)""",
            ("owner_test_0001", "test-only-password-hash", 1, 1, 1, 0),
        )
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "UPDATE owners SET event_sequence = event_sequence + 1 WHERE owner_id = ?",
            ("owner_test_0001",),
        )
        sequence = db.execute(
            "SELECT event_sequence FROM owners WHERE owner_id = ?",
            ("owner_test_0001",),
        ).fetchone()[0]
        require(sequence == 1, "First durable event sequence must be 1")
        db.execute(
            """INSERT INTO engine_events
               (event_id, owner_id, stream_sequence, schema_version, event_type,
                resource_type, resource_id, resource_version, payload_json,
                occurred_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ("event_test_0001", "owner_test_0001", sequence, 1,
             "engine.status", None, None, None, "{}", 1, 1),
        )
        db.execute(
            """INSERT INTO event_outbox
               (outbox_id, event_id, published_at, attempt_count, next_attempt_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            ("outbox_test_0001", "event_test_0001", None, 0, None, 1),
        )
        db.commit()

        # A failed transaction must roll back both the event and sequence.
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "UPDATE owners SET event_sequence = event_sequence + 1 WHERE owner_id = ?",
            ("owner_test_0001",),
        )
        rolled_back_sequence = db.execute(
            "SELECT event_sequence FROM owners WHERE owner_id = ?",
            ("owner_test_0001",),
        ).fetchone()[0]
        db.execute(
            """INSERT INTO engine_events
               (event_id, owner_id, stream_sequence, schema_version, event_type,
                resource_type, resource_id, resource_version, payload_json,
                occurred_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ("event_test_rollback", "owner_test_0001", rolled_back_sequence, 1,
             "engine.status", None, None, None, "{}", 2, 2),
        )
        db.rollback()
        final_sequence = db.execute(
            "SELECT event_sequence FROM owners WHERE owner_id = ?",
            ("owner_test_0001",),
        ).fetchone()[0]
        event_count = db.execute("SELECT COUNT(*) FROM engine_events").fetchone()[0]
        require(final_sequence == 1 and event_count == 1,
                "Rollback left an event or created a durable cursor gap")

        # Owner scoping is enforced by the composite event/job foreign keys,
        # not merely by application query conventions. Insert a second owner
        # and prove that an event belonging to owner A cannot be indexed
        # against a job belonging to owner B. The actual job fixture is added
        # in the next schema-test increment; here, verify the event-side
        # composite key itself is present and unique in SQLite's FK metadata.
        job_event_fks = db.execute("PRAGMA foreign_key_list(job_events)").fetchall()
        fk_pairs = {(row["table"], row["from"], row["to"]) for row in job_event_fks}
        require(("engine_events", "owner_id", "owner_id") in fk_pairs
                and ("engine_events", "event_id", "event_id") in fk_pairs,
                "job_events must bind event_id to its matching owner")
        require(("transfer_jobs", "owner_id", "owner_id") in fk_pairs
                and ("transfer_jobs", "job_id", "job_id") in fk_pairs,
                "job_events must bind job_id to its matching owner")

        # Build two complete owner-scoped transfer fixtures. The job row is
        # inserted before its attempt; current_attempt_id is then set after
        # the attempt exists, exercising the deferred circular relationship.
        db.executemany(
            """INSERT INTO owners
               (owner_id, password_hash, created_at, updated_at, version, event_sequence)
               VALUES (?, ?, ?, ?, ?, ?)""",
            [("owner_test_0002", "test-only-hash", 1, 1, 1, 0)],
        )
        for owner, root, connection in (
            ("owner_test_0001", "root_test_0001", "conn_test_0001"),
            ("owner_test_0002", "root_test_0002", "conn_test_0002"),
        ):
            db.execute(
                """INSERT INTO filesystem_roots
                   (root_id, owner_id, display_name, engine_path_ref,
                    permissions_json, created_at, updated_at, version)
                   VALUES (?, ?, ?, ?, '{}', 1, 1, 1)""",
                (root, owner, "Test root", "os-ref-" + owner),
            )
            db.execute(
                """INSERT INTO connection_profiles
                   (connection_id, owner_id, name, protocol, host, port,
                    username, authentication_method, settings_json,
                    created_at, updated_at, version)
                   VALUES (?, ?, 'Test remote', 'sftp', 'example.invalid',
                           22, 'test', 'password', '{}', 1, 1, 1)""",
                (connection, owner),
            )
        for owner, job, root, connection, attempt in (
            ("owner_test_0001", "job_test_0001", "root_test_0001",
             "conn_test_0001", "attempt_test_0001"),
            ("owner_test_0002", "job_test_0002", "root_test_0002",
             "conn_test_0002", "attempt_test_0002"),
        ):
            db.execute(
                """INSERT INTO transfer_jobs
                   (job_id, owner_id, operation, source_kind, source_root_id,
                    source_relative_path, destination_kind, destination_connection_id,
                    destination_relative_path, direction, conflict_policy,
                    verification_policy, state, current_attempt_id,
                    created_at, updated_at)
                   VALUES (?, ?, 'copy', 'local', ?, 'source.bin', 'remote',
                           ?, 'destination.bin', 'upload', 'ask', 'size',
                           'QUEUED', NULL, 1, 1)""",
                (job, owner, root, connection),
            )
            db.execute(
                """INSERT INTO transfer_attempts
                   (attempt_id, job_id, attempt_number, state, started_at, created_at)
                   VALUES (?, ?, 1, 'VALIDATING', 1, 1)""",
                (attempt, job),
            )
            db.execute(
                "UPDATE transfer_jobs SET current_attempt_id = ? WHERE job_id = ?",
                (attempt, job),
            )

        # Add a transfer-scoped canonical event for owner 1 and its index row.
        db.execute(
            """INSERT INTO engine_events
               (event_id, owner_id, stream_sequence, schema_version, event_type,
                resource_type, resource_id, resource_version, payload_json,
                occurred_at, created_at)
               VALUES ('event_job_0001', 'owner_test_0001', 2, 1,
                       'transfer.created', 'transfer', 'job_test_0001', 1,
                       '{}', 2, 2)"""
        )
        db.execute(
            """INSERT INTO job_events
               (event_id, owner_id, job_id, attempt_id, job_sequence)
               VALUES ('event_job_0001', 'owner_test_0001',
                       'job_test_0001', 'attempt_test_0001', 1)"""
        )

        for event_id, sequence in (("event_job_bad_owner", 3),
                                    ("event_job_bad_attempt", 4)):
            db.execute(
                """INSERT INTO engine_events
                   (event_id, owner_id, stream_sequence, schema_version, event_type,
                    resource_type, resource_id, resource_version, payload_json,
                    occurred_at, created_at)
                   VALUES (?, 'owner_test_0001', ?, 1, 'transfer.test',
                           'transfer', 'job_test_0001', 1, '{}', ?, ?)""",
                (event_id, sequence, sequence, sequence),
            )
        expect_integrity_error(
            db,
            """INSERT INTO job_events
               (event_id, owner_id, job_id, attempt_id, job_sequence)
               VALUES ('event_job_bad_owner', 'owner_test_0001',
                       'job_test_0002', 'attempt_test_0002', 1)""",
            (), "cross-owner canonical event attached to another owner's job",
        )
        expect_integrity_error(
            db,
            """INSERT INTO job_events
               (event_id, owner_id, job_id, attempt_id, job_sequence)
               VALUES ('event_job_bad_attempt', 'owner_test_0001',
                       'job_test_0001', 'attempt_test_0002', 2)""",
            (), "job event references an attempt belonging to another job",
        )

        # A lease must bind to the same job/attempt pair; the partial unique
        # index must prevent two unreleased, unrevoked leases for one job.
        db.execute(
            """INSERT INTO worker_leases
               (lease_id, job_id, attempt_id, worker_id, generation,
                token_hash, issued_at, expires_at)
               VALUES ('lease_test_0001', 'job_test_0001',
                       'attempt_test_0001', 'worker_test_0001', 1,
                       'test-hash-1', 1, 100)"""
        )
        expect_integrity_error(
            db,
            """INSERT INTO worker_leases
               (lease_id, job_id, attempt_id, worker_id, generation,
                token_hash, issued_at, expires_at)
               VALUES ('lease_test_bad', 'job_test_0001',
                       'attempt_test_0002', 'worker_test_0002', 2,
                       'test-hash-bad', 1, 100)""",
            (), "worker lease references an attempt from another job",
        )
        expect_integrity_error(
            db,
            """INSERT INTO worker_leases
               (lease_id, job_id, attempt_id, worker_id, generation,
                token_hash, issued_at, expires_at)
               VALUES ('lease_test_duplicate', 'job_test_0001',
                       'attempt_test_0001', 'worker_test_0002', 2,
                       'test-hash-2', 1, 100)""",
            (), "two active leases exist for one job",
        )
        db.execute(
            "UPDATE worker_leases SET released_at = 2 WHERE lease_id = 'lease_test_0001'"
        )
        db.execute(
            """INSERT INTO worker_leases
               (lease_id, job_id, attempt_id, worker_id, generation,
                token_hash, issued_at, expires_at)
               VALUES ('lease_test_0002', 'job_test_0001',
                       'attempt_test_0001', 'worker_test_0002', 2,
                       'test-hash-2', 3, 100)"""
        )

        # Restrictive ownership references must stop deleting an owner while
        # durable transfer history still belongs to it.
        expect_integrity_error(
            db, "DELETE FROM owners WHERE owner_id = ?",
            ("owner_test_0001",), "owner deletion with retained transfer history",
        )

        require(not db.execute("PRAGMA foreign_key_check").fetchall(),
                "Foreign-key check reported violations")
        require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                "SQLite integrity_check did not return ok")

        print("PASS: migration matches the master README SQL exactly.")
        print(f"PASS: SQLite {sqlite3.sqlite_version} created all expected tables.")
        print("PASS: migration ledger enforces unique versions/names and lowercase SHA-256 checksums.")
        print("PASS: foreign keys and integrity checks are clean.")
        print("PASS: event sequence, engine event and outbox commit atomically.")
        print("PASS: rollback leaves neither a phantom event nor a sequence gap.")
        print("PASS: deferred job/attempt references and owner-scoped transfer fixtures are valid.")
        print("PASS: cross-owner events and mismatched job/attempt references are rejected.")
        print("PASS: leases enforce job/attempt pairing and one active lease per job.")
        print("PASS: retained transfer history prevents accidental owner deletion.")
        print("NOTE: This validates schema mechanics, not application-level migrations or runtime security.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
