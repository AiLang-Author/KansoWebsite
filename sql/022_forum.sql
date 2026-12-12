-- 022_forum.sql
-- Lightweight community forum with KansoVCS tracker sidechaining.
-- Safe to re-run (idempotent).

CREATE TABLE IF NOT EXISTS forum_categories (
    category_id SERIAL PRIMARY KEY,
    slug        VARCHAR(64) NOT NULL UNIQUE,
    name        VARCHAR(120) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    sort_order  INTEGER NOT NULL DEFAULT 0
);

INSERT INTO forum_categories (slug, name, description, sort_order) VALUES
    ('general',     'General Discussion',    'KansoOS news, ideas, and community chat.', 10),
    ('support',     'Help & Crash Logs',     'Boot issues, hardware reports, and crash log attachments.', 20),
    ('development', 'Development & Kernel',  'Kernel, kits, drivers, and code contribution discussions.', 30),
    ('ports',       'Ports & Packages',      'Porting apps, recipes, and Kanso-Ports requests.', 35),
    ('showcase',    'Demos & Screenshots',   'Desktop screenshots, videos, and ported apps.', 40),
    ('meta',        'Site & KansoVCS',       'Feedback on kansoos.com, the tracker, and build bots.', 50)
ON CONFLICT (slug) DO UPDATE SET
    name = EXCLUDED.name,
    description = EXCLUDED.description,
    sort_order = EXCLUDED.sort_order;

CREATE TABLE IF NOT EXISTS forum_threads (
    thread_id       SERIAL PRIMARY KEY,
    category_id     INTEGER NOT NULL REFERENCES forum_categories(category_id) ON DELETE RESTRICT,
    author_id       INTEGER NOT NULL REFERENCES repo_users(user_id) ON DELETE RESTRICT,
    title           VARCHAR(200) NOT NULL,
    body            TEXT NOT NULL,
    pinned          BOOLEAN NOT NULL DEFAULT FALSE,
    locked          BOOLEAN NOT NULL DEFAULT FALSE,
    linked_repo_id  INTEGER REFERENCES repo_repositories(repo_id) ON DELETE SET NULL,
    linked_issue_id INTEGER REFERENCES repo_issues(issue_id) ON DELETE SET NULL,
    reply_count     INTEGER NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT forum_thread_title_len CHECK (char_length(trim(title)) BETWEEN 1 AND 200)
);

CREATE INDEX IF NOT EXISTS idx_forum_threads_cat_updated
    ON forum_threads (category_id, pinned DESC, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_forum_threads_linked_issue
    ON forum_threads (linked_issue_id)
    WHERE linked_issue_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS forum_posts (
    post_id     SERIAL PRIMARY KEY,
    thread_id   INTEGER NOT NULL REFERENCES forum_threads(thread_id) ON DELETE CASCADE,
    author_id   INTEGER NOT NULL REFERENCES repo_users(user_id) ON DELETE RESTRICT,
    body        TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    edited_at   TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_forum_posts_thread
    ON forum_posts (thread_id, created_at ASC);

CREATE TABLE IF NOT EXISTS forum_attachments (
    attachment_id SERIAL PRIMARY KEY,
    thread_id     INTEGER NOT NULL REFERENCES forum_threads(thread_id) ON DELETE CASCADE,
    post_id       INTEGER REFERENCES forum_posts(post_id) ON DELETE CASCADE,
    uploader_id   INTEGER NOT NULL REFERENCES repo_users(user_id) ON DELETE RESTRICT,
    filename      VARCHAR(255) NOT NULL,
    content_type  VARCHAR(120) NOT NULL DEFAULT 'application/octet-stream',
    size_bytes    INTEGER NOT NULL,
    object_hash   VARCHAR(64) NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_forum_attachments_thread
    ON forum_attachments (thread_id, created_at ASC);
