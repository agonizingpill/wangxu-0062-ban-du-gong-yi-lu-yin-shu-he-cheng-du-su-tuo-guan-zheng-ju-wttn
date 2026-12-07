CREATE TABLE reading_editions (
    code text PRIMARY KEY, title text NOT NULL, voice_style text NOT NULL
);
CREATE TABLE source_chapters (
    code text PRIMARY KEY, edition text NOT NULL REFERENCES reading_editions(code),
    chapter_no integer NOT NULL CHECK(chapter_no>0),
    phase text NOT NULL DEFAULT 'draft' CHECK(phase IN ('draft','queued','reviewed')),
    UNIQUE(edition,chapter_no)
);
CREATE TABLE reading_windows (
    chapter text NOT NULL REFERENCES source_chapters(code), seq smallint NOT NULL CHECK(seq>0),
    source_ref text NOT NULL, source_sha256 text NOT NULL CHECK(length(source_sha256)=64),
    source_from_ms integer NOT NULL CHECK(source_from_ms>=0),
    source_to_ms integer NOT NULL CHECK(source_to_ms>source_from_ms),
    word_count integer NOT NULL CHECK(word_count>0),
    PRIMARY KEY(chapter,seq)
);
CREATE TABLE audited_reference_takes (
    code text PRIMARY KEY, edition text NOT NULL REFERENCES reading_editions(code),
    rate_words_sec double precision[] NOT NULL CHECK(cardinality(rate_words_sec) BETWEEN 10 AND 100)
);
