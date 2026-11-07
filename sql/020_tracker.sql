-- sql/020_tracker.sql
-- RenkuOS tracker: Trac-style ticketing + planning on top of repo_issues.
--
-- Modelled on the Haiku bug tracker (Trac at dev.haiku-os.org):
--   * components, milestones, versions per repo
--   * ticket workflow  new -> assigned -> in_progress -> in_review -> closed
--                       closed -> reopened, with a resolution on close
--   * CC list, ticket relations (blocks / duplicate / parent / relates)
--   * full field-change history (ticket_change equivalent)
--   * attachments (patches, logs, screenshots) in the content-addressed store
--   * commit keywords ("Fixes #12", "Refs #3, #4") linked by trigger so every
--     commit path (CLI, web upload, git push, promotion, import) behaves the same
--
-- Idempotent where practical so a partial run can be re-applied.
-- License: MIT

BEGIN;

-- ---------------------------------------------------------------------------
-- Per-repo vocabularies
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS repo_tracker_components (
    component_id    BIGSERIAL PRIMARY KEY,
    repo_id         BIGINT NOT NULL REFERENCES repo_repositories(repo_id) ON DELETE CASCADE,
    name            TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    description     TEXT,
    default_owner   BIGINT REFERENCES repo_users(user_id) ON DELETE SET NULL,
    archived        BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE (repo_id, name)
);

CREATE TABLE IF NOT EXISTS repo_tracker_milestones (
    milestone_id    BIGSERIAL PRIMARY KEY,
    repo_id         BIGINT NOT NULL REFERENCES repo_repositories(repo_id) ON DELETE CASCADE,
    name            TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    description     TEXT,
    due_at          DATE,
    completed_at    TIMESTAMPTZ,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    UNIQUE (repo_id, name)
);

CREATE TABLE IF NOT EXISTS repo_tracker_versions (
    version_id      BIGSERIAL PRIMARY KEY,
    repo_id         BIGINT NOT NULL REFERENCES repo_repositories(repo_id) ON DELETE CASCADE,
    name            TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    released_at     DATE,
    UNIQUE (repo_id, name)
);

ALTER TABLE repo_repositories
    ADD COLUMN IF NOT EXISTS tracker_autoclose BOOLEAN NOT NULL DEFAULT TRUE;

-- ---------------------------------------------------------------------------
-- Ticket columns
-- ---------------------------------------------------------------------------
ALTER TABLE repo_issues DROP CONSTRAINT IF EXISTS repo_issues_status_check;
ALTER TABLE repo_issues DROP CONSTRAINT IF EXISTS repo_issues_priority_check;
ALTER TABLE repo_issues DROP CONSTRAINT IF EXISTS repo_issues_issue_type_check;

