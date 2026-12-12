"""Fictional seed data. Passwords and consent tokens are generated on every run.

Works on schema v1 (no revoke_reason) and v2 (column filled only when it exists).
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env.admin", override=False)

from app.crypto import hash_password, token_hash  # noqa: E402
from app.envutil import assert_reset_allowed  # noqa: E402

USER_A = "11111111-1111-4111-8111-111111111111"
USER_B = "22222222-2222-4222-8222-222222222222"

CLAIM_A1 = "a1000000-0000-4000-8000-000000000001"
CLAIM_A2 = "a1000000-0000-4000-8000-000000000002"
CLAIM_A3 = "a1000000-0000-4000-8000-000000000003"
CLAIM_A4 = "a1000000-0000-4000-8000-000000000004"
CLAIM_A5 = "a1000000-0000-4000-8000-000000000005"
CLAIM_A6 = "a1000000-0000-4000-8000-000000000006"
CLAIM_B1 = "b1000000-0000-4000-8000-000000000001"
CLAIM_B2 = "b1000000-0000-4000-8000-000000000002"

CON_A_ACTIVE = "ca000000-0000-4000-8000-000000000001"
CON_A_EXPIRED = "ca000000-0000-4000-8000-000000000002"
CON_A_REVOKED = "ca000000-0000-4000-8000-000000000003"
CON_B = "cb000000-0000-4000-8000-000000000001"

USERS = [
    (USER_A, "anna@orta.test", "Анна"),
    (USER_B, "boris@orta.test", "Борис"),
]

# (id, owner, category, text, status, age_seconds) — distinct created_at keeps list order stable.
CLAIMS = [
    (CLAIM_A1, USER_A, "goal", "Хочу заниматься спортом три раза в неделю до конца квартала", "active", 10),
    (CLAIM_A2, USER_A, "preference", "Лучше всего работаю утром, до 12:00", "active", 20),
    (CLAIM_A3, USER_A, "value", "Для меня важна прозрачность договорённостей", "active", 30),
    (CLAIM_A4, USER_A, "boundary", "Не хочу обсуждать рабочие задачи после 20:00", "active", 40),
    (CLAIM_A5, USER_A, "context", "Последние два месяца часто работаю по вечерам", "active", 50),
    (CLAIM_A6, USER_A, "habit", "Раньше вела ежедневный дневник", "archived", 60),
    (CLAIM_B1, USER_B, "goal", "Хочу подготовиться к роли тимлида", "active", 70),
    (CLAIM_B2, USER_B, "preference", "Предпочитаю письменные договорённости", "active", 80),
]


def _consent_specs():
    return [
        {
            "id": CON_A_ACTIVE,
            "owner": USER_A,
            "name": "Мария Л.",
            "role": "psychologist",
            "purpose": "Подготовка к первой сессии",
            "claims": [CLAIM_A1, CLAIM_A2, CLAIM_A3],
            "status": "active",
            "created": "-1 day",
            "expires": "30 days",
            "revoked": None,
            "reason": None,
            "token_key": "TOK_A_ACTIVE",
            "events": [
                ("granted", "owner", "-1 day", "claim_count", 3),
                ("read_allowed", "recipient", "-20 hours", "claim_count", 3),
                ("read_allowed", "recipient", "-19 hours", "claim_count", 3),
            ],
        },
        {
            "id": CON_A_EXPIRED,
            "owner": USER_A,
            "name": "Игорь К.",
            "role": "coach",
            "purpose": "План тренировок на месяц",
            "claims": [CLAIM_A1, CLAIM_A4],
            "status": "active",
            "created": "-10 days",
            "expires": "-3 days",
            "revoked": None,
            "reason": None,
            "token_key": "TOK_A_EXPIRED",
            "events": [
                ("granted", "owner", "-10 days", "claim_count", 2),
            ],
        },
        {
            "id": CON_A_REVOKED,
            "owner": USER_A,
            "name": "Олег Н.",
            "role": "mentor",
            "purpose": "Обсуждение карьерного шага",
            "claims": [CLAIM_A2],
            "status": "revoked",
            "created": "-5 days",
            "expires": "25 days",
            "revoked": "-2 days",
            "reason": "Цель достигнута",
            "token_key": "TOK_A_REVOKED",
            "events": [
                ("granted", "owner", "-5 days", "claim_count", 1),
                ("revoked", "owner", "-2 days", "revoked", None),
                ("read_denied", "recipient", "-47 hours", "reason", "revoked"),
            ],
        },
        {
            "id": CON_B,
            "owner": USER_B,
            "name": "Ксения В.",
            "role": "coach",
            "purpose": "Подготовка к роли тимлида",
            "claims": [CLAIM_B1],
            "status": "active",
            "created": "-2 hours",
            "expires": "30 days",
            "revoked": None,
            "reason": None,
            "token_key": "TOK_B",
            "events": [
                ("granted", "owner", "-2 hours", "claim_count", 1),
            ],
        },
    ]


def write_secrets(path: Path, values: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        for key, value in values.items():
            handle.write(f"{key}={value}\n")
    os.chmod(path, 0o600)


def _has_revoke_reason(conn) -> bool:
    return conn.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM information_schema.columns
             WHERE table_schema = 'public' AND table_name = 'consents' AND column_name = 'revoke_reason'
        )
        """
    ).fetchone()[0]


