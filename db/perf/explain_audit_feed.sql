-- ДО: без индекса
DROP INDEX idx_audit_consent_created;
EXPLAIN (ANALYZE, BUFFERS)
SELECT id, event_type, actor_type, details, created_at FROM audit_events
WHERE consent_id = (SELECT id FROM consents WHERE recipient_name = 'Load Test 7')
ORDER BY created_at DESC, id DESC LIMIT 50;

-- ПОСЛЕ: с индексом
CREATE INDEX idx_audit_consent_created ON audit_events (consent_id, created_at DESC, id DESC);
ANALYZE audit_events;
EXPLAIN (ANALYZE, BUFFERS)
SELECT id, event_type, actor_type, details, created_at FROM audit_events
WHERE consent_id = (SELECT id FROM consents WHERE recipient_name = 'Load Test 7')
ORDER BY created_at DESC, id DESC LIMIT 50;
