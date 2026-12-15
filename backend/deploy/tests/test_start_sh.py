"""Ч14: deploy/start.sh — адрес базы для psycopg 3, TLS для внешней базы, миграции до uvicorn, один процесс."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
START = ROOT / "deploy" / "start.sh"


def run(tmp_path: Path, url: str | None, alembic_fails: int = 0, port: str | None = None):
    bin_ = tmp_path / "bin"
    bin_.mkdir(exist_ok=True)
    log = tmp_path / "calls.log"
    cnt = tmp_path / "alembic.count"
    (bin_ / "alembic").write_text(
        f'#!/bin/sh\nn=$(cat {cnt} 2>/dev/null || echo 0); n=$((n+1)); echo $n > {cnt}\n'
        f'echo "alembic $* $DATABASE_URL" >> {log}\n[ $n -gt {alembic_fails} ]\n')
    (bin_ / "uvicorn").write_text(f'#!/bin/sh\necho "uvicorn $*" >> {log}\n')
    (bin_ / "sleep").write_text("#!/bin/sh\nexit 0\n")
    for f in bin_.iterdir():
        f.chmod(0o755)
    env = {"PATH": f"{bin_}:{os.environ['PATH']}"}
    if url is not None:
        env["DATABASE_URL"] = url
    if port:
        env["PORT"] = port
    p = subprocess.run(["sh", str(START)], env=env, capture_output=True, text=True, cwd=tmp_path)
    return p, (log.read_text().splitlines() if log.exists() else [])


NEON = "postgresql://u:p@ep-x-1.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"


@pytest.mark.parametrize("url, expected", [
    (NEON, "postgresql+psycopg://u:p@ep-x-1.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require&connect_timeout=15"),
    ("postgres://u:p@db.example.com/x", "postgresql+psycopg://u:p@db.example.com/x?sslmode=require&connect_timeout=15"),
    ("postgresql+psycopg://u:p@h.example.com/x?connect_timeout=5", "postgresql+psycopg://u:p@h.example.com/x?connect_timeout=5&sslmode=require"),
    ("postgresql://pulse:pulse@localhost:5432/pulse", "postgresql+psycopg://pulse:pulse@localhost:5432/pulse?connect_timeout=15"),
])
def test_url_normalized(tmp_path, url, expected):
    p, calls = run(tmp_path, url)
    assert p.returncode == 0, p.stderr
    assert calls[0] == f"alembic -c backend/alembic.ini upgrade head {expected}"


def test_migrations_then_single_uvicorn_on_port(tmp_path):
    p, calls = run(tmp_path, NEON, port="12345")
    assert [c.split()[0] for c in calls] == ["alembic", "uvicorn"]
    u = calls[1]
    assert "backend.deploy.asgi:app" in u and "--port 12345" in u and "--workers 1" in u and "--proxy-headers" in u


def test_default_port_is_render_default(tmp_path):
    _, calls = run(tmp_path, NEON)
    assert "--port 10000" in calls[-1]


def test_migration_retry_then_success(tmp_path):
    p, calls = run(tmp_path, NEON, alembic_fails=2)
    assert p.returncode == 0 and [c.split()[0] for c in calls] == ["alembic"] * 3 + ["uvicorn"]


def test_migration_gives_up_and_server_not_started(tmp_path):
    p, calls = run(tmp_path, NEON, alembic_fails=5)
    assert p.returncode != 0 and all(c.startswith("alembic") for c in calls) and len(calls) == 3


def test_missing_database_url(tmp_path):
    p, calls = run(tmp_path, None)
    assert p.returncode == 1 and "DATABASE_URL" in p.stderr and calls == []
