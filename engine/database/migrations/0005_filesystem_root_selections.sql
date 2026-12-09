-- Short-lived, owner-bound native directory-picker capabilities.
CREATE TABLE filesystem_root_selections (
    selection_hash TEXT PRIMARY KEY
        CHECK (length(selection_hash) = 64 AND selection_hash NOT GLOB '*[^0-9a-f]*'),
    owner_id TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE CASCADE,
    canonical_path TEXT NOT NULL,
    device_id INTEGER NOT NULL,
    inode_id INTEGER NOT NULL,
    created_at INTEGER NOT NULL CHECK (created_at > 0),
    expires_at INTEGER NOT NULL CHECK (expires_at > created_at),
    consumed_at INTEGER
);
CREATE INDEX idx_filesystem_root_selections_owner_expiry
    ON filesystem_root_selections(owner_id, expires_at);
