PRAGMA foreign_keys = ON;

CREATE TABLE schema_migrations (
    version             INTEGER PRIMARY KEY CHECK (version > 0),
    name                TEXT NOT NULL UNIQUE CHECK (length(name) BETWEEN 1 AND 160),
    checksum            TEXT NOT NULL
                        CHECK (length(checksum) = 64 AND checksum NOT GLOB '*[^0-9a-f]*'),
    applied_at          INTEGER NOT NULL CHECK (applied_at > 0),
    engine_version      TEXT NOT NULL CHECK (length(engine_version) BETWEEN 1 AND 64)
);

CREATE TABLE engine_metadata (
    key                 TEXT PRIMARY KEY,
    value               TEXT NOT NULL,
    updated_at          INTEGER NOT NULL CHECK (updated_at > 0)
);

CREATE TABLE owners (
    owner_id            TEXT PRIMARY KEY,
    password_hash       TEXT NOT NULL,
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    updated_at          INTEGER NOT NULL CHECK (updated_at >= created_at),
    version             INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    event_sequence      INTEGER NOT NULL DEFAULT 0 CHECK (event_sequence >= 0)
);

CREATE TABLE sessions (
    session_id          TEXT PRIMARY KEY,
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    token_hash          TEXT NOT NULL UNIQUE,
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    last_seen_at        INTEGER NOT NULL CHECK (last_seen_at >= created_at),
    idle_expires_at     INTEGER NOT NULL CHECK (idle_expires_at >= created_at),
    absolute_expires_at INTEGER NOT NULL CHECK (absolute_expires_at >= idle_expires_at),
    revoked_at          INTEGER,
    rotated_from_session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
    CHECK (revoked_at IS NULL OR revoked_at >= created_at)
);
CREATE INDEX idx_sessions_owner_expiry
    ON sessions(owner_id, idle_expires_at, absolute_expires_at);
CREATE INDEX idx_sessions_active
    ON sessions(owner_id, revoked_at, absolute_expires_at);

CREATE TABLE connection_profiles (
    connection_id       TEXT PRIMARY KEY,
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    name                TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    protocol            TEXT NOT NULL CHECK (protocol IN ('ftp', 'ftps_explicit', 'sftp')),
    host                TEXT NOT NULL CHECK (length(host) BETWEEN 1 AND 253),
    port                INTEGER NOT NULL CHECK (port BETWEEN 1 AND 65535),
    username            TEXT NOT NULL CHECK (length(username) BETWEEN 1 AND 512),
    authentication_method TEXT NOT NULL,
    credential_ref      TEXT,
    host_trust_ref      TEXT,
    settings_json       TEXT NOT NULL DEFAULT '{}'
                        CHECK (json_valid(settings_json) AND json_type(settings_json) = 'object'),
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    updated_at          INTEGER NOT NULL CHECK (updated_at >= created_at),
    version             INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at          INTEGER,
    CHECK (deleted_at IS NULL OR deleted_at >= created_at),
    UNIQUE(owner_id, connection_id)
);
CREATE INDEX idx_connections_owner_updated
    ON connection_profiles(owner_id, deleted_at, updated_at DESC);
CREATE INDEX idx_connections_host
    ON connection_profiles(owner_id, host, port);

CREATE TABLE filesystem_roots (
    root_id             TEXT PRIMARY KEY,
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    display_name        TEXT NOT NULL CHECK (length(display_name) BETWEEN 1 AND 120),
    engine_path_ref     TEXT NOT NULL,
    permissions_json    TEXT NOT NULL
                        CHECK (json_valid(permissions_json) AND json_type(permissions_json) = 'object'),
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    updated_at          INTEGER NOT NULL CHECK (updated_at >= created_at),
    version             INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    disabled_at         INTEGER,
    CHECK (disabled_at IS NULL OR disabled_at >= created_at),
    UNIQUE(owner_id, display_name),
    UNIQUE(owner_id, root_id)
);
CREATE INDEX idx_roots_owner_enabled
    ON filesystem_roots(owner_id, disabled_at);