ALTER TABLE repo_issues
    ADD COLUMN IF NOT EXISTS resolution    TEXT,
    ADD COLUMN IF NOT EXISTS component_id  BIGINT REFERENCES repo_tracker_components(component_id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS milestone_id  BIGINT REFERENCES repo_tracker_milestones(milestone_id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS version_id    BIGINT REFERENCES repo_tracker_versions(version_id)   ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS keywords      TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS platform      TEXT,
    ADD COLUMN IF NOT EXISTS due_at        DATE,
    ADD COLUMN IF NOT EXISTS started_at    TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS board_rank    DOUBLE PRECISION NOT NULL DEFAULT 0;

-- Map the v2 statuses onto the Trac workflow.
UPDATE repo_issues SET resolution = 'fixed'   WHERE status = 'resolved' AND resolution IS NULL;
UPDATE repo_issues SET resolution = 'wontfix' WHERE status = 'wontfix'  AND resolution IS NULL;
UPDATE repo_issues SET resolution = 'fixed'   WHERE status = 'closed'   AND resolution IS NULL;
UPDATE repo_issues SET status = 'closed'      WHERE status IN ('resolved', 'wontfix');
UPDATE repo_issues SET status = CASE WHEN assigned_to IS NULL THEN 'new' ELSE 'assigned' END
 WHERE status = 'open';
ALTER TABLE repo_issues ALTER COLUMN status SET DEFAULT 'new';

ALTER TABLE repo_issues ADD CONSTRAINT repo_issues_status_check
    CHECK (status IN ('new','assigned','in_progress','in_review','reopened','closed'));
ALTER TABLE repo_issues ADD CONSTRAINT repo_issues_priority_check
    CHECK (priority IN ('blocker','critical','high','normal','low'));
ALTER TABLE repo_issues ADD CONSTRAINT repo_issues_issue_type_check
    CHECK (issue_type IN ('bug','enhancement','feature','task','plan','question','security'));
ALTER TABLE repo_issues DROP CONSTRAINT IF EXISTS repo_issues_resolution_check;
ALTER TABLE repo_issues ADD CONSTRAINT repo_issues_resolution_check
    CHECK (resolution IS NULL OR resolution IN
           ('fixed','invalid','wontfix','duplicate','worksforme','obsolete','not_reproducible'));
-- A closed ticket always carries a resolution; an open one never does.
ALTER TABLE repo_issues DROP CONSTRAINT IF EXISTS repo_issues_resolution_state;
ALTER TABLE repo_issues ADD CONSTRAINT repo_issues_resolution_state
    CHECK ((status = 'closed') = (resolution IS NOT NULL));
ALTER TABLE repo_issues DROP CONSTRAINT IF EXISTS repo_issues_title_len;
ALTER TABLE repo_issues ADD CONSTRAINT repo_issues_title_len
    CHECK (length(title) BETWEEN 1 AND 300);

-- ---------------------------------------------------------------------------
-- CC, relations, history, attachments
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS repo_issue_cc (
    issue_id    BIGINT NOT NULL REFERENCES repo_issues(issue_id) ON DELETE CASCADE,
    user_id     BIGINT NOT NULL REFERENCES repo_users(user_id) ON DELETE CASCADE,
    added_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (issue_id, user_id)
);

CREATE TABLE IF NOT EXISTS repo_issue_relations (
    src_issue_id BIGINT NOT NULL REFERENCES repo_issues(issue_id) ON DELETE CASCADE,
    dst_issue_id BIGINT NOT NULL REFERENCES repo_issues(issue_id) ON DELETE CASCADE,
    rel_type     TEXT NOT NULL CHECK (rel_type IN ('blocks','duplicate_of','parent_of','relates')),
    created_by   BIGINT REFERENCES repo_users(user_id) ON DELETE SET NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (src_issue_id, dst_issue_id, rel_type),
    CHECK (src_issue_id <> dst_issue_id)
);

CREATE TABLE IF NOT EXISTS repo_issue_events (
    event_id     BIGSERIAL PRIMARY KEY,
    issue_id     BIGINT NOT NULL REFERENCES repo_issues(issue_id) ON DELETE CASCADE,
    user_id      BIGINT REFERENCES repo_users(user_id) ON DELETE SET NULL,
    field        TEXT NOT NULL,
    old_value    TEXT,
    new_value    TEXT,
    commit_hash  TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS repo_issue_attachments (
    attachment_id BIGSERIAL PRIMARY KEY,
    issue_id      BIGINT NOT NULL REFERENCES repo_issues(issue_id) ON DELETE CASCADE,
    filename      TEXT NOT NULL CHECK (length(filename) BETWEEN 1 AND 255),
    blob_hash     TEXT NOT NULL CHECK (blob_hash ~ '^[a-f0-9]{64}$'),
    size_bytes    BIGINT NOT NULL CHECK (size_bytes >= 0),
    description   TEXT,
    uploaded_by   BIGINT REFERENCES repo_users(user_id) ON DELETE SET NULL,
    uploaded_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_issues_component  ON repo_issues(component_id);
CREATE INDEX IF NOT EXISTS idx_issues_milestone  ON repo_issues(milestone_id);
CREATE INDEX IF NOT EXISTS idx_issues_repo_upd   ON repo_issues(repo_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_issues_keywords   ON repo_issues USING gin(keywords);
CREATE INDEX IF NOT EXISTS idx_issue_events      ON repo_issue_events(issue_id, created_at);
CREATE INDEX IF NOT EXISTS idx_issue_events_time ON repo_issue_events(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_issue_cc_user     ON repo_issue_cc(user_id);
CREATE INDEX IF NOT EXISTS idx_issue_rel_dst     ON repo_issue_relations(dst_issue_id);
CREATE INDEX IF NOT EXISTS idx_issue_attach      ON repo_issue_attachments(issue_id);

-- ---------------------------------------------------------------------------
-- Workflow bookkeeping (BEFORE UPDATE): timestamps follow status.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION repo_issue_before_update() RETURNS trigger AS $$
BEGIN
    NEW.updated_at := NOW();
    IF NEW.status IS DISTINCT FROM OLD.status THEN
        IF NEW.status = 'closed' THEN
            NEW.closed_at := NOW();
        ELSIF OLD.status = 'closed' THEN
            NEW.closed_at  := NULL;
            NEW.resolution := NULL;
        END IF;
        IF NEW.status = 'in_progress' AND NEW.started_at IS NULL THEN
            NEW.started_at := NOW();
        ELSIF NEW.status IN ('new', 'reopened') THEN
            NEW.started_at := NULL;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_issue_before_update ON repo_issues;
CREATE TRIGGER trg_issue_before_update BEFORE UPDATE ON repo_issues
    FOR EACH ROW EXECUTE FUNCTION repo_issue_before_update();

-- ---------------------------------------------------------------------------
-- Change history (AFTER UPDATE). The acting user comes from the same
-- app.current_user_id setting the RLS policies use; a commit that closes
-- a ticket sets olympus.tracker_commit so the event points at it.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION repo_issue_log_changes() RETURNS trigger AS $$
DECLARE
    actor   BIGINT := NULLIF(current_setting('app.current_user_id', true), '')::BIGINT;
    via     TEXT   := NULLIF(current_setting('olympus.tracker_commit', true), '');
BEGIN
    IF NEW.title IS DISTINCT FROM OLD.title THEN
        INSERT INTO repo_issue_events(issue_id,user_id,field,old_value,new_value,commit_hash)
        VALUES (NEW.issue_id, actor, 'title', OLD.title, NEW.title, via);
    END IF;
    IF NEW.description IS DISTINCT FROM OLD.description THEN
        INSERT INTO repo_issue_events(issue_id,user_id,field,old_value,new_value,commit_hash)
        VALUES (NEW.issue_id, actor, 'description', NULL, 'edited', via);
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status THEN
        INSERT INTO repo_issue_events(issue_id,user_id,field,old_value,new_value,commit_hash)
        VALUES (NEW.issue_id, actor, 'status', OLD.status, NEW.status, via);
    END IF;
    IF NEW.resolution IS DISTINCT FROM OLD.resolution THEN
        INSERT INTO repo_issue_events(issue_id,user_id,field,old_value,new_value,commit_hash)
        VALUES (NEW.issue_id, actor, 'resolution', OLD.resolution, NEW.resolution, via);
    END IF;
    IF NEW.priority IS DISTINCT FROM OLD.priority THEN
        INSERT INTO repo_issue_events(issue_id,user_id,field,old_value,new_value,commit_hash)
        VALUES (NEW.issue_id, actor, 'priority', OLD.priority, NEW.priority, via);
    END IF;
    IF NEW.issue_type IS DISTINCT FROM OLD.issue_type THEN
        INSERT INTO repo_issue_events(issue_id,user_id,field,old_value,new_value,commit_hash)
        VALUES (NEW.issue_id, actor, 'type', OLD.issue_type, NEW.issue_type, via);
    END IF;
    IF NEW.assigned_to IS DISTINCT FROM OLD.assigned_to THEN
        INSERT INTO repo_issue_events(issue_id,user_id,field,old_value,new_value,commit_hash)
        VALUES (NEW.issue_id, actor, 'owner',
                (SELECT username FROM repo_users WHERE user_id = OLD.assigned_to),
                (SELECT username FROM repo_users WHERE user_id = NEW.assigned_to), via);
    END IF;
    IF NEW.component_id IS DISTINCT FROM OLD.component_id THEN
        INSERT INTO repo_issue_events(issue_id,user_id,field,old_value,new_value,commit_hash)
        VALUES (NEW.issue_id, actor, 'component',
                (SELECT name FROM repo_tracker_components WHERE component_id = OLD.component_id),
                (SELECT name FROM repo_tracker_components WHERE component_id = NEW.component_id), via);
    END IF;
    IF NEW.milestone_id IS DISTINCT FROM OLD.milestone_id THEN
        INSERT INTO repo_issue_events(issue_id,user_id,field,old_value,new_value,commit_hash)
        VALUES (NEW.issue_id, actor, 'milestone',
                (SELECT name FROM repo_tracker_milestones WHERE milestone_id = OLD.milestone_id),
                (SELECT name FROM repo_tracker_milestones WHERE milestone_id = NEW.milestone_id), via);
    END IF;
    IF NEW.version_id IS DISTINCT FROM OLD.version_id THEN
        INSERT INTO repo_issue_events(issue_id,user_id,field,old_value,new_value,commit_hash)
        VALUES (NEW.issue_id, actor, 'version',
                (SELECT name FROM repo_tracker_versions WHERE version_id = OLD.version_id),
                (SELECT name FROM repo_tracker_versions WHERE version_id = NEW.version_id), via);
    END IF;
    IF NEW.keywords IS DISTINCT FROM OLD.keywords THEN
        INSERT INTO repo_issue_events(issue_id,user_id,field,old_value,new_value,commit_hash)
        VALUES (NEW.issue_id, actor, 'keywords',
                array_to_string(OLD.keywords, ' '), array_to_string(NEW.keywords, ' '), via);
    END IF;
    IF NEW.platform IS DISTINCT FROM OLD.platform THEN
        INSERT INTO repo_issue_events(issue_id,user_id,field,old_value,new_value,commit_hash)
        VALUES (NEW.issue_id, actor, 'platform', OLD.platform, NEW.platform, via);
    END IF;
    IF NEW.due_at IS DISTINCT FROM OLD.due_at THEN
        INSERT INTO repo_issue_events(issue_id,user_id,field,old_value,new_value,commit_hash)
        VALUES (NEW.issue_id, actor, 'due', OLD.due_at::TEXT, NEW.due_at::TEXT, via);
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_issue_log_changes ON repo_issues;
CREATE TRIGGER trg_issue_log_changes AFTER UPDATE ON repo_issues
    FOR EACH ROW EXECUTE FUNCTION repo_issue_log_changes();

-- ---------------------------------------------------------------------------
-- Commit keywords -> ticket links (AFTER INSERT ON repo_commits).
--
--   Fixes #12  / Closes #12 / Resolves #12        -> link 'fixed', auto-close
--   Fixes #12, #13 and #14                        -> each gets 'fixed'
--   Refs #7 / References #7 / See #7              -> link 'related'
--   Introduced #9                                 -> link 'introduced'
--   bare #5                                       -> link 'mentioned'
--
-- Imported history is linked but never changes ticket state, so importing
-- an old repository cannot mass-close live tickets.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION repo_tracker_link_commit() RETURNS trigger AS $$
DECLARE
    m          TEXT[];
    n          TEXT[];
    verb       TEXT;
    ltype      TEXT;
    iss        RECORD;
    autoclose  BOOLEAN;
BEGIN
    IF NEW.message IS NULL OR strpos(NEW.message, '#') = 0 THEN
        RETURN NULL;
    END IF;
    SELECT tracker_autoclose INTO autoclose FROM repo_repositories WHERE repo_id = NEW.repo_id;

    FOR m IN
        SELECT regexp_matches(NEW.message,
            '(?:\m(close[sd]?|fix(?:e[sd])?|resolve[sd]?|refs?|references|see|introduce[sd]?)\s*:?\s+)?'
            '(#[0-9]{1,9}(?:\s*(?:,|&|\mand\M)\s*#[0-9]{1,9})*)',
            'gi')
    LOOP
        verb := lower(coalesce(m[1], ''));
        ltype := CASE
            WHEN verb ~ '^(close|fix|resolve)' THEN 'fixed'
            WHEN verb ~ '^introduce'           THEN 'introduced'
            WHEN verb <> ''                    THEN 'related'
            ELSE 'mentioned'
        END;
        FOR n IN SELECT regexp_matches(m[2], '#([0-9]+)', 'g') LOOP
            SELECT issue_id, status INTO iss
              FROM repo_issues WHERE repo_id = NEW.repo_id AND number = n[1]::BIGINT;
            CONTINUE WHEN NOT FOUND;

            INSERT INTO repo_issue_commits (issue_id, commit_hash, link_type)
            VALUES (iss.issue_id, NEW.commit_hash, ltype)
            ON CONFLICT (issue_id, commit_hash) DO UPDATE
               SET link_type = EXCLUDED.link_type
             WHERE EXCLUDED.link_type = 'fixed';

            INSERT INTO repo_issue_events (issue_id, user_id, field, new_value, commit_hash)
            VALUES (iss.issue_id, NEW.author_id, 'commit', ltype, NEW.commit_hash);

            IF ltype = 'fixed' AND autoclose AND NOT NEW.is_imported
               AND iss.status <> 'closed' THEN
                PERFORM set_config('olympus.tracker_commit', NEW.commit_hash, true);
                UPDATE repo_issues SET status = 'closed', resolution = 'fixed'
                 WHERE issue_id = iss.issue_id;
                PERFORM set_config('olympus.tracker_commit', '', true);
            END IF;
        END LOOP;
    END LOOP;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_tracker_link_commit ON repo_commits;
CREATE TRIGGER trg_tracker_link_commit AFTER INSERT ON repo_commits
    FOR EACH ROW EXECUTE FUNCTION repo_tracker_link_commit();

COMMIT;
