from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: SecretStr
    migration_database_url: SecretStr | None = None
    test_database_admin_url: SecretStr | None = None
    db_connect_timeout_seconds: int = 3
    # Without a key the rule-based brain answers, and the UI says so.
    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-120b"
    # Signs the demo session cookie. A random one is used when unset, so a restart signs
    # everyone out.
    session_secret: SecretStr | None = None
    cookie_secure: bool = False
    # Reverse proxies in front of the API, to find the visitor's address for rate limits.
    proxy_hops: int = 1
    # Every demo session copies the seed data (about 400 KB) and expired copies are not
    # purged, so both numbers are capped.
    max_live_workspaces: int = 200
    max_demo_workspaces: int = 800
