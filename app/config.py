"""Application configuration. All secrets come from environment variables."""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    """Reads the environment at instantiation, so load_dotenv() can run first."""

    def __init__(self) -> None:
        # If SECRET_KEY is unset a random one is used: sessions reset on restart.
        self.SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
        self.SQLALCHEMY_DATABASE_URI = os.getenv(
            "DATABASE_URL", f"sqlite:///{BASE_DIR / 'instance' / 'restaurant.db'}"
        )
        self.SQLALCHEMY_TRACK_MODIFICATIONS = False

        self.OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
        self.OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        self.OPENAI_TIMEOUT = float(os.getenv("OPENAI_TIMEOUT", "20"))

        # Admin access is disabled unless these are set.
        self.ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
        self.ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "")

        self.RESTAURANT_DATA_FILE = os.getenv(
            "RESTAURANT_DATA_FILE", str(BASE_DIR / "data" / "restaurant.json")
        )

        self.RATELIMIT_ENABLED = _bool("RATELIMIT_ENABLED", True)
        self.RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
        self.CHAT_RATE_LIMIT = os.getenv("CHAT_RATE_LIMIT", "30 per minute")
        self.RESERVATION_RATE_LIMIT = os.getenv("RESERVATION_RATE_LIMIT", "10 per minute")
        self.LOGIN_RATE_LIMIT = os.getenv("LOGIN_RATE_LIMIT", "5 per minute")

        self.SESSION_COOKIE_HTTPONLY = True
        self.SESSION_COOKIE_SAMESITE = "Lax"
        self.SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", False)
        self.MAX_CONTENT_LENGTH = 64 * 1024
        self.LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")


class TestingConfig(Config):
    def __init__(self) -> None:
        super().__init__()
        self.TESTING = True
        self.SECRET_KEY = "test-secret"
        self.SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
        self.OPENAI_API_KEY = ""
        self.ADMIN_PASSWORD = "test-admin-password"
        self.ADMIN_API_KEY = "test-admin-api-key"
        self.RATELIMIT_ENABLED = False


CONFIGS = {"default": Config, "testing": TestingConfig}
