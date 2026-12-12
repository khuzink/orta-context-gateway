BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SELECT k || E'\t' || v::text FROM (
-- ---- данные: полные строки всех таблиц ----
          SELECT 'table:users' AS k,          coalesce(jsonb_agg(to_jsonb(t) ORDER BY t.id), '[]'::jsonb) AS v FROM users t
UNION ALL SELECT 'table:claims',              coalesce(jsonb_agg(to_jsonb(t) ORDER BY t.id), '[]'::jsonb) FROM claims t
UNION ALL SELECT 'table:consents',            coalesce(jsonb_agg(to_jsonb(t) ORDER BY t.id), '[]'::jsonb) FROM consents t
UNION ALL SELECT 'table:consent_claims',      coalesce(jsonb_agg(to_jsonb(t) ORDER BY t.consent_id, t.claim_id), '[]'::jsonb) FROM consent_claims t
UNION ALL SELECT 'table:audit_events',        coalesce(jsonb_agg(to_jsonb(t) ORDER BY t.id), '[]'::jsonb) FROM audit_events t
UNION ALL SELECT 'table:schema_migrations',   coalesce(jsonb_agg(to_jsonb(t) ORDER BY t.version), '[]'::jsonb) FROM schema_migrations t
-- ---- sequence журнала ----
UNION ALL SELECT 'sequence:audit_events_id_seq',
          jsonb_build_object('last_value', last_value, 'is_called', is_called) FROM audit_events_id_seq
-- ---- определения объектов ----
UNION ALL SELECT 'schema:columns', coalesce(jsonb_agg(jsonb_build_object(
              'table', c.relname, 'column', a.attname, 'type', format_type(a.atttypid, a.atttypmod),
              'not_null', a.attnotnull, 'identity', a.attidentity::text, 'default', pg_get_expr(d.adbin, d.adrelid))
              ORDER BY c.relname, a.attnum), '[]'::jsonb)
          FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
          LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
          WHERE n.nspname = 'public' AND c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped
UNION ALL SELECT 'schema:constraints', coalesce(jsonb_agg(jsonb_build_object(
              'table', c.conrelid::regclass::text, 'name', c.conname, 'definition', pg_get_constraintdef(c.oid))
              ORDER BY c.conrelid::regclass::text, c.conname), '[]'::jsonb)
          FROM pg_constraint c WHERE c.connamespace = 'public'::regnamespace
UNION ALL SELECT 'schema:indexes', coalesce(jsonb_agg(jsonb_build_object(
              'table', x.indrelid::regclass::text, 'name', i.relname, 'definition', pg_get_indexdef(x.indexrelid))
              ORDER BY i.relname), '[]'::jsonb)
          FROM pg_index x JOIN pg_class i ON i.oid = x.indexrelid
          WHERE i.relnamespace = 'public'::regnamespace
UNION ALL SELECT 'schema:triggers', coalesce(jsonb_agg(jsonb_build_object(
              'table', t.tgrelid::regclass::text, 'name', t.tgname, 'definition', pg_get_triggerdef(t.oid))
              ORDER BY t.tgrelid::regclass::text, t.tgname), '[]'::jsonb)
          FROM pg_trigger t WHERE NOT t.tgisinternal
UNION ALL SELECT 'schema:functions', coalesce(jsonb_agg(jsonb_build_object(
              'name', p.proname, 'definition', pg_get_functiondef(p.oid)) ORDER BY p.proname), '[]'::jsonb)
          FROM pg_proc p WHERE p.pronamespace = 'public'::regnamespace
-- ---- права и роль orta_app ----
UNION ALL SELECT 'privileges:orta_app:tables', coalesce(jsonb_agg(jsonb_build_object(
              'table', c.relname,
              'privileges', (SELECT jsonb_object_agg(p, has_table_privilege('orta_app', c.oid, p))
                               FROM unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER']) p))
              ORDER BY c.relname), '[]'::jsonb)
          FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'
UNION ALL SELECT 'privileges:orta_app:update_columns', coalesce(jsonb_agg(jsonb_build_object(
              'table', c.relname, 'column', a.attname) ORDER BY c.relname, a.attnum), '[]'::jsonb)
          FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
          WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped
            AND has_column_privilege('orta_app', c.oid, a.attnum, 'UPDATE')
UNION ALL SELECT 'privileges:orta_app:sequence', jsonb_build_object(
              'usage',  has_sequence_privilege('orta_app', 'public.audit_events_id_seq', 'USAGE'),
              'select', has_sequence_privilege('orta_app', 'public.audit_events_id_seq', 'SELECT'),
              'update', has_sequence_privilege('orta_app', 'public.audit_events_id_seq', 'UPDATE'))
UNION ALL SELECT 'privileges:orta_app:role', jsonb_build_object(
              'rolsuper', r.rolsuper, 'rolcreatedb', r.rolcreatedb, 'rolcreaterole', r.rolcreaterole, 'rolcanlogin', r.rolcanlogin,
              'schema_create', has_schema_privilege('orta_app', 'public', 'CREATE'),
              'schema_usage',  has_schema_privilege('orta_app', 'public', 'USAGE'),
              'default_acls',  (SELECT count(*) FROM pg_default_acl))
          FROM pg_roles r WHERE r.rolname = 'orta_app'
) q ORDER BY k;
COMMIT;
