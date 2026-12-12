BEGIN;

-- Required and allowed details keys for each event_type.
-- Unknown keys are still rejected by audit_details_keys_chk; these checks
-- pass when that whitelist is already violated so PostgreSQL reports the
-- global constraint name for keys such as "note".
ALTER TABLE audit_events ADD CONSTRAINT audit_details_granted_chk CHECK (
    event_type <> 'granted'
    OR (details - ARRAY['claim_count','reason','has_reason','via']) <> '{}'::jsonb
    OR (
        details ? 'claim_count'
        AND (details - ARRAY['claim_count']) = '{}'::jsonb
    )
);

ALTER TABLE audit_events ADD CONSTRAINT audit_details_read_allowed_chk CHECK (
    event_type <> 'read_allowed'
    OR (details - ARRAY['claim_count','reason','has_reason','via']) <> '{}'::jsonb
    OR (
        details ? 'claim_count'
        AND (details - ARRAY['claim_count']) = '{}'::jsonb
    )
);

ALTER TABLE audit_events ADD CONSTRAINT audit_details_read_denied_chk CHECK (
    event_type <> 'read_denied'
    OR (details - ARRAY['claim_count','reason','has_reason','via']) <> '{}'::jsonb
    OR (
        details ? 'reason'
        AND (details - ARRAY['reason']) = '{}'::jsonb
    )
);

ALTER TABLE audit_events ADD CONSTRAINT audit_details_revoked_chk CHECK (
    event_type <> 'revoked'
    OR (details - ARRAY['claim_count','reason','has_reason','via']) <> '{}'::jsonb
    OR (
        details ? 'has_reason'
        AND details ? 'via'
        AND (details - ARRAY['has_reason','via']) = '{}'::jsonb
    )
);

INSERT INTO schema_migrations (version) VALUES ('003');
COMMIT;
