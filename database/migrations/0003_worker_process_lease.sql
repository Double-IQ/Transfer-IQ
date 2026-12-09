-- Singleton process lease prevents duplicate queue workers from competing for jobs.
CREATE TABLE worker_process_lease (
    singleton_id INTEGER PRIMARY KEY CHECK (singleton_id = 1),
    worker_id TEXT NOT NULL CHECK (length(worker_id) BETWEEN 1 AND 160),
    token_hash TEXT NOT NULL CHECK (length(token_hash) = 64 AND token_hash NOT GLOB '*[^0-9a-f]*'),
    acquired_at INTEGER NOT NULL CHECK (acquired_at > 0),
    heartbeat_at INTEGER NOT NULL CHECK (heartbeat_at >= acquired_at),
    expires_at INTEGER NOT NULL CHECK (expires_at > heartbeat_at)
);
