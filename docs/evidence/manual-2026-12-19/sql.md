# Выписка SQL за 19.12.2026

Запросы ниже воспроизводят выборки на учебных данных. Для краткости UUID двух разрешений заменены на A и B в порядке создания. Время событий приведено в UTC, точность исходного вывода сохранена. Это выборка результатов, а не дамп.

## Основная база orta_gateway

Сразу после запуска сервера до повторного сохранения форма проверки устойчивости не создала строку. В выборке была только цель подготовки выступления (goal, active, 2). После сохранения и архивирования второй цели добавилась одна строка (goal, archived, 1, 2026-12-19 01:57:19.42692+00).

```sql
SELECT category, status, revision, archived_at
FROM claims
WHERE text LIKE 'Проверить устойчивость%'
   OR text LIKE 'Подготовить выступление%'
ORDER BY created_at;

SELECT dense_rank() OVER (ORDER BY c.created_at, c.id) AS issue_no,
       c.status AS current_status, a.event_type, a.actor_type, a.created_at
FROM audit_events a JOIN consents c ON c.id = a.consent_id
WHERE c.recipient_name = 'Алексей В.'
ORDER BY a.id;
```

Оба разрешения имеют **текущий** статус revoked. Хронологию показывает event_type.

| Выдача | Событие | Роль | Время UTC |
|---|---|---|---|
| A | granted | owner | 02:05:10.157653 |
| A | read_allowed | recipient | 02:05:20.439559 |
| A | read_allowed | recipient | 02:06:25.223859 |
| A | revoked | owner | 02:11:17.733251 |
| B | granted | owner | 02:18:56.773435 |
| B | read_allowed | recipient | 02:19:11.042017 |
| B | revoked | owner | 02:19:44.521418 |
| B | read_denied | recipient | 02:19:51.302921 |

## Восстановленная база orta_restore

```sql
SELECT (SELECT count(*) FROM users) AS users,
       (SELECT count(*) FROM claims) AS claims,
       (SELECT count(*) FROM consents) AS consents,
       (SELECT count(*) FROM consent_claims) AS links,
       (SELECT count(*) FROM audit_events) AS events;
```

| users | claims | consents | links | events |
|---:|---:|---:|---:|---:|
| 2 | 10 | 6 | 9 | 16 |

Вывод проверки через cmp после восстановления

```text
PASS: IDENTICAL — контрольные снимки совпадают
```
