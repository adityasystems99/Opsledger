"""Start-up settings: a configuration error must not echo the environment."""

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_a_settings_error_does_not_quote_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_not-a-real-key-0123456789")
    with pytest.raises(ValidationError) as caught:
        Settings()  # type: ignore[call-arg]
    assert "database_url" in str(caught.value)
    assert "gsk_" not in str(caught.value)