CREATE TABLE transfer_jobs (
    job_id              TEXT PRIMARY KEY,
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    operation           TEXT NOT NULL CHECK (operation IN ('copy')),
    source_kind         TEXT NOT NULL CHECK (source_kind IN ('local', 'remote')),
    source_root_id      TEXT REFERENCES filesystem_roots(root_id) ON DELETE RESTRICT,
    source_connection_id TEXT REFERENCES connection_profiles(connection_id) ON DELETE RESTRICT,
    source_relative_path TEXT NOT NULL,
    destination_kind    TEXT NOT NULL CHECK (destination_kind IN ('local', 'remote')),
    destination_root_id TEXT REFERENCES filesystem_roots(root_id) ON DELETE RESTRICT,
    destination_connection_id TEXT REFERENCES connection_profiles(connection_id) ON DELETE RESTRICT,
    destination_relative_path TEXT NOT NULL,
    direction           TEXT NOT NULL CHECK (direction IN ('upload', 'download')),
    conflict_policy     TEXT NOT NULL CHECK (conflict_policy IN ('ask', 'overwrite', 'skip', 'rename')),
    verification_policy TEXT NOT NULL CHECK (verification_policy IN ('none', 'size', 'checksum')),
    state               TEXT NOT NULL CHECK (state IN (
                            'QUEUED', 'VALIDATING', 'CONNECTING', 'TRANSFERRING',
                            'VERIFYING', 'FINALISING', 'COMPLETED', 'RETRY_WAIT',
                            'PAUSED', 'CANCEL_REQUESTED', 'CANCELLED', 'FAILED',
                            'NEEDS_ATTENTION'
                        )),
    state_reason        TEXT,
    state_version       INTEGER NOT NULL DEFAULT 1 CHECK (state_version > 0),
    current_attempt_id TEXT,
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    updated_at          INTEGER NOT NULL CHECK (updated_at >= created_at),
    completed_at        INTEGER,
    deleted_at          INTEGER,
    UNIQUE(owner_id, job_id),
    CHECK (
        (source_kind = 'local' AND source_root_id IS NOT NULL AND source_connection_id IS NULL)
        OR
        (source_kind = 'remote' AND source_root_id IS NULL AND source_connection_id IS NOT NULL)
    ),
    CHECK (
        (destination_kind = 'local' AND destination_root_id IS NOT NULL AND destination_connection_id IS NULL)
        OR
        (destination_kind = 'remote' AND destination_root_id IS NULL AND destination_connection_id IS NOT NULL)
    ),
    CHECK (
        (direction = 'upload' AND source_kind = 'local' AND destination_kind = 'remote')
        OR
        (direction = 'download' AND source_kind = 'remote' AND destination_kind = 'local')
    ),
    CHECK (source_relative_path <> '' AND destination_relative_path <> ''),
    CHECK (completed_at IS NULL OR completed_at >= created_at),
    CHECK (deleted_at IS NULL OR deleted_at >= created_at),
    FOREIGN KEY (job_id, current_attempt_id)
        REFERENCES transfer_attempts(job_id, attempt_id)
        DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY (owner_id, source_root_id)
        REFERENCES filesystem_roots(owner_id, root_id) ON DELETE RESTRICT,
    FOREIGN KEY (owner_id, destination_root_id)
        REFERENCES filesystem_roots(owner_id, root_id) ON DELETE RESTRICT,
    FOREIGN KEY (owner_id, source_connection_id)
        REFERENCES connection_profiles(owner_id, connection_id) ON DELETE RESTRICT,
    FOREIGN KEY (owner_id, destination_connection_id)
        REFERENCES connection_profiles(owner_id, connection_id) ON DELETE RESTRICT
);
CREATE INDEX idx_jobs_owner_state_updated
    ON transfer_jobs(owner_id, state, updated_at DESC);
CREATE INDEX idx_jobs_state_created
    ON transfer_jobs(state, created_at);
