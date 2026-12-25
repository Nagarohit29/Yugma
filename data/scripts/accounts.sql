REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE TEMPORARY ON DATABASE yugma FROM PUBLIC;
CREATE SCHEMA IF NOT EXISTS accounts;
CREATE TABLE IF NOT EXISTS accounts.users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email text UNIQUE NOT NULL,
    first_name text NOT NULL,
    last_name text NOT NULL,
    password_hash text,
    google_sub text UNIQUE,
    language text NOT NULL DEFAULT 'Match',
    theme text NOT NULL DEFAULT 'Light',
    show_code boolean NOT NULL DEFAULT true,
    revision int NOT NULL DEFAULT 1,
    reset_hash text UNIQUE,
    reset_until timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS accounts.history (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES accounts.users,
    session_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    question text NOT NULL,
    language text NOT NULL,
    resolved text NOT NULL,
    status text NOT NULL,
    result jsonb NOT NULL,
    latency_ms int NOT NULL,
    flagged boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS recent_queries ON accounts.history(user_id, created_at DESC);
CREATE TABLE IF NOT EXISTS accounts.examples (
    version bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES accounts.users,
    fingerprint text NOT NULL,
    example jsonb NOT NULL,
    active boolean NOT NULL DEFAULT true,
    UNIQUE(user_id, fingerprint)
);
CREATE TABLE IF NOT EXISTS accounts.buckets (
    key text PRIMARY KEY,
    tokens real NOT NULL,
    updated_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS accounts.sessions (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES accounts.users,
    expires timestamptz NOT NULL
);
GRANT USAGE ON SCHEMA accounts TO yugma_app;
GRANT SELECT, INSERT, UPDATE ON accounts.users, accounts.buckets, accounts.history, accounts.examples TO yugma_app;
GRANT SELECT, INSERT, DELETE ON accounts.sessions TO yugma_app;
