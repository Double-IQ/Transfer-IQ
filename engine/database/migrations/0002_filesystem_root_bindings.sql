-- Private engine-side binding for an owner-approved local filesystem root.
-- canonical_path is never returned by the API; root_id remains the public opaque handle.
CREATE TABLE filesystem_root_bindings (
    root_id         TEXT PRIMARY KEY REFERENCES filesystem_roots(root_id) ON DELETE RESTRICT,
    owner_id        TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    canonical_path  TEXT NOT NULL,
    device_id       INTEGER NOT NULL,
    inode_id        INTEGER NOT NULL,
    created_at      INTEGER NOT NULL CHECK (created_at > 0),
    disabled_at     INTEGER,
    FOREIGN KEY (owner_id, root_id)
        REFERENCES filesystem_roots(owner_id, root_id) ON DELETE RESTRICT,
    CHECK (disabled_at IS NULL OR disabled_at >= created_at)
);
CREATE INDEX idx_root_bindings_owner
    ON filesystem_root_bindings(owner_id, disabled_at);