def _event_params(consent_id, owner_id, actor, event_type, at, kind, value):
    params = [consent_id, actor]
    if actor == "owner":
        params.append(owner_id)
    params.append(event_type)
    if kind != "revoked":
        params.append(value)
    params.append(at)
    return params


def _insert_event_sql(actor: str, kind: str) -> str:
    actor_id = "%s::text" if actor == "owner" else "NULL"
    if kind == "claim_count":
        details = "jsonb_build_object('claim_count', %s::int)"
    elif kind == "reason":
        details = "jsonb_build_object('reason', %s::text)"
    else:
        details = "jsonb_build_object('has_reason', true, 'via', 'api')"
    return f"""
        INSERT INTO audit_events (consent_id, actor_type, actor_id, event_type, details, created_at)
        VALUES (%s::uuid, %s::text, {actor_id}, %s::text, {details}, clock_timestamp() + %s::interval)
    """


def seed(conn, secrets_out: dict[str, str]) -> None:
    passwords = {"PASS_A": secrets.token_urlsafe(12), "PASS_B": secrets.token_urlsafe(12)}
    secrets_out.update(passwords)
    for (user_id, email, name), key in zip(USERS, ("PASS_A", "PASS_B"), strict=True):
        conn.execute(
            """
            INSERT INTO users (id, email, password_hash, display_name)
            VALUES (%s, %s, %s, %s)
            """,
            (user_id, email, hash_password(passwords[key]), name),
        )
    for claim_id, owner, category, text, status, age in CLAIMS:
        conn.execute(
            """
            INSERT INTO claims (id, owner_id, category, text, status, revision, created_at, updated_at, archived_at)
            VALUES (%s, %s, %s, %s, %s, 1,
                    clock_timestamp() - make_interval(secs => %s),
                    clock_timestamp() - make_interval(secs => %s),
                    CASE WHEN %s = 'archived' THEN clock_timestamp() ELSE NULL END)
            """,
            (claim_id, owner, category, text, status, age, age, status),
        )
    has_reason = _has_revoke_reason(conn)
    for spec in _consent_specs():
        token = secrets.token_urlsafe(32)
        secrets_out[spec["token_key"]] = token
        reason = spec["reason"] if has_reason else None
        if has_reason:
            conn.execute(
                """
                INSERT INTO consents (
                    id, owner_id, recipient_name, recipient_role, purpose, token_hash,
                    status, expires_at, created_at, revoked_at, revoke_reason
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s,
                    clock_timestamp() + %s::interval,
                    clock_timestamp() + %s::interval,
                    CASE WHEN %s::text IS NULL THEN NULL ELSE clock_timestamp() + %s::interval END,
                    %s
                )
                """,
                (
                    spec["id"], spec["owner"], spec["name"], spec["role"], spec["purpose"], token_hash(token),
                    spec["status"], spec["expires"], spec["created"], spec["revoked"], spec["revoked"], reason,
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO consents (
                    id, owner_id, recipient_name, recipient_role, purpose, token_hash,
                    status, expires_at, created_at, revoked_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s,
                    clock_timestamp() + %s::interval,
                    clock_timestamp() + %s::interval,
                    CASE WHEN %s::text IS NULL THEN NULL ELSE clock_timestamp() + %s::interval END
                )
                """,
                (
                    spec["id"], spec["owner"], spec["name"], spec["role"], spec["purpose"], token_hash(token),
                    spec["status"], spec["expires"], spec["created"], spec["revoked"], spec["revoked"],
                ),
            )
        for claim_id in spec["claims"]:
            conn.execute(
                "INSERT INTO consent_claims (consent_id, claim_id, owner_id) VALUES (%s, %s, %s)",
                (spec["id"], claim_id, spec["owner"]),
            )
        for event_type, actor, at, kind, value in spec["events"]:
            conn.execute(
                _insert_event_sql(actor, kind),
                _event_params(spec["id"], spec["owner"], actor, event_type, at, kind, value),
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load fictional ORTA seed data")
    parser.add_argument("--reset", action="store_true", help="TRUNCATE domain tables before loading")
    parser.add_argument("--secrets-file", default=".seed_secrets.env")
    args = parser.parse_args(argv)
    admin_url = os.environ.get("ADMIN_DATABASE_URL")
    if not admin_url:
        print("ADMIN_DATABASE_URL is required", file=sys.stderr)
        return 2
    if args.reset:
        assert_reset_allowed(admin_url)
    secrets_out: dict[str, str] = {}
    with psycopg.connect(admin_url, autocommit=False) as conn:
        if args.reset:
            conn.execute(
                "TRUNCATE users, claims, consents, consent_claims, audit_events RESTART IDENTITY CASCADE"
            )
        else:
            existing = conn.execute("SELECT count(*) FROM users").fetchone()[0]
            if existing:
                print("database is not empty; pass --reset to replace seed data", file=sys.stderr)
                return 2
        seed(conn, secrets_out)
        conn.commit()
    path = Path(args.secrets_file)
    ordered = {
        "PASS_A": secrets_out["PASS_A"],
        "PASS_B": secrets_out["PASS_B"],
        "TOK_A_ACTIVE": secrets_out["TOK_A_ACTIVE"],
        "TOK_A_EXPIRED": secrets_out["TOK_A_EXPIRED"],
        "TOK_A_REVOKED": secrets_out["TOK_A_REVOKED"],
        "TOK_B": secrets_out["TOK_B"],
    }
    write_secrets(path, ordered)
    for key, value in ordered.items():
        print(f"{key}={value}")
    print(f"secrets written to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
