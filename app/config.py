from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    db_user: str = "root"
    db_password: str
    db_host: str = "localhost"
    db_port: int = 3306
    db_name: str = "smart_lending"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    demo_mail: bool = False
    issuer_public_key: str = ""
    profile_public_key: str = ""
    auth_key_backup: str = ""
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    require_kyc: bool = True

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()

if len(settings.jwt_secret) < 32 or len(set(settings.jwt_secret)) < 12 or settings.jwt_secret.startswith(("replace-", "your_", "change-me")):
    raise RuntimeError("Set JWT_SECRET to a private random value of at least 32 characters")
