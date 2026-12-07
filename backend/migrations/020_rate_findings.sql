CREATE TABLE chapter_rate_reviews (
    chapter text PRIMARY KEY REFERENCES source_chapters(code),
    ar_coefficients double precision[] NOT NULL CHECK(cardinality(ar_coefficients)=2),
    threshold double precision NOT NULL CHECK(threshold>0),
    reference_rows integer NOT NULL CHECK(reference_rows>=20),
    training_digest text NOT NULL CHECK(length(training_digest)=64)
);
CREATE TABLE timing_findings (
    chapter text NOT NULL REFERENCES chapter_rate_reviews(chapter),
    seq smallint NOT NULL,
    expected_wps double precision NOT NULL, observed_wps double precision NOT NULL,
    residual_wps double precision NOT NULL, anomaly boolean NOT NULL,
    PRIMARY KEY(chapter,seq), FOREIGN KEY(chapter,seq) REFERENCES reading_windows(chapter,seq)
);
