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
    android_dir: str = "/opt/vault-android/wydanie"  # vault.apk i wersja.json z repo kedziu/vault-android

    # KSeF
    ksef_env: str = "test"  # test | demo | prod
    ksef_token: str = ""  # token KSeF z uprawnieniami: wystawianie faktur + dostęp do faktur
    fred_api_key: str = ""  # klucz FRED (Giełda › Wskaźniki); bez niego zakładka pokazuje komunikat
    ksef_auto_send: bool = False  # true: faktura trafia do kolejki KSeF automatycznie po wystawieniu


settings = Settings()
