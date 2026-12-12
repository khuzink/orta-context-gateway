BEGIN;

-- причина отзыва: для старых строк остаётся NULL («не собиралась»), а не заменяется текстом
ALTER TABLE consents ADD COLUMN revoke_reason TEXT;
ALTER TABLE consents ADD CONSTRAINT consents_revoke_reason_len_chk
    CHECK (revoke_reason IS NULL OR char_length(revoke_reason) <= 300);
ALTER TABLE consents ADD CONSTRAINT consents_revoke_reason_status_chk
    CHECK (revoke_reason IS NULL OR status = 'revoked');

-- единственный новый столбец, который приложение вправе менять (и только при отзыве: триггер consents_guard)
GRANT UPDATE (revoke_reason) ON consents TO orta_app;

INSERT INTO schema_migrations (version) VALUES ('002');
COMMIT;
