# Индексы и план ленты аудита

Частый запрос — лента одного разрешения при открытии карточки:

```sql
SELECT id, event_type, actor_type, details, created_at
FROM audit_events
WHERE consent_id = $1
ORDER BY created_at DESC, id DESC
LIMIT 50;
```

Индекс `idx_audit_consent_created` на `(consent_id, created_at DESC, id DESC)`:

- равенство по `consent_id` отсекает чужие разрешения;
- следующие столбцы совпадают с `ORDER BY` по направлению, поэтому сортировка не нужна и чтение останавливается на `LIMIT 50`;
- `id DESC` делает порядок устойчивым при одинаковом `created_at`.

Частичные уникальные индексы `uq_audit_single_revoke` и `uq_audit_single_granted` этот запрос не обслуживают: они покрывают только один тип события. Список разрешений владельца обслуживает `idx_consents_owner_status_created` на `(owner_id, status, created_at DESC)`.

## Прогон

Отдельная база `orta_perf`, чтобы не мешать учебной. После миграции и seed скрипт `db/perf/generate_load.sql` создал 200 разрешений по протоколу выдачи и 300 000 событий `read_allowed`. Всего в `audit_events` — **300 208** строк (8 событий seed, 200 `granted`, 300 000 чтений). Вставка заняла около трёх секунд.

Запрос — лента разрешения `Load Test 7`. Полный текст планов: `docs/evidence/explain_before.txt` и `docs/evidence/explain_after.txt`.

| | До индекса | После индекса |
| --- | --- | --- |
| Доступ к `audit_events` | `Parallel Seq Scan` | `Index Scan using idx_audit_consent_created` |
| Сортировка | `Sort`, `top-N heapsort` | нет |
| `Buffers: shared hit` на выполнении | 4383 | 54 hit и 3 read |
| `Execution Time` | 14.245 ms | 0.107 ms |

До индекса планировщик читал всю таблицу параллельно (около 99 569 отброшенных строк на воркер) и собирал top-N. После индекса он идёт по `consent_id` уже в нужном порядке и останавливается на 50 строках. Узел `Sort` исчез. Поиск имени `Load Test 7` в `consents` в обоих планах остаётся `Seq Scan`: таблица разрешений маленькая (204 строки), отдельный индекс по имени для этого эксперимента не нужен.

Числа сняты на этом прогоне PostgreSQL 16 и будут другими на другой машине. Важен переход `Parallel Seq Scan` + `Sort` → `Index Scan` без сортировки и падение числа буферов с тысяч страниц до десятков.
