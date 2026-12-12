"""Write the live OpenAPI document to docs/openapi.json."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

for _admin_key in ("ADMIN_DATABASE_URL", "TEST_ADMIN_DATABASE_URL", "POSTGRES_PASSWORD", "APP_DB_PASSWORD"):
    os.environ.pop(_admin_key, None)

from app.main import app  # noqa: E402


def main() -> int:
    destination = ROOT / "docs" / "openapi.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
