from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: SecretStr
    migration_database_url: SecretStr | None = None
    test_database_admin_url: SecretStr | None = None
    db_connect_timeout_seconds: int = 3