CREATE INDEX idx_jobs_current_attempt
    ON transfer_jobs(current_attempt_id);

CREATE TABLE transfer_attempts (
    attempt_id          TEXT PRIMARY KEY,
    job_id              TEXT NOT NULL REFERENCES transfer_jobs(job_id) ON DELETE RESTRICT,
    attempt_number      INTEGER NOT NULL CHECK (attempt_number > 0),
    state               TEXT NOT NULL CHECK (state IN (
                            'VALIDATING', 'CONNECTING', 'TRANSFERRING', 'VERIFYING',
                            'FINALISING', 'COMPLETED', 'RETRY_WAIT', 'PAUSED',
                            'CANCEL_REQUESTED', 'CANCELLED', 'FAILED', 'NEEDS_ATTENTION'
                        )),
    started_at          INTEGER NOT NULL CHECK (started_at > 0),
    ended_at            INTEGER,
    bytes_confirmed     INTEGER NOT NULL DEFAULT 0 CHECK (bytes_confirmed >= 0),
    bytes_read          INTEGER NOT NULL DEFAULT 0 CHECK (bytes_read >= 0),
    bytes_written       INTEGER NOT NULL DEFAULT 0 CHECK (bytes_written >= 0),
    total_bytes         INTEGER CHECK (total_bytes IS NULL OR total_bytes >= 0),
    source_identity_json TEXT CHECK (source_identity_json IS NULL OR
                            (json_valid(source_identity_json) AND json_type(source_identity_json) = 'object')),
    staging_identity_json TEXT CHECK (staging_identity_json IS NULL OR
                            (json_valid(staging_identity_json) AND json_type(staging_identity_json) = 'object')),
    verification_json  TEXT CHECK (verification_json IS NULL OR
                            (json_valid(verification_json) AND json_type(verification_json) = 'object')),
    finalisation_json  TEXT CHECK (finalisation_json IS NULL OR
                            (json_valid(finalisation_json) AND json_type(finalisation_json) = 'object')),
    failure_code        TEXT,
    failure_detail_redacted TEXT,
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    UNIQUE(job_id, attempt_number),
    UNIQUE(job_id, attempt_id),
    CHECK (ended_at IS NULL OR ended_at >= started_at)
);
CREATE INDEX idx_attempts_job_number
    ON transfer_attempts(job_id, attempt_number DESC);

CREATE TABLE worker_leases (
    lease_id            TEXT PRIMARY KEY,
    job_id              TEXT NOT NULL REFERENCES transfer_jobs(job_id) ON DELETE RESTRICT,
    attempt_id          TEXT NOT NULL REFERENCES transfer_attempts(attempt_id) ON DELETE RESTRICT,
    worker_id           TEXT NOT NULL,
    generation          INTEGER NOT NULL CHECK (generation > 0),
    token_hash          TEXT NOT NULL,
    issued_at           INTEGER NOT NULL CHECK (issued_at > 0),
    expires_at          INTEGER NOT NULL CHECK (expires_at > issued_at),
    last_heartbeat_at   INTEGER,
    released_at         INTEGER,
    revoked_at          INTEGER,
    release_reason      TEXT,
    UNIQUE(job_id, generation),
    UNIQUE(lease_id, job_id, attempt_id),
    FOREIGN KEY (job_id, attempt_id)
        REFERENCES transfer_attempts(job_id, attempt_id) ON DELETE RESTRICT,
    CHECK (last_heartbeat_at IS NULL OR last_heartbeat_at >= issued_at),
    CHECK (released_at IS NULL OR released_at >= issued_at),
    CHECK (revoked_at IS NULL OR revoked_at >= issued_at)
);
CREATE UNIQUE INDEX idx_one_current_lease_per_job
    ON worker_leases(job_id)
    WHERE released_at IS NULL AND revoked_at IS NULL;
CREATE INDEX idx_leases_expiry
    ON worker_leases(expires_at, revoked_at, released_at);
