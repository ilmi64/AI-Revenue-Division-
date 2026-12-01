-- Commission deliberately in a private, separate, company-local SQLite database.
CREATE TABLE coding_handoff_clock (
    company_id TEXT PRIMARY KEY CHECK(company_id = 'ai_revenue'),
    last_seen INTEGER NOT NULL CHECK(last_seen >= 0)
);
INSERT INTO coding_handoff_clock VALUES ('ai_revenue', 0);
CREATE TABLE coding_handoff_receipt (
    request_reference TEXT PRIMARY KEY NOT NULL,
    nonce TEXT UNIQUE NOT NULL,
    evidence BLOB NOT NULL,
    evidence_sha256 TEXT NOT NULL
);
