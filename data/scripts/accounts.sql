CREATE TABLE IF NOT EXISTS users (
    id CHAR(36) PRIMARY KEY,
    email VARCHAR(320) UNIQUE NOT NULL,
    first_name VARCHAR(60) NOT NULL,
    last_name VARCHAR(60) NOT NULL,
    password_hash VARCHAR(255),
    google_sub VARCHAR(255) UNIQUE,
    language VARCHAR(20) NOT NULL DEFAULT 'Match',
    theme VARCHAR(20) NOT NULL DEFAULT 'Light',
    show_code BOOLEAN NOT NULL DEFAULT TRUE,
    revision INT NOT NULL DEFAULT 1,
    reset_hash CHAR(64) UNIQUE,
    reset_until DATETIME(6),
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
);
CREATE TABLE IF NOT EXISTS password_history (
    user_id CHAR(36) NOT NULL,
    revision INT NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    PRIMARY KEY (user_id, revision),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS signup_tokens (
    email_hash CHAR(64) PRIMARY KEY,
    token_hash CHAR(64) NOT NULL,
    expires DATETIME(6) NOT NULL,
    INDEX (expires)
);
CREATE TABLE IF NOT EXISTS chats (
    user_id CHAR(36) NOT NULL,
    id CHAR(36) NOT NULL,
    title VARCHAR(500) NOT NULL,
    pinned BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (user_id,id),
    INDEX recent_chats (user_id,pinned DESC,updated_at DESC),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS history (
    id CHAR(36) PRIMARY KEY,
    user_id CHAR(36) NOT NULL,
    session_id CHAR(36) NOT NULL,
    thread_id CHAR(36) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    question TEXT NOT NULL,
    language VARCHAR(20) NOT NULL,
    resolved TEXT NOT NULL,
    status VARCHAR(24) NOT NULL,
    result LONGTEXT NOT NULL CHECK (JSON_VALID(result)),
    latency_ms INT NOT NULL,
    flagged BOOLEAN NOT NULL DEFAULT FALSE,
    INDEX recent_queries (user_id,created_at DESC),
    INDEX by_chat (user_id,thread_id,created_at DESC),
    FOREIGN KEY (user_id,thread_id) REFERENCES chats(user_id,id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS examples (
    version BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id CHAR(36) NOT NULL,
    thread_id CHAR(36),
    fingerprint CHAR(64) NOT NULL,
    example JSON NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE(user_id, fingerprint),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id,thread_id) REFERENCES chats(user_id,id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS buckets (
    bucket_key VARCHAR(120) PRIMARY KEY,
    tokens DOUBLE NOT NULL,
    updated_at DATETIME(6) NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id CHAR(36) PRIMARY KEY,
    user_id CHAR(36) NOT NULL,
    expires DATETIME(6) NOT NULL,
    INDEX (expires),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS dataset_version (
    sample BOOLEAN PRIMARY KEY
);
