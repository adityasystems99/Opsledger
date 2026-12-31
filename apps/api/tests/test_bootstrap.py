"""Role URLs for a hosted start-up. The database side is rehearsed in docs/deployment.md."""

from __future__ import annotations

from sqlalchemy import make_url

from app.bootstrap import role_url

OWNER = "postgresql://opsledger_owner:secret@db.internal:5432/opsledger"


def test_role_url_keeps_the_server_and_survives_base64_passwords() -> None:
    password = "Ab/cd+ef=gh@ij:kl%mn"  # noqa: S105  (base64 characters and worse)
    url = make_url(role_url(OWNER, "opsledger_app", password))
    assert (url.username, url.password) == ("opsledger_app", password)
    assert (url.host, url.port, url.database) == ("db.internal", 5432, "opsledger")
