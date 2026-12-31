from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # A start-up error must not quote the environment back into a host's logs.
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    database_url: SecretStr
    migration_database_url: SecretStr | None = None
    test_database_admin_url: SecretStr | None = None
    db_connect_timeout_seconds: int = 3
    # Without a key the rule-based brain answers, and the UI says so.
    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-120b"
    # Tried when the first model is out of quota or down. Set it empty to turn it off.
    groq_fallback_model: str = "openai/gpt-oss-20b"
    # Signs the demo session cookie. A random one is used when unset, so a restart signs
    # everyone out.
    session_secret: SecretStr | None = None
    cookie_secure: bool = False
    # Schema-owner login, used only to delete expired demo copies when the demo is full, so it
    # never stops taking visitors. Unset, nothing is deleted.
    maintenance_database_url: SecretStr | None = None
    # Reverse proxies in front of the API, to find the visitor's address for rate limits.
    proxy_hops: int = 1
    # Every demo session copies the seed data (about 400 KB) and expired copies are not
    # purged, so both numbers are capped.
    max_live_workspaces: int = 200
    max_demo_workspaces: int = 800
