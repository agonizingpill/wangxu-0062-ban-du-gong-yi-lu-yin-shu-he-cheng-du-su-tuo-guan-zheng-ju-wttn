CREATE TABLE synthetic_edits (
    code text PRIMARY KEY, chapter text NOT NULL, seq smallint NOT NULL,
    proposed_clip text NOT NULL UNIQUE, proposed_sha256 text NOT NULL UNIQUE CHECK(length(proposed_sha256)=64),
    rendered_ms integer NOT NULL CHECK(rendered_ms>0),
    FOREIGN KEY(chapter,seq) REFERENCES timing_findings(chapter,seq)
);
CREATE TABLE original_retention (
    edit text PRIMARY KEY REFERENCES synthetic_edits(code), vault_slip text NOT NULL UNIQUE,
    source_ref text NOT NULL, source_sha256 text NOT NULL CHECK(length(source_sha256)=64),
    from_ms integer NOT NULL, to_ms integer NOT NULL CHECK(to_ms>from_ms),
    verified_by text NOT NULL REFERENCES users(username)
);
CREATE TABLE synthetic_grants (
    ref text PRIMARY KEY, edit text NOT NULL REFERENCES synthetic_edits(code),
    rights_receipt text NOT NULL UNIQUE, granted_by text NOT NULL REFERENCES users(username),
    revoked_by text REFERENCES users(username),
    UNIQUE(edit,ref)
);
