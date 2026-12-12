-- 1. 200 разрешений владельца А (утверждение A2, ревизия 1)
INSERT INTO consents (owner_id, recipient_name, recipient_role, purpose, token_hash, status, expires_at, created_at)
SELECT '11111111-1111-4111-8111-111111111111', 'Load Test ' || g, 'coach', 'perf',
       encode(sha256(convert_to('perf-' || g, 'UTF8')), 'hex'), 'active',
       now() + interval '30 days', now() - interval '60 days'
FROM generate_series(1, 200) g;

-- 2. состав (owner_id входит в составные FK)
INSERT INTO consent_claims (consent_id, claim_id, owner_id)
SELECT c.id, 'a1000000-0000-4000-8000-000000000002', c.owner_id
FROM consents c WHERE c.recipient_name LIKE 'Load Test %';

-- 3. событие granted (иначе чтение fail-closed и триггер T3 откажут)
INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type, details, created_at)
SELECT c.id, 'owner', c.owner_id::text, 'granted', '{"claim_count":1}'::jsonb, now() - interval '60 days'
FROM consents c WHERE c.recipient_name LIKE 'Load Test %';

-- 4. 200 × 1500 событий чтения
INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type, details, created_at)
SELECT c.id, 'recipient', NULL, 'read_allowed', '{"claim_count":1}'::jsonb,
       now() - random() * interval '50 days'
FROM (SELECT id FROM consents WHERE recipient_name LIKE 'Load Test %') c, generate_series(1, 1500);

ANALYZE audit_events;