CREATE INDEX idx_leases_worker
    ON worker_leases(worker_id, released_at, revoked_at);

CREATE TABLE transfer_checkpoints (
    checkpoint_id       TEXT PRIMARY KEY,
    job_id              TEXT NOT NULL REFERENCES transfer_jobs(job_id) ON DELETE RESTRICT,
    attempt_id          TEXT NOT NULL REFERENCES transfer_attempts(attempt_id) ON DELETE RESTRICT,
    lease_id            TEXT NOT NULL REFERENCES worker_leases(lease_id) ON DELETE RESTRICT,
    sequence            INTEGER NOT NULL CHECK (sequence > 0),
    confirmed_offset    INTEGER NOT NULL CHECK (confirmed_offset >= 0),
    source_identity_json TEXT CHECK (source_identity_json IS NULL OR
                            (json_valid(source_identity_json) AND json_type(source_identity_json) = 'object')),
    staging_identity_json TEXT CHECK (staging_identity_json IS NULL OR
                            (json_valid(staging_identity_json) AND json_type(staging_identity_json) = 'object')),
    resume_capability   TEXT NOT NULL CHECK (resume_capability IN ('none', 'protocol_offset', 'verified_staging')),
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    UNIQUE(attempt_id, sequence),
    FOREIGN KEY (job_id, attempt_id)
        REFERENCES transfer_attempts(job_id, attempt_id) ON DELETE RESTRICT,
    FOREIGN KEY (lease_id, job_id, attempt_id)
        REFERENCES worker_leases(lease_id, job_id, attempt_id) ON DELETE RESTRICT
);
CREATE INDEX idx_checkpoints_latest
    ON transfer_checkpoints(attempt_id, sequence DESC);

CREATE TABLE job_commands (
    command_id          TEXT PRIMARY KEY,
    job_id              TEXT NOT NULL REFERENCES transfer_jobs(job_id) ON DELETE RESTRICT,
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    command_type        TEXT NOT NULL CHECK (command_type IN (
                            'pause', 'resume', 'cancel', 'retry', 'resolve_conflict'
                        )),
    idempotency_key     TEXT NOT NULL,
    expected_state_version INTEGER NOT NULL CHECK (expected_state_version > 0),
    status              TEXT NOT NULL CHECK (status IN (
                            'ACCEPTED', 'DISPATCHED', 'ACKNOWLEDGED', 'REJECTED', 'TIMED_OUT'
                        )),
    requested_at        INTEGER NOT NULL CHECK (requested_at > 0),
    acknowledged_at     INTEGER,
    result_code         TEXT,
    result_detail_redacted TEXT,
    UNIQUE(owner_id, command_type, idempotency_key),
    FOREIGN KEY (owner_id, job_id)
        REFERENCES transfer_jobs(owner_id, job_id) ON DELETE RESTRICT,
    CHECK (acknowledged_at IS NULL OR acknowledged_at >= requested_at)
);
CREATE INDEX idx_commands_job_requested
    ON job_commands(job_id, requested_at DESC);

CREATE TABLE engine_events (
    event_id            TEXT PRIMARY KEY,
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    stream_sequence     INTEGER NOT NULL CHECK (stream_sequence > 0),
    schema_version      INTEGER NOT NULL DEFAULT 1 CHECK (schema_version > 0),
    event_type          TEXT NOT NULL,
    resource_type       TEXT,
    resource_id         TEXT,
    resource_version    INTEGER,
    payload_json        TEXT NOT NULL
                        CHECK (json_valid(payload_json) AND json_type(payload_json) = 'object'),
    occurred_at         INTEGER NOT NULL CHECK (occurred_at > 0),
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    UNIQUE(owner_id, stream_sequence),
    UNIQUE(owner_id, event_id),
    CHECK (
        (resource_type IS NULL AND resource_id IS NULL AND resource_version IS NULL)
        OR
        (resource_type IS NOT NULL AND resource_id IS NOT NULL AND resource_version > 0)
    )
);
CREATE INDEX idx_engine_events_stream
    ON engine_events(owner_id, stream_sequence);
