from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def _read_secret(path: str | None) -> str | None:
    return Path(path).read_text().strip() if path and Path(path).exists() else None


class Settings(BaseSettings):
    """Reads SECRETARY_* environment variables. Secrets come from Docker secret
    files (*_FILE), never from plain environment variables in production."""

    model_config = SettingsConfigDict(env_prefix="SECRETARY_")

    env: str = "dev"  # dev | prod
    store: str = "memory"  # memory | neo4j
    neo4j_uri: str = "bolt://neo4j:7687"
    neo4j_user: str = "neo4j"
    neo4j_password_file: str | None = "/run/secrets/neo4j_password"  # noqa: S105 (a path)
    neo4j_password: str | None = None  # dev only
    audit_dir: Path = Path("/data/audit")

    def neo4j_secret(self) -> str:
        secret = _read_secret(self.neo4j_password_file) or self.neo4j_password
        if not secret:
            raise RuntimeError("Neo4j password missing: set SECRETARY_NEO4J_PASSWORD_FILE")
        return secret


@lru_cache
def get_settings() -> Settings:
    return Settings()
