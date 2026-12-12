# Контракт HTTP API

Машиночитаемая схема: `docs/openapi.json`. Её пишет `python scripts/export_openapi.py` без HTTP-запроса. Swagger на запущенном приложении: `/docs`, `/redoc`, `/openapi.json`. При `APP_ENV=prod` эти три пути не регистрируются и отвечают `404`. Ниже — примеры. Значения вымышленные. Открытый токен согласия обозначен `<CONSENT_TOKEN>`, JWT — `<JWT>`.

Общие правила:

- JSON, UTF-8, время — ISO 8601 с часовым поясом.
- Владельческие маршруты: `Authorization: Bearer <JWT>`. Подпись проверяется как HS256, в токене обязательны `exp` и `sub`. Токен с верным секретом, но без `exp`, → `401 unauthorized`.
- `GET /api/projection`: `Authorization: Bearer <CONSENT_TOKEN>`. Параметр `?token=` игнорируется. Токен показывается владельцу один раз и пригоден для повторных чтений, пока разрешение действует и не отозвано. Это не одноразовый токен.
- Ошибка владельческого API: `{"error":{"code":"...","message":"...","details":{...}}}`.
- Неизвестный путь, например `GET /api/nope`, → `404`:

```json
{ "error": { "code": "not_found", "message": "Не найдено", "details": {} } }
```

- Метод, которого нет у существующего пути, → `405` с `code` `method_not_allowed` и пустым `details`. Любой другой `HTTPException` сохраняет свой HTTP-статус и тот же объект `error`.
- Отказ проекции устроен иначе: `{"status":"permission_revoked","records":[]}`. Это не объект `error`.
- Успешные ответы не содержат `token_hash`, `password_hash` и открытый токен, кроме поля `consent_token` у `POST /api/consents`.

## Вход и профиль

`POST /api/auth/login`

```json
{ "email": "anna@orta.test", "password": "секрет-из-seed" }
```

`200`

```json
{
  "token": "<JWT>",
  "token_type": "bearer",
  "user": {
    "id": "11111111-1111-4111-8111-111111111111",
    "email": "anna@orta.test",
    "display_name": "Анна"
  }
}
```

Неверный пароль и неизвестный адрес дают один и тот же `401`:

```json
{ "error": { "code": "invalid_credentials", "message": "Неверный e-mail или пароль", "details": {} } }
```

`GET /api/me` → тот же объект `user`. `GET /api/health` → `{"status":"ok","db":"ok"}`. При `APP_ENV=test` добавляется `fault_injection`.

## Утверждения

`POST /api/claims` → `201`

```json
{ "category": "goal", "text": "Хочу читать 20 минут в день" }
```

В ответе есть `id`, `revision` (сначала 1), `status: "active"`, `active_consent_count` и `active_consents`. Лишнее поле, пустой текст, категория вне списка и текст длиннее 1000 символов после обрезки пробелов → `422 validation_error`, в `details.fields` указано поле.

`GET /api/claims?status=active|archived|all` — по умолчанию `active`, сортировка `created_at DESC, id DESC`.

`PATCH /api/claims/{id}`

- `{}` → `422`, строка в базе не меняется.
- Те же `text` и `category`, что уже сохранены (пробелы по краям обрезаются) → `200`, `revision` и `updated_at` не растут.
- Новое значение у утверждения в действующем неистёкшем разрешении → `409 claim_in_active_consent`.
- Архивное утверждение → `409 claim_archived`.
- Чужой или несуществующий id → `404 claim_not_found`.

`POST /api/claims/{id}/archive` → `200`, `status: "archived"`. Повтор → `409 already_archived`.

Краткая сводка действующих разрешений на утверждении:

```json
{
  "id": "a1000000-0000-4000-8000-000000000001",
  "active_consent_count": 1,
  "active_consents": [
    {
      "id": "ca000000-0000-4000-8000-000000000001",
      "recipient_label": "Мария Л.",
      "purpose": "Подготовка к первой сессии",
      "expires_at": "2026-01-11T09:00:00+00:00",
      "status": "active"
    }
  ]
}
```

`recipient_label` равен `recipient_name`. Рядом всегда есть `recipient_role`. В этот список попадает разрешение, только если утверждение само `active`, разрешение `active` и не истекло и в журнале есть `granted`. Поэтому у элемента сводки `status` всегда `active`.

`GET /api/claims/{id}/consents` — все разрешения владельца, в составе которых есть это утверждение, от новых к старым, включая архивное утверждение и разрешение без `granted`. Здесь `status` уже эффективный: `active`, `expired` или `revoked`. Поле `granted` — было ли событие выдачи. Чужое утверждение → `404`.

