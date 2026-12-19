"""Демонстрация T4 для учебной БД orta_test.

Запускать из корня зафиксированного репозитория при запущенном
./scripts/run_app_test.sh. Скрипт создаёт только вымышленные данные в
отдельной тестовой БД и не печатает пароли, JWT или токены.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import psycopg
from dotenv import dotenv_values


BASE = "http://127.0.0.1:8000"
REASON = "Учебная демонстрация T4"


class DemoError(Exception):
    """Сообщение, безопасное для показа в учебной демонстрации."""


def check(response, wanted, code=None):
    if response.status_code != wanted:
        raise DemoError(
            f"Ожидался HTTP {wanted}, получен {response.status_code}; "
            "остановитесь и проверьте стенд. Тело ответа не выводится."
        )
    if code is not None:
        actual = response.json().get("error", {}).get("code")
        if actual != code:
            raise DemoError(f"Ожидался код ошибки {code}; проверьте стенд.")
    return response


def state(db, consent_id):
    return db.execute(
        """
        SELECT c.status, c.revoked_at IS NOT NULL,
               c.revoke_reason IS NOT NULL,
               (SELECT count(*) FROM audit_events a
                WHERE a.consent_id = c.id AND a.event_type = 'revoked')
        FROM consents c WHERE c.id = %s
        """,
        (consent_id,),
    ).fetchone()


def show(label, row, expected):
    if row != expected:
        raise DemoError(f"{label}: SQL-состояние не соответствует ожиданию.")
    status, has_time, has_reason, revoked_events = row
    print(
        f"{label}: status={status}; revoked_at заполнено={has_time}; "
        f"revoke_reason заполнено={has_reason}; событий revoked={revoked_events}"
    )


def main():
    if not Path("scripts/run_app_test.sh").is_file():
        raise DemoError("Запустите из корня репозитория ORTA Context Gateway.")
    admin = dotenv_values(".env.admin")
    creds = dotenv_values(".seed_test_secrets.env")
    url = admin.get("TEST_ADMIN_DATABASE_URL")
    password = creds.get("PASS_A")
    if not url or not password:
        raise DemoError("Сначала подготовьте тестовую БД и её отдельный seed.")
    parsed = urlsplit(url)
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"} or parsed.path != "/orta_test":
        raise DemoError("Отказ: SQL-подключение разрешено только к локальной orta_test.")

    with httpx.Client(base_url=BASE, timeout=20, trust_env=False) as api:
        health = check(api.get("/api/health"), 200).json()
        if health.get("db") != "ok" or health.get("fault_injection") is not True:
            raise DemoError("Нужен именно локальный тестовый backend с fault injection.")
        owner = check(
            api.post("/api/auth/login", json={"email": "anna@orta.test", "password": password}),
            200,
        ).json()
        api.headers["Authorization"] = "Bearer " + owner["token"]
        suffix = uuid4().hex[:8]
        claim = check(
            api.post("/api/claims", json={"category": "goal", "text": "Учебная цель T4 " + suffix}),
            201,
        ).json()
        consent = check(
            api.post(
                "/api/consents",
                json={
                    "recipient_name": "Учебный ментор",
                    "recipient_role": "mentor",
                    "purpose": "Демонстрация транзакции " + suffix,
                    "expires_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
                    "claims": [{"id": claim["id"], "revision": claim["revision"]}],
                },
            ),
            201,
        ).json()
        cid, token = consent["id"], consent["consent_token"]
        revoke = f"/api/consents/{cid}/revoke"
        with psycopg.connect(url, autocommit=True) as db:
            before = ("active", False, False, 0)
            after = ("revoked", True, True, 1)
            show("1. До", state(db, cid), before)

            check(
                api.post(revoke, json={"reason": REASON},
                         headers={"X-Simulate-Failure": "after-consent-update"}),
                500, "simulated_failure",
            )
            print("2. Контролируемый сбой: HTTP 500 simulated_failure")
            show("3. После отката", state(db, cid), before)

            check(api.get("/api/projection", headers={"Authorization": "Bearer " + token}), 200)
            print("4. После отката чтение: HTTP 200")

            check(api.post(revoke, json={"reason": REASON}), 200)
            print("5. Успешный отзыв: HTTP 200")
            show("6. После COMMIT", state(db, cid), after)

            check(api.post(revoke, json={"reason": REASON}), 409, "already_revoked")
            print("7. Повторный отзыв: HTTP 409 already_revoked")
            show("8. После повтора", state(db, cid), after)

            denied = check(
                api.get("/api/projection", headers={"Authorization": "Bearer " + token}), 403
            ).json()
            if denied.get("status") != "permission_revoked" or denied.get("records") != []:
                raise DemoError("После отзыва ожидался отказ с пустой проекцией.")
            print("9. После отзыва чтение: HTTP 403 permission_revoked; records=[]")
            print("PASS: атомарность, откат, повторный отзыв и запрет последующего чтения.")


if __name__ == "__main__":
    try:
        main()
    except DemoError as exc:
        print(f"Проверка остановлена: {exc}")
        raise SystemExit(1)
    except Exception as exc:
        # Не раскрываем тело HTTP-ответа, URL подключения, JWT или пароль.
        print(f"Проверка остановлена ({type(exc).__name__}). Проверьте локальный тестовый стенд.")
        raise SystemExit(1)
