-- migrate:up
CREATE SCHEMA conversation;

CREATE TABLE conversation.transcript (
    id         text        PRIMARY KEY CHECK (length(trim(id)) > 0),
    owner      text        NOT NULL CHECK (length(trim(owner)) > 0),
    title      text        NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    outcome    text
);

CREATE INDEX transcript_owner_recent ON conversation.transcript (owner, updated_at DESC);
CREATE INDEX transcript_updated ON conversation.transcript (updated_at);

CREATE TABLE conversation.exchange (
    id            bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transcript_id text        NOT NULL REFERENCES conversation.transcript (id) ON DELETE CASCADE,
    request       text        NOT NULL,
    asked_at      timestamptz NOT NULL,
    events        jsonb       NOT NULL DEFAULT '[]'::jsonb,
    stopped       boolean     NOT NULL DEFAULT false
);

CREATE INDEX exchange_transcript ON conversation.exchange (transcript_id, id);

-- migrate:down
DROP SCHEMA conversation CASCADE;
