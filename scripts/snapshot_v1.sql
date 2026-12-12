BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SELECT k || E'\t' || v::text FROM (
          SELECT 'table:users' AS k,          coalesce(jsonb_agg(to_jsonb(t) - 'revoke_reason' ORDER BY t.id), '[]'::jsonb) AS v FROM users t
UNION ALL SELECT 'table:claims',              coalesce(jsonb_agg(to_jsonb(t) - 'revoke_reason' ORDER BY t.id), '[]'::jsonb) FROM claims t
UNION ALL SELECT 'table:consents',            coalesce(jsonb_agg(to_jsonb(t) - 'revoke_reason' ORDER BY t.id), '[]'::jsonb) FROM consents t
UNION ALL SELECT 'table:consent_claims',      coalesce(jsonb_agg(to_jsonb(t) ORDER BY t.consent_id, t.claim_id), '[]'::jsonb) FROM consent_claims t
UNION ALL SELECT 'table:audit_events',        coalesce(jsonb_agg(to_jsonb(t) ORDER BY t.id), '[]'::jsonb) FROM audit_events t
) q ORDER BY k;
COMMIT;
