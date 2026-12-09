-- Per-peer login throttling stores only a one-way digest of the peer address.
CREATE TABLE auth_login_throttles (
    peer_hash TEXT PRIMARY KEY
        CHECK (length(peer_hash) = 64 AND peer_hash NOT GLOB '*[^0-9a-f]*'),
    window_started_at INTEGER NOT NULL CHECK (window_started_at > 0),
    failure_count INTEGER NOT NULL CHECK (failure_count >= 0),
    blocked_until INTEGER NOT NULL DEFAULT 0 CHECK (blocked_until >= 0)
);
