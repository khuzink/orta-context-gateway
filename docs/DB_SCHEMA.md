# Схема базы ORTA Context Gateway

PostgreSQL 16. Владелец схемы — `orta_admin`. Приложение подключается только как `orta_app`. Миграции: `001_init.sql`, `002_add_revoke_reason.sql`, `003_audit_details_by_event.sql`, `004_tighten_audit_details_checks.sql`. Учёт версий — таблица `schema_migrations`.

Пять предметных таблиц и таблица миграций. Физического `DELETE` утверждений и разрешений в API нет. Все внешние ключи — `ON DELETE RESTRICT`.

## Таблицы

| Таблица | Назначение |
| --- | --- |
| `users` | Два учебных владельца. Пароль — bcrypt, не короче 12 раундов |
| `claims` | Утверждение Personal Model. `revision` начинается с 1 и растёт на 1 при смене `text` или `category` |
| `consents` | Разрешение. В базе только `token_hash` (SHA-256, 64 hex). Открытого токена нет |
| `consent_claims` | Состав разрешения. `owner_id` входит в оба составных внешних ключа |
| `audit_events` | Журнал только на добавление. У получателя `actor_id` равен `NULL` |
| `schema_migrations` | Применённые версии `001`, `002`, `003` и `004` |

Связи: `claims.owner_id → users.id`, `consents.owner_id → users.id`, `audit_events.consent_id → consents.id`, плюс составные ключи `consent_claims (consent_id, owner_id) → consents (id, owner_id)` и `(claim_id, owner_id) → claims (id, owner_id)`. Строка состава не может связать разрешение и утверждение разных владельцев (`INV-01`).

`consents.expires_at > created_at` проверяет база. Верхняя граница «не дальше 90 дней» проверяется только API и отвечает `422`.

Колонка `revoke_reason` появляется в миграции 002. Она nullable и без значения по умолчанию: старые строки остаются `NULL`. Непустая причина допустима только при `status = 'revoked'`.

## Инварианты и чем они держатся

| ID | Смысл | В базе | В приложении |
| --- | --- | --- | --- |
| `INV-01` | Данные владельцев изолированы | Составные FK; триггер `claims_guard` запрещает смену `owner_id` | `owner_id` только из JWT, чужое → `404` |
| `INV-02` | Получатель видит согласованный состав | Триггер `consent_claims_guard` замораживает состав после `granted` | Проекция строится из `consent_claims` ⨝ `claims` со `status = active` |
| `INV-03` | Условия выданного разрешения неизменяемы | Триггер `consents_guard`: после выдачи допустим только переход `active → revoked` | Маршрута `PATCH /api/consents/{id}` нет, ответ `405` |
| `INV-04` | Чтение fail-closed | Срок в запросе проекции: `expires_at > clock_timestamp()` | Один SQL: `Valid = Token ∧ Granted ∧ Active ∧ NotExpired` |
| `INV-05` | Отзыв и журнал атомарны | Оба шага в одной транзакции; при исключении откат | `services/revoke.py` |
| `INV-06` | Повторный отзыв не дублируется | `UPDATE … AND status = 'active'` и частичный уникальный индекс `uq_audit_single_revoke` | Второй запрос получает `409 already_revoked` |
| `INV-07` | Согласие на конкретную редакцию | `claims_guard`: правка раскрываемого утверждения запрещена, `revision` растёт ровно на 1 | `POST /api/consents` сверяет `{id, revision}` под `FOR SHARE`; иначе `409 claim_revision_mismatch` |

## Триггеры

Пять функций, шесть триггеров: `trg_forbid_mutation` навешан и на `audit_events`, и на `consent_claims`.

| Триггер | Когда | Что запрещает |
| --- | --- | --- |
| `audit_events_append_only`, `consent_claims_append_only` | `UPDATE`/`DELETE` | Любую правку журнала и состава |
| `consent_claims_guard` | `INSERT` в состав | Вставку после события `granted`. Перед проверкой берёт `FOR UPDATE` строки разрешения |
| `audit_granted_guard` | `INSERT` события `granted` | Выдачу без единой строки состава |
| `consents_guard` | `UPDATE` разрешения | Всё, кроме перехода `active → revoked` без смены получателя, цели, срока, владельца и токена |
| `claims_guard` | `UPDATE` утверждения | Смену владельца и `created_at`, правку архивного, рост `revision` не на 1, правку текста или категории при действующем неистёкшем разрешении |

Код отказа триггеров и CHECK — `23514`. Составной FK на чужое утверждение — `23503` (`consent_claims_claim_id_owner_id_fkey`). Повтор `granted`/`revoked` — `23505`. Нехватка прав `orta_app` — `42501`.

`audit_events.details` принимает только ключи `claim_count`, `reason`, `has_reason`, `via`. Миграция `004` задаёт состав по типу события и не оставляет лазейку трёхзначной логики SQL (`NULL` в `CHECK` иначе считается успехом):

