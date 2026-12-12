"""Apply numbered SQL migrations as orta_admin. Re-running is a no-op."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "db" / "migrations"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env.admin", override=False)


def split_sql(script: str) -> list[str]:
    """Split a SQL script on semicolons that are not inside quotes, comments or dollar-quotes."""
    statements: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(script)
    in_single = False
    in_line = False
    in_block = False
    dollar: str | None = None
    while i < n:
        ch = script[i]
        nxt = script[i + 1] if i + 1 < n else ""
        if in_line:
            buf.append(ch)
            if ch == "\n":
                in_line = False
            i += 1
            continue
        if in_block:
            buf.append(ch)
            if ch == "*" and nxt == "/":
                buf.append(nxt)
                i += 2
                in_block = False
                continue
            i += 1
            continue
        if dollar is not None:
            if script.startswith(dollar, i):
                buf.append(dollar)
                i += len(dollar)
                dollar = None
                continue
            buf.append(ch)
            i += 1
            continue
        if in_single:
            buf.append(ch)
            if ch == "'":
                if nxt == "'":
                    buf.append(nxt)
                    i += 2
                    continue
                in_single = False
            i += 1
            continue
        if ch == "-" and nxt == "-":
            buf.append(ch)
            buf.append(nxt)
            i += 2
            in_line = True
            continue
        if ch == "/" and nxt == "*":
            buf.append(ch)
            buf.append(nxt)
            i += 2
            in_block = True
            continue
        if ch == "'":
            in_single = True
            buf.append(ch)
            i += 1
            continue
        if ch == "$":
            j = i + 1
            while j < n and (script[j].isalnum() or script[j] == "_"):
                j += 1
            if j < n and script[j] == "$":
                dollar = script[i : j + 1]
                buf.append(dollar)
                i = j + 1
                continue
        if ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def applied_versions(conn) -> set[str]:
    exists = conn.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM information_schema.tables
             WHERE table_schema = 'public' AND table_name = 'schema_migrations'
        )
        """
    ).fetchone()[0]
    if not exists:
        return set()
    return {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}


def apply_file(conn, path: Path) -> None:
    script = path.read_text(encoding="utf-8")
    for statement in split_sql(script):
        conn.execute(statement)


def main(argv: list[str] | None = None) -> int:
    import os

    parser = argparse.ArgumentParser(description="Apply ORTA SQL migrations")
    parser.add_argument("--to", default=None, help="apply versions up to this one (inclusive), e.g. 001")
    args = parser.parse_args(argv)
    admin_url = os.environ.get("ADMIN_DATABASE_URL")
    if not admin_url:
        print("ADMIN_DATABASE_URL is required", file=sys.stderr)
        return 2
    files = sorted(MIGRATIONS.glob("*.sql"))
    applied_any = False
    with psycopg.connect(admin_url, autocommit=True) as conn:
        done = applied_versions(conn)
        for path in files:
            version = path.name.split("_", 1)[0]
            if args.to is not None and version > args.to:
                continue
            if version in done:
                print(f"already applied {version}")
                continue
            print(f"applying {version} ({path.name})")
            apply_file(conn, path)
            applied_any = True
    if not applied_any:
        print("nothing to apply")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
