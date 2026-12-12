BEGIN;

CREATE TABLE schema_migrations (
    version    TEXT        PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============ users ============
CREATE TABLE users (
    id            UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    email         TEXT        NOT NULL,
    password_hash TEXT        NOT NULL,
    display_name  TEXT        NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT users_email_key        UNIQUE (email),
    CONSTRAINT users_email_format_chk CHECK (email = lower(email) AND position('@' IN email) > 1),
    CONSTRAINT users_display_name_chk CHECK (char_length(btrim(display_name)) BETWEEN 1 AND 100)
);

-- ============ claims (Personal Model) ============
CREATE TABLE claims (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id    UUID        NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    category    TEXT        NOT NULL,
    text        TEXT        NOT NULL,
    status      TEXT        NOT NULL DEFAULT 'active',
    -- редакция текста: +1 при каждой правке text/category (триггер claims_guard); выдача согласия фиксирует её (INV-07)
    revision    INTEGER     NOT NULL DEFAULT 1 CONSTRAINT claims_revision_chk CHECK (revision >= 1),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    archived_at TIMESTAMPTZ,
    -- цель составного FK из consent_claims (владелец утверждения = владелец разрешения)
    CONSTRAINT claims_id_owner_key UNIQUE (id, owner_id),
    CONSTRAINT claims_category_chk CHECK (category IN ('goal','value','preference','habit','boundary','context')),
    CONSTRAINT claims_text_len_chk CHECK (char_length(btrim(text)) BETWEEN 1 AND 1000),
    CONSTRAINT claims_status_chk   CHECK (status IN ('active','archived')),
    -- Unknown status is left to claims_status_chk. PostgreSQL may report either
    -- failing CHECK, so this one stays true unless status is active or archived.
    CONSTRAINT claims_archive_consistency_chk CHECK (
        status NOT IN ('active', 'archived') OR
        (status = 'active'   AND archived_at IS NULL) OR
        (status = 'archived' AND archived_at IS NOT NULL)
    )
);

-- ============ consents (Context Gateway) ============
-- Токен доступа в БД НЕ хранится: только SHA-256 (hex, 64 символа) от secrets.token_urlsafe(32).
CREATE TABLE consents (
    id             UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id       UUID        NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    recipient_name TEXT        NOT NULL,
    recipient_role TEXT        NOT NULL,
    purpose        TEXT        NOT NULL,
    token_hash     TEXT        NOT NULL,
    status         TEXT        NOT NULL DEFAULT 'active',
    expires_at     TIMESTAMPTZ NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    revoked_at     TIMESTAMPTZ,
    CONSTRAINT consents_id_owner_key       UNIQUE (id, owner_id),   -- цель составного FK из consent_claims
    CONSTRAINT consents_token_hash_key     UNIQUE (token_hash),
    CONSTRAINT consents_token_hash_chk     CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT consents_recipient_name_chk CHECK (char_length(btrim(recipient_name)) BETWEEN 1 AND 100),
    CONSTRAINT consents_recipient_role_chk CHECK (recipient_role IN ('psychologist','coach','mentor','other')),
    CONSTRAINT consents_purpose_chk        CHECK (char_length(btrim(purpose)) BETWEEN 1 AND 500),
    CONSTRAINT consents_status_chk         CHECK (status IN ('active','revoked')),
    CONSTRAINT consents_expiry_after_create_chk CHECK (expires_at > created_at),
    CONSTRAINT consents_status_revoked_at_chk CHECK (
        (status = 'active'  AND revoked_at IS NULL) OR
        (status = 'revoked' AND revoked_at IS NOT NULL)
    )
);

-- ============ consent_claims (состав разрешения) ============
-- owner_id дублирует владельца и входит в ОБА составных внешних ключа: утверждение другого владельца
-- не может попасть в разрешение ни через API, ни через прямой SQL (INV-01) — отдельный триггер владения не нужен.
CREATE TABLE consent_claims (
    consent_id UUID NOT NULL,
    claim_id   UUID NOT NULL,
    owner_id   UUID NOT NULL,
    PRIMARY KEY (consent_id, claim_id),
    CONSTRAINT consent_claims_consent_id_owner_id_fkey
        FOREIGN KEY (consent_id, owner_id) REFERENCES consents (id, owner_id) ON DELETE RESTRICT,
    CONSTRAINT consent_claims_claim_id_owner_id_fkey
        FOREIGN KEY (claim_id, owner_id) REFERENCES claims (id, owner_id) ON DELETE RESTRICT
);

-- ============ audit_events (Audit Log) ============
-- details — ТОЛЬКО структурированные коды: без текстов утверждений, причины отзыва, токена и его префикса.
-- actor_id: у owner — id пользователя; у recipient и system — NULL (получатель анонимен; разрешение задаёт consent_id).
CREATE TABLE audit_events (
    id         BIGINT      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    consent_id UUID        NOT NULL REFERENCES consents(id) ON DELETE RESTRICT,
    actor_type TEXT        NOT NULL,
    actor_id   TEXT,
    event_type TEXT        NOT NULL,
    details    JSONB       NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT audit_actor_type_chk CHECK (actor_type IN ('owner','recipient','system')),
    CONSTRAINT audit_event_type_chk CHECK (event_type IN ('granted','read_allowed','read_denied','revoked')),
    CONSTRAINT audit_actor_id_chk CHECK (
        (actor_type = 'owner'              AND actor_id IS NOT NULL) OR
        (actor_type IN ('recipient','system') AND actor_id IS NULL)
    ),
    -- Unknown event_type is left to audit_event_type_chk (see SPEC_ERRATA).
    CONSTRAINT audit_actor_event_pair_chk CHECK (
        event_type NOT IN ('granted','revoked','read_allowed','read_denied') OR
        (event_type IN ('granted','revoked')           AND actor_type IN ('owner','system')) OR
        (event_type IN ('read_allowed','read_denied')  AND actor_type = 'recipient')
    ),
    CONSTRAINT audit_details_object_chk CHECK (jsonb_typeof(details) = 'object'),
    CONSTRAINT audit_details_keys_chk   CHECK ((details - ARRAY['claim_count','reason','has_reason','via']) = '{}'::jsonb),
    CONSTRAINT audit_details_values_chk CHECK (
        (NOT (details ? 'reason')      OR details->>'reason' IN ('revoked','expired','not_granted')) AND
        (NOT (details ? 'via')         OR details->>'via' = 'api') AND
        (NOT (details ? 'has_reason')  OR jsonb_typeof(details->'has_reason') = 'boolean') AND
        (NOT (details ? 'claim_count') OR (
            jsonb_typeof(details->'claim_count') = 'number' AND
            CASE WHEN details->>'claim_count' ~ '^[0-9]{1,2}$'
                 THEN (details->>'claim_count')::int BETWEEN 0 AND 20   -- только целые 0..20
                 ELSE false END))
    )
);

-- ============ индексы ============
CREATE INDEX idx_claims_owner_status_created   ON claims (owner_id, status, created_at DESC);
CREATE INDEX idx_consents_owner_status_created ON consents (owner_id, status, created_at DESC);
CREATE INDEX idx_consent_claims_claim          ON consent_claims (claim_id);
-- частый запрос: лента аудита разрешения (см. 5.6)
CREATE INDEX idx_audit_consent_created         ON audit_events (consent_id, created_at DESC, id DESC);

-- не больше одного отзыва и одной выдачи на разрешение (INV-06)
CREATE UNIQUE INDEX uq_audit_single_revoke  ON audit_events (consent_id) WHERE event_type = 'revoked';
CREATE UNIQUE INDEX uq_audit_single_granted ON audit_events (consent_id) WHERE event_type = 'granted';

-- ============ триггеры-инварианты ============

-- (T1) журнал и состав разрешения — только добавление
CREATE FUNCTION trg_forbid_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only: % is not allowed', TG_TABLE_NAME, TG_OP
        USING ERRCODE = '23514';
END $$;

CREATE TRIGGER audit_events_append_only
    BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION trg_forbid_mutation();

CREATE TRIGGER consent_claims_append_only
    BEFORE UPDATE OR DELETE ON consent_claims
    FOR EACH ROW EXECUTE FUNCTION trg_forbid_mutation();

-- (T2) INV-02, INV-03: состав разрешения замораживается событием granted.
--      Принадлежность утверждения владельцу разрешения (INV-01) обеспечивают СОСТАВНЫЕ ВНЕШНИЕ КЛЮЧИ
--      consent_claims, поэтому триггера проверки владельцев нет. Блокировка строки consents
--      синхронизирует вставку состава с записью granted (см. T3): состав не может «проскочить» после выдачи.
CREATE FUNCTION trg_consent_claims_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM consents WHERE id = NEW.consent_id FOR UPDATE;
    IF EXISTS (SELECT 1 FROM audit_events
                WHERE consent_id = NEW.consent_id AND event_type = 'granted') THEN
        RAISE EXCEPTION 'consent % is already granted: its claim set is frozen', NEW.consent_id
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER consent_claims_guard
    BEFORE INSERT ON consent_claims
    FOR EACH ROW EXECUTE FUNCTION trg_consent_claims_guard();

-- (T3) выдача фиксируется только для разрешения, у которого уже есть состав.
--      Блокировка consents сериализуется с T2.
CREATE FUNCTION trg_audit_granted_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM consents WHERE id = NEW.consent_id FOR UPDATE;
    IF NOT EXISTS (SELECT 1 FROM consent_claims WHERE consent_id = NEW.consent_id) THEN
        RAISE EXCEPTION 'cannot grant consent % without claims', NEW.consent_id USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER audit_granted_guard
    BEFORE INSERT ON audit_events
    FOR EACH ROW WHEN (NEW.event_type = 'granted')
    EXECUTE FUNCTION trg_audit_granted_guard();

-- (T4) INV-03: единственная допустимая модификация разрешения — переход active -> revoked.
CREATE FUNCTION trg_consents_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status = 'revoked' THEN
        RAISE EXCEPTION 'consent % is revoked and immutable', OLD.id USING ERRCODE = '23514';
    END IF;
    IF NEW.status <> 'revoked' THEN
        RAISE EXCEPTION 'the only allowed update of a consent is revocation' USING ERRCODE = '23514';
    END IF;
    IF NEW.owner_id       IS DISTINCT FROM OLD.owner_id
    OR NEW.token_hash     IS DISTINCT FROM OLD.token_hash
    OR NEW.created_at     IS DISTINCT FROM OLD.created_at
    OR NEW.recipient_name IS DISTINCT FROM OLD.recipient_name
    OR NEW.recipient_role IS DISTINCT FROM OLD.recipient_role
    OR NEW.purpose        IS DISTINCT FROM OLD.purpose
    OR NEW.expires_at     IS DISTINCT FROM OLD.expires_at THEN
        RAISE EXCEPTION 'consent terms are immutable after grant' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER consents_guard
    BEFORE UPDATE ON consents
    FOR EACH ROW EXECUTE FUNCTION trg_consents_guard();

-- (T5) INV-01, INV-07: владелец утверждения неизменен; revision растёт ровно на 1 вместе с правкой text/category;
--      архивное утверждение неизменно;
--      текст/категорию раскрываемого (входящего в действующее неистёкшее разрешение) утверждения менять нельзя.
CREATE FUNCTION trg_claims_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.owner_id IS DISTINCT FROM OLD.owner_id THEN
        RAISE EXCEPTION 'claim owner cannot be changed' USING ERRCODE = '23514';
    END IF;
    IF NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'claim created_at cannot be changed' USING ERRCODE = '23514';
    END IF;
    IF OLD.status = 'archived' THEN
        RAISE EXCEPTION 'archived claim % is immutable', OLD.id USING ERRCODE = '23514';
    END IF;
    IF NEW.text IS DISTINCT FROM OLD.text OR NEW.category IS DISTINCT FROM OLD.category THEN
        IF NEW.revision <> OLD.revision + 1 THEN
            RAISE EXCEPTION 'claim % revision must grow by exactly 1 on edit', OLD.id USING ERRCODE = '23514';
        END IF;
    ELSIF NEW.revision IS DISTINCT FROM OLD.revision THEN
        RAISE EXCEPTION 'claim % revision changes only together with text or category', OLD.id USING ERRCODE = '23514';
    END IF;
    IF (NEW.text IS DISTINCT FROM OLD.text OR NEW.category IS DISTINCT FROM OLD.category)
       AND EXISTS (SELECT 1
                     FROM consent_claims cc
                     JOIN consents c ON c.id = cc.consent_id
                    WHERE cc.claim_id = OLD.id
                      AND c.status = 'active'
                      AND c.expires_at > clock_timestamp()) THEN
        RAISE EXCEPTION 'claim % is disclosed by an active consent and cannot be edited', OLD.id
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER claims_guard
    BEFORE UPDATE ON claims
    FOR EACH ROW EXECUTE FUNCTION trg_claims_guard();

-- ============ права прикладной роли orta_app (п. 4.7) ============
-- Точечные GRANT; ALTER DEFAULT PRIVILEGES не используется. DDL, DELETE, TRUNCATE не выдаются.
-- Роль создаёт db/init/000_roles.sh; без неё миграция падает — это намеренно (fail-fast).
GRANT USAGE ON SCHEMA public TO orta_app;
GRANT SELECT ON users TO orta_app;
GRANT SELECT, INSERT ON claims TO orta_app;
GRANT UPDATE (category, text, status, revision, updated_at, archived_at) ON claims TO orta_app;
GRANT SELECT, INSERT ON consents TO orta_app;
GRANT UPDATE (status, revoked_at) ON consents TO orta_app;           -- revoke_reason добавляется в 002
GRANT SELECT, INSERT ON consent_claims TO orta_app;
GRANT SELECT, INSERT ON audit_events TO orta_app;
GRANT USAGE, SELECT ON SEQUENCE audit_events_id_seq TO orta_app;
GRANT SELECT ON schema_migrations TO orta_app;

INSERT INTO schema_migrations (version) VALUES ('001');
COMMIT;