CREATE INDEX idx_engine_events_resource
    ON engine_events(owner_id, resource_type, resource_id, resource_version);

CREATE TABLE job_events (
    event_id            TEXT NOT NULL,
    owner_id            TEXT NOT NULL,
    job_id              TEXT NOT NULL,
    attempt_id          TEXT,
    job_sequence        INTEGER NOT NULL CHECK (job_sequence > 0),
    PRIMARY KEY(owner_id, event_id),
    UNIQUE(job_id, job_sequence),
    FOREIGN KEY (owner_id, event_id)
        REFERENCES engine_events(owner_id, event_id) ON DELETE RESTRICT,
    FOREIGN KEY (owner_id, job_id)
        REFERENCES transfer_jobs(owner_id, job_id) ON DELETE RESTRICT,
    FOREIGN KEY (job_id, attempt_id)
        REFERENCES transfer_attempts(job_id, attempt_id) ON DELETE RESTRICT
);
CREATE INDEX idx_job_events_job_sequence
    ON job_events(job_id, job_sequence);
CREATE INDEX idx_job_events_owner_job
    ON job_events(owner_id, job_id, job_sequence);

CREATE TABLE event_outbox (
    outbox_id           TEXT PRIMARY KEY,
    event_id            TEXT NOT NULL UNIQUE REFERENCES engine_events(event_id) ON DELETE RESTRICT,
    published_at        INTEGER,
    attempt_count       INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    next_attempt_at     INTEGER,
    created_at          INTEGER NOT NULL CHECK (created_at > 0)
);
CREATE INDEX idx_outbox_pending
    ON event_outbox(published_at, next_attempt_at, created_at);

CREATE TABLE api_idempotency (
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    scope               TEXT NOT NULL,
    idempotency_key     TEXT NOT NULL,
    request_hash        TEXT NOT NULL,
    response_status     INTEGER,
    response_body       TEXT CHECK (response_body IS NULL OR json_valid(response_body)),
    resource_id         TEXT,
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    expires_at          INTEGER NOT NULL CHECK (expires_at > created_at),
    PRIMARY KEY(owner_id, scope, idempotency_key)
);
CREATE INDEX idx_idempotency_expiry
    ON api_idempotency(expires_at);

CREATE TABLE audit_events (
    audit_id            TEXT PRIMARY KEY,
    owner_id            TEXT REFERENCES owners(owner_id) ON DELETE RESTRICT,
    actor_type          TEXT NOT NULL CHECK (actor_type IN ('owner', 'engine', 'worker', 'system')),
    action              TEXT NOT NULL,
    resource_type       TEXT,
    resource_id         TEXT,
    outcome             TEXT NOT NULL CHECK (outcome IN ('success', 'failure', 'denied')),
    redacted_detail_json TEXT NOT NULL DEFAULT '{}'
                        CHECK (json_valid(redacted_detail_json) AND json_type(redacted_detail_json) = 'object'),
    created_at          INTEGER NOT NULL CHECK (created_at > 0)
);
CREATE INDEX idx_audit_created
    ON audit_events(created_at DESC);
CREATE INDEX idx_audit_resource
    ON audit_events(resource_type, resource_id, created_at DESC);

CREATE TABLE owner_settings (
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    setting_key         TEXT NOT NULL,
    value_json          TEXT NOT NULL CHECK (json_valid(value_json)),
    updated_at          INTEGER NOT NULL CHECK (updated_at > 0),
    version             INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    PRIMARY KEY(owner_id, setting_key)
);

CREATE TABLE engine_settings (
    setting_key         TEXT PRIMARY KEY,
    value_json          TEXT NOT NULL CHECK (json_valid(value_json)),
    updated_at          INTEGER NOT NULL CHECK (updated_at > 0),
    version             INTEGER NOT NULL DEFAULT 1 CHECK (version > 0)
);
