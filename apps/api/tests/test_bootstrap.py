"""Role URLs for a hosted start-up. The database side is rehearsed in docs/deployment.md."""

from __future__ import annotations

import os

import pytest
from sqlalchemy import make_url

from app import bootstrap, cli
from app.bootstrap import role_url

OWNER = "postgresql://opsledger_owner:secret@db.internal:5432/opsledger"


def test_role_url_keeps_the_server_and_survives_base64_passwords() -> None:
    password = "Ab/cd+ef=gh@ij:kl%mn"  # noqa: S105  (base64 characters and worse)
    url = make_url(role_url(OWNER, "opsledger_app", password))
    assert (url.username, url.password) == ("opsledger_app", password)
    assert (url.host, url.port, url.database) == ("db.internal", 5432, "opsledger")


def test_setup_only_prepares_the_database_and_does_not_start_the_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monkeypatch.setenv("DATABASE_OWNER_URL", "postgresql://owner:secret@db.example/opsledger")
    monkeypatch.setenv("MIGRATION_DB_PASSWORD", "migrator-password")
    monkeypatch.setenv("APP_DB_PASSWORD", "runtime-password")
    monkeypatch.setenv("DATABASE_URL", "replaced-by-main")
    monkeypatch.setenv("MIGRATION_DATABASE_URL", "replaced-by-main")
    monkeypatch.setattr(bootstrap, "provision", lambda *_: calls.append("provision"))

    def fake_cli(args: list[str]) -> int:
        calls.append(args[0])
        return 0

    monkeypatch.setattr(cli, "main", fake_cli)
    monkeypatch.setattr(os, "execv", lambda *_: calls.append("api"))

    bootstrap.main(["--setup-only"])

    assert calls == ["provision", "setup"]
