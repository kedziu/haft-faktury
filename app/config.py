from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_prefix="INVOICE_", extra="ignore")

    database_url: str = f"sqlite:///{BASE_DIR / 'data' / 'invoice.db'}"
    secret_key: str = "dev-only-change-me"
    admin_user: str = "admin"
    admin_password_hash: str = ""
    session_https_only: bool = False

    # KSeF — faza 2
    ksef_env: str = "test"  # test | demo | prod
    ksef_base_url: str = ""  # do uzupełnienia z dokumentacji MF dla wybranego środowiska
    ksef_token: str = ""


settings = Settings()
