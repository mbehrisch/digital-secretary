from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict


def _read_secret(path: str | None) -> str | None:
    return Path(path).read_text().strip() if path and Path(path).exists() else None


class Settings(BaseSettings):
    """Reads SECRETARY_* environment variables. Secrets come from Docker secret
    files (*_FILE), never from plain environment variables in production."""

    model_config = SettingsConfigDict(env_prefix="SECRETARY_")

    env: str = "dev"  # dev | prod
    # Deadlines are calendar days in Michael's time zone, not the server's.
    timezone: str = "Europe/Amsterdam"
    store: str = "memory"  # memory | neo4j
    neo4j_uri: str = "bolt://neo4j:7687"
    neo4j_user: str = "neo4j"
    neo4j_password_file: str | None = "/run/secrets/neo4j_password"  # noqa: S105 (a path)
    neo4j_password: str | None = None  # dev only
    audit_dir: Path = Path("/data/audit")
    # Originals: a Nextcloud folder mounted into the backend and worker.
    originals_dir: Path = Path("/data/originals")
    modules_dir: Path | None = None  # None: <repo>/modules, or /app/modules in the image
    # Claude spending per calendar month: the worker pauses reading and drafting
    # when reached, the Today screen shows it. None: no limit.
    monthly_budget_usd: float | None = 50.0

    # Login
    host: str = "localhost"  # the name in the browser; also the passkey RP ID
    session_secret_file: str | None = "/run/secrets/session_secret"  # noqa: S105 (a path)
    session_secret: str | None = None  # dev and tests only
    session_hours: int = 12
    cookie_secure: bool = True
    # Only for local development without Caddy, e.g. http://localhost:5173
    # (browsers allow passkeys on plain http://localhost).
    dev_origin: str | None = None

    def today(self) -> date:
        return datetime.now(ZoneInfo(self.timezone)).date()

    @property
    def origin(self) -> str:
        return self.dev_origin or f"https://{self.host}"

    def session_key(self) -> str:
        secret = _read_secret(self.session_secret_file) or self.session_secret
        if not secret or len(secret) < 32:
            raise RuntimeError("session secret missing or shorter than 32 characters")
        return secret

    def neo4j_secret(self) -> str:
        secret = _read_secret(self.neo4j_password_file) or self.neo4j_password
        if not secret:
            raise RuntimeError("Neo4j password missing: set SECRETARY_NEO4J_PASSWORD_FILE")
        return secret


@lru_cache
def get_settings() -> Settings:
    return Settings()
