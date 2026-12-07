CREATE TABLE correction_tickets (
    edit text PRIMARY KEY REFERENCES synthetic_edits(code),
    ticket_ref text NOT NULL UNIQUE, verified_grant text NOT NULL,
    source_vault text NOT NULL REFERENCES original_retention(vault_slip),
    manifest_sha256 text NOT NULL CHECK(length(manifest_sha256)=64),
    details jsonb NOT NULL, approved_by text NOT NULL REFERENCES users(username),
    FOREIGN KEY(edit,verified_grant) REFERENCES synthetic_grants(edit,ref)
);
