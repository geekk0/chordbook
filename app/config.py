from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    database_url: str = "postgresql+asyncpg://chordbook:chordbook@localhost:5432/chordbook"
    # Used only by pytest; the database name must end with "_test" (the suite truncates tables).
    test_database_url: str = (
        "postgresql+asyncpg://chordbook:chordbook@localhost:55432/chordbook_test"
    )
    secret_key: str = ""
    # Static bearer token of the single user. Empty = every protected endpoint is closed.
    api_token: str = ""


settings = Settings()
