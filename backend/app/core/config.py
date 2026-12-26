from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DATABASE_URL: str = f"sqlite:///{ROOT_DIR / 'twiggy_genie.db'}"
    SECRET_KEY: str = "dev-secret-key-change-in-production-twiggy-genie"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 10080  # 7 days
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    FRONTEND_URL: str = "http://localhost:3000"
    DATASET_DIR: str = str(ROOT_DIR / "twiggy_genie_v1")
    CONFIRMATION_TTL_MINUTES: int = 15
    ORDER_SIMULATOR_INTERVAL_SECONDS: int = 8


settings = Settings()