| Событие | Обязательный состав |
| --- | --- |
| `granted` | только `claim_count`, JSON-число, целое `1..20` (ноль и JSON `null` запрещены) |
| `read_allowed` | только `claim_count`, JSON-число, целое `0..20` (JSON `null` запрещён) |
| `read_denied` | только `reason`, JSON-строка `revoked`, `expired` или `not_granted` (JSON `null` запрещён) |
| `revoked` | `has_reason` — JSON-boolean, `via` — JSON-строка `api`; оба обязательны, JSON `null` запрещён |

Текст причины отзыва в журнал не пишется.

## Миграции `003` и `004`

`001_init.sql` создаёт схему и общий белый список ключей `audit_events.details`. `002_add_revoke_reason.sql` добавляет только `consents.revoke_reason`. Состав `details` по типу события задают две следующие миграции. Файлы `001`–`004` после записи в репозиторий не редактируются: следующее изменение схемы — новый файл.

`003_audit_details_by_event.sql` (см. **E-22** в `docs/SPEC_ERRATA.md`) добавляет отдельный `CHECK` на `audit_events.details` для каждого `event_type`:

- `audit_details_granted_chk` и `audit_details_read_allowed_chk` — в объекте только `claim_count`;
- `audit_details_read_denied_chk` — только `reason`;
- `audit_details_revoked_chk` — только `has_reason` и `via`.

Чужой ключ по-прежнему отвергает общий `audit_details_keys_chk`, чтобы PostgreSQL сообщал имя глобального ограничения, а не проверки типа события. Из-за `003` вторая вставка `revoked` с пустым `{}` больше не доходит до уникального индекса: сначала срабатывает `audit_details_revoked_chk` (**E-22**). Автотест шага 23 передаёт допустимый `{"has_reason":false,"via":"api"}`, и отказ снова `23505 uq_audit_single_revoke`.

`004_tighten_audit_details_checks.sql` (см. **E-23**) заменяет эти четыре `CHECK` и не переписывает `001`–`003`. В `003` сравнение с SQL `NULL` даёт `UNKNOWN`, а `CHECK` считает `UNKNOWN` успехом. Поэтому JSON `null` (`{"reason": null}`, `{"via": null}`, `{"claim_count": null}`) и `granted` с `claim_count = 0` проходили. `004` строит условие так, чтобы отсутствие ключа и JSON `null` были именно `FALSE`: `IS NOT DISTINCT FROM` и `COALESCE(..., false)`. Для `granted` целое `claim_count` только `1..20`, для `read_allowed` — `0..20`, для `read_denied` — строка из белого списка, для `revoked` — boolean `has_reason` и строка `via = api`. Таблица выше описывает уже это, ужесточённое правило.

## Транзакция отзыва

`READ COMMITTED`, одна транзакция:

```sql
UPDATE consents
   SET status = 'revoked',
       revoked_at = clock_timestamp(),
       revoke_reason = $2
 WHERE id = $1 AND owner_id = $3 AND status = 'active'
RETURNING id, revoked_at;
```

Если строка обновлена, в той же транзакции:

```sql
INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type, details)
VALUES ($1, 'owner', $3, 'revoked',
        jsonb_build_object('has_reason', ($2::text IS NOT NULL), 'via', 'api'));
```

Ноль строк → откат и отдельный `SELECT`: нет строки → `404 consent_not_found`, уже `revoked` → `409 already_revoked`. Исключение между шагами откатывает оба. Точка `X-Simulate-Failure: after-consent-update` доступна только при `APP_ENV ∈ {dev, test}` и `ENABLE_TEST_FAULT_INJECTION=true`.

## Транзакция выдачи

В одной транзакции, блокировки по возрастанию `id`:

1. `SELECT … FROM claims WHERE id = ANY($1) ORDER BY id FOR SHARE`
2. Не все найдены, чужой владелец или не `active` → `404 claim_not_found` (ревизия чужого не раскрывается)
3. Ревизия не совпала → `409 claim_revision_mismatch`, разрешение не создаётся
4. `INSERT` в `consents` (только хэш токена)
5. `INSERT` в `consent_claims (consent_id, claim_id, owner_id)`
6. `INSERT` события `granted` с `{"claim_count": n}`

Срок везде сравнивается через `clock_timestamp()`, не через `now()`.

## Права `orta_app`

`ALTER DEFAULT PRIVILEGES` не используется. Роль не суперпользователь, `CREATE` на схеме `public` нет, `DELETE` и `TRUNCATE` не выданы.

| Объект | Права |
| --- | --- |
| `users` | `SELECT` |
| `claims` | `SELECT`, `INSERT`; `UPDATE` столбцов `category`, `text`, `status`, `revision`, `updated_at`, `archived_at` |
| `consents` | `SELECT`, `INSERT`; `UPDATE` столбцов `status`, `revoked_at`, а после миграции 002 ещё `revoke_reason` |
| `consent_claims` | `SELECT`, `INSERT` |
| `audit_events` | `SELECT`, `INSERT`; sequence `audit_events_id_seq`: `USAGE`, `SELECT` |
| `schema_migrations` | `SELECT` |

Миграции, seed, `--reset` и `pg_dump` идут под `orta_admin`. При старте backend проверяет `current_user = orta_app`, `rolsuper = false` и отсутствие `DELETE`, `TRUNCATE` и `CREATE`. Иначе процесс завершается.