## Разрешения

`POST /api/consents` → `201`

```json
{
  "recipient_name": "Мария Л.",
  "recipient_role": "psychologist",
  "purpose": "Подготовка к первой сессии",
  "expires_at": "2026-01-11T09:00:00Z",
  "claims": [
    { "id": "a1000000-0000-4000-8000-000000000001", "revision": 1 }
  ]
}
```

Роль: `psychologist`, `coach`, `mentor`, `other`. Срок — в будущем и не дальше 90 дней. В составе 1–20 разных id. Прежнее поле `claim_ids` → `422`.

Ответ содержит `consent_token` один раз. Повторные `GET` его не возвращают.

Ошибки выдачи:

| Ситуация | Ответ |
| --- | --- |
| Нет ревизии, ревизия `< 1`, дубль id, пустой состав | `422 validation_error` |
| Чужое, архивное или несуществующее утверждение, в том числе вместе с неверной ревизией | `404 claim_not_found` |
| Своё активное утверждение, но ревизия устарела | `409 claim_revision_mismatch` |

`GET /api/consents?status=active|revoked|all` — по умолчанию `all`. Фильтр сравнивается с сохранённым статусом, не с эффективным: истёкшее разрешение в базе по-прежнему `active` и попадает в `status=active`. Рядом всегда есть `effective_status`: `active`, `expired` или `revoked`.

`GET /api/consents/{id}` возвращает те же поля и массив `claims` (`id`, `category`, `text`, `status`, `revision`), плюс `revoke_reason`. Токена нет.

`PATCH /api/consents/{id}` → `405 method_not_allowed`, в том числе без JWT и для любого идентификатора. `not-a-uuid` не даёт `422`: путь принимает строку, а не UUID. Тело ответа: `code` `method_not_allowed`, пустой `details`. Условия выданного разрешения не редактируются — его отзывают и выдают новое.

`POST /api/consents/{id}/revoke`

```json
{ "reason": "Цель достигнута" }
```

Пустая строка и отсутствие поля сохраняются как `NULL`. Успех:

```json
{ "id": "…", "status": "revoked", "revoked_at": "…", "already_revoked": false }
```

Повтор → `409 already_revoked`. Чужое → `404 consent_not_found`.

`GET /api/consents/{id}/projection-preview` не пишет журнал. Для своего неактивного разрешения это всё равно `200`:

```json
{ "status": "permission_revoked", "active": false, "deny_reason": "revoked", "claims": [] }
```

`deny_reason`: `revoked`, `not_granted`, `expired` или `null`, если проекция сейчас доступна. Порядок причин: отзыв, затем отсутствие выдачи, затем срок.

`GET /api/consents/{id}/audit?limit=50` — события этого разрешения, новые первые. `limit` от 1 до 200.

## Общий журнал владельца

`GET /api/audit?consent_id=&event_type=&limit=50&offset=0`

Только события разрешений, у которых `owner_id` совпадает с `sub` JWT. Сортировка `created_at DESC, id DESC`. `event_type`: `granted`, `read_allowed`, `read_denied`, `revoked`. Чужой `consent_id` даёт пустой список, а не `404`: фильтр не сообщает, существует ли чужое разрешение. Карточка `GET /api/consents/{id}` при этом по-прежнему отвечает `404`.

## Проекция получателя

`GET /api/projection` с заголовком `Authorization: Bearer <CONSENT_TOKEN>`.

`200`

```json
{
  "schema": "orta.projection.v1",
  "status": "ok",
  "consent": {
    "recipient_name": "Мария Л.",
    "recipient_role": "psychologist",
    "purpose": "Подготовка к первой сессии",
    "expires_at": "2026-01-11T09:00:00+00:00"
  },
  "records": [
    { "claim_id": "a1000000-0000-4000-8000-000000000001", "category": "goal", "text": "…" }
  ],
  "boundaries": [
    "Утверждения сформулированы владельцем и не являются диагнозом или клиническим заключением.",
    "Доступ действует до срока или отзыва. Отзыв закрывает только последующие чтения; уже сохранённые копии вернуть нельзя."
  ]
}
```

| Ситуация | HTTP | `status` |
| --- | --- | --- |
| Токен не передан, не Bearer или неизвестен | 401 | `invalid_token` |
| Разрешение отозвано | 403 | `permission_revoked` |
| Нет события `granted` | 403 | `permission_not_granted` |
| Срок прошёл | 403 | `permission_expired` |

У отказов `records` равен `[]`. Неизвестный токен журнал не пополняет. Известный, но недействительный, пишет `read_denied` и только потом отвечает `403`.
