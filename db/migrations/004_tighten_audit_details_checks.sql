BEGIN;

-- Replace the 003 key-shape checks. Comparisons with SQL NULL are UNKNOWN and a
-- CHECK treats UNKNOWN as success, so JSON null and a missing key must be
-- rejected with IS NOT DISTINCT FROM / COALESCE(..., false), not with `=`.
ALTER TABLE audit_events DROP CONSTRAINT audit_details_granted_chk;
ALTER TABLE audit_events DROP CONSTRAINT audit_details_read_allowed_chk;
ALTER TABLE audit_events DROP CONSTRAINT audit_details_read_denied_chk;
ALTER TABLE audit_events DROP CONSTRAINT audit_details_revoked_chk;

-- Unknown keys still fail audit_details_keys_chk. When those keys are present
-- this check stays true so PostgreSQL reports the global constraint name.
ALTER TABLE audit_events ADD CONSTRAINT audit_details_granted_chk CHECK (
    event_type IS DISTINCT FROM 'granted'
    OR (details - ARRAY['claim_count','reason','has_reason','via']) IS DISTINCT FROM '{}'::jsonb
    OR (
        jsonb_typeof(details->'claim_count') IS NOT DISTINCT FROM 'number'
        AND COALESCE(details->>'claim_count' ~ '^[0-9]{1,2}$', false)
        AND CASE
              WHEN COALESCE(details->>'claim_count' ~ '^[0-9]{1,2}$', false)
              THEN (details->>'claim_count')::int BETWEEN 1 AND 20
              ELSE false
            END
        AND (details - ARRAY['claim_count']) = '{}'::jsonb
    )
);

ALTER TABLE audit_events ADD CONSTRAINT audit_details_read_allowed_chk CHECK (
    event_type IS DISTINCT FROM 'read_allowed'
    OR (details - ARRAY['claim_count','reason','has_reason','via']) IS DISTINCT FROM '{}'::jsonb
    OR (
        jsonb_typeof(details->'claim_count') IS NOT DISTINCT FROM 'number'
        AND COALESCE(details->>'claim_count' ~ '^[0-9]{1,2}$', false)
        AND CASE
              WHEN COALESCE(details->>'claim_count' ~ '^[0-9]{1,2}$', false)
              THEN (details->>'claim_count')::int BETWEEN 0 AND 20
              ELSE false
            END
        AND (details - ARRAY['claim_count']) = '{}'::jsonb
    )
);

ALTER TABLE audit_events ADD CONSTRAINT audit_details_read_denied_chk CHECK (
    event_type IS DISTINCT FROM 'read_denied'
    OR (details - ARRAY['claim_count','reason','has_reason','via']) IS DISTINCT FROM '{}'::jsonb
    OR (
        jsonb_typeof(details->'reason') IS NOT DISTINCT FROM 'string'
        AND COALESCE(details->>'reason' IN ('revoked','expired','not_granted'), false)
        AND (details - ARRAY['reason']) = '{}'::jsonb
    )
);

ALTER TABLE audit_events ADD CONSTRAINT audit_details_revoked_chk CHECK (
    event_type IS DISTINCT FROM 'revoked'
    OR (details - ARRAY['claim_count','reason','has_reason','via']) IS DISTINCT FROM '{}'::jsonb
    OR (
        jsonb_typeof(details->'has_reason') IS NOT DISTINCT FROM 'boolean'
        AND jsonb_typeof(details->'via') IS NOT DISTINCT FROM 'string'
        AND COALESCE(details->>'via' = 'api', false)
        AND (details - ARRAY['has_reason','via']) = '{}'::jsonb
    )
);

INSERT INTO schema_migrations (version) VALUES ('004');
COMMIT;
