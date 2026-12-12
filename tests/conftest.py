"""orta_test database, isolated uvicorn processes, and per-module secrets."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx
import psycopg
import pytest
from dotenv import load_dotenv
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)
load_dotenv(ROOT / ".env.admin", override=False)

# The API process must not inherit orta_admin credentials from the test runner.
_ADMIN_KEYS = (
    "ADMIN_DATABASE_URL",
    "TEST_ADMIN_DATABASE_URL",
    "POSTGRES_PASSWORD",
    "APP_DB_PASSWORD",
)

from tests.constants import SECRETS_FILE  # noqa: E402
from tests.helpers import HTTP_TIMEOUT_S, wait_until  # noqa: E402

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def pytest_collection_modifyitems(items):
    for item in items:
        if any(item.get_closest_marker(marker) for marker in ("skip", "skipif", "xfail")):
            raise pytest.UsageError(f"{item.nodeid}: skip/xfail запрещены в обязательных тестах")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def with_db(url: str, name: str) -> str:
    return url.rsplit("/", 1)[0] + "/" + name


class AppProc:
    """uvicorn process with its own port, database and fault-injection flag."""

    def __init__(self, database_url: str, *, fault_injection: bool):
        self.port = _free_port()
        self.log_path = tempfile.NamedTemporaryFile(delete=False, prefix="orta-app-", suffix=".log").name
        self.env = {
            key: value for key, value in os.environ.items() if key not in _ADMIN_KEYS
        }
        self.env.update(
            {
                "APP_ENV": "test",
                "DATABASE_URL": database_url,
                "ENABLE_TEST_FAULT_INJECTION": "true" if fault_injection else "false",
                "PYTHONUNBUFFERED": "1",
                "ORTA_DISABLE_DOTENV": "1",
            }
        )
        self.proc = None
        self._log = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def healthy(self) -> bool:
        try:
            return httpx.get(self.base_url + "/api/health", timeout=2).status_code == 200
        except httpx.HTTPError:
            return False

    def start(self):
        self._log = open(self.log_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--no-access-log",
            ],
            env=self.env,
            cwd=ROOT,
            stdout=self._log,
            stderr=subprocess.STDOUT,
        )
        try:
            wait_until(self.healthy, timeout=20)
        except Exception:
            self.stop()
            raise

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        if self._log and not self._log.closed:
            self._log.close()

    def restart(self):
        self.stop()
        self.start()


def run_seed(admin_url: str, secrets_file: str):
    subprocess.run(
        [sys.executable, "-m", "app.seed", "--reset", "--secrets-file", secrets_file],
        env={**os.environ, "APP_ENV": "test", "ADMIN_DATABASE_URL": admin_url},
        cwd=ROOT,
        check=True,
    )


def _require_env():
    missing = [name for name in ("TEST_DATABASE_URL", "TEST_ADMIN_DATABASE_URL", "JWT_SECRET") if not os.environ.get(name)]
    if missing:
        pytest.fail(f"missing environment variables: {', '.join(missing)}")


@pytest.fixture(scope="session")
def test_db():
    _require_env()
    admin = os.environ["TEST_ADMIN_DATABASE_URL"]
    subprocess.run(
        [sys.executable, "-m", "scripts.migrate"],
        env={**os.environ, "ADMIN_DATABASE_URL": admin},
        cwd=ROOT,
        check=True,
    )
    run_seed(admin, str(SECRETS_FILE))
    return {"admin_url": admin, "app_url": os.environ["TEST_DATABASE_URL"]}


@pytest.fixture(scope="module")
def fresh_seed(test_db, request):
    if request.module.__name__.rsplit(".", 1)[-1] in {"test_01_crud", "test_02_validation", "test_06_access"}:
        run_seed(test_db["admin_url"], str(SECRETS_FILE))


def read_secrets(path=SECRETS_FILE) -> dict[str, str]:
    out = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                out[key.strip()] = value.strip().strip("'\"")
    return out


@pytest.fixture(scope="module")
def secrets(fresh_seed):
    return read_secrets()


def _login(base_url: str, email: str, password: str) -> dict:
    response = httpx.post(
        base_url + "/api/auth/login",
        json={"email": email, "password": password},
        timeout=HTTP_TIMEOUT_S,
    )
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["token"]}


@pytest.fixture(scope="session")
def app(test_db):
    proc = AppProc(test_db["app_url"], fault_injection=True)
    proc.start()
    yield proc
    proc.stop()


@pytest.fixture(scope="session")
def base_url(app):
    return app.base_url


@pytest.fixture
def app_no_faults(test_db):
    proc = AppProc(test_db["app_url"], fault_injection=False)
    proc.start()
    yield proc
    proc.stop()


@pytest.fixture
def app_restartable(test_db):
    proc = AppProc(test_db["app_url"], fault_injection=True)
    proc.start()
    yield proc
    proc.stop()


@pytest.fixture
def isolated_db(test_db):
    def make(name: str):
        with psycopg.connect(with_db(test_db["admin_url"], "postgres"), autocommit=True) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
                (name,),
            )
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(name)))
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        return {"admin_url": with_db(test_db["admin_url"], name), "app_url": with_db(test_db["app_url"], name)}

    return make


@pytest.fixture(scope="module")
def api_a(base_url, secrets):
    with httpx.Client(
        base_url=base_url,
        headers=_login(base_url, "anna@orta.test", secrets["PASS_A"]),
        timeout=HTTP_TIMEOUT_S,
    ) as session:
        yield session


@pytest.fixture(scope="module")
def api_b(base_url, secrets):
    with httpx.Client(
        base_url=base_url,
        headers=_login(base_url, "boris@orta.test", secrets["PASS_B"]),
        timeout=HTTP_TIMEOUT_S,
    ) as session:
        yield session


@pytest.fixture(scope="module")
def auth_a(api_a):
    return {"Authorization": api_a.headers["Authorization"]}


@pytest.fixture(scope="module")
def tok_a_active(secrets):
    return secrets["TOK_A_ACTIVE"]


@pytest.fixture(scope="module")
def tok_a_expired(secrets):
    return secrets["TOK_A_EXPIRED"]


@pytest.fixture(scope="module")
def tok_a_revoked(secrets):
    return secrets["TOK_A_REVOKED"]


@pytest.fixture(scope="module")
def tok_b(secrets):
    return secrets["TOK_B"]


@pytest.fixture
def db(test_db):
    with psycopg.connect(test_db["admin_url"], autocommit=True) as conn:
        yield conn


@pytest.fixture
def app_db(test_db):
    with psycopg.connect(test_db["app_url"], autocommit=False) as conn:
        yield conn


@pytest.fixture
def health(base_url):
    response = httpx.get(base_url + "/api/health", timeout=HTTP_TIMEOUT_S)
    assert response.status_code == 200, response.text
    return response.json()
