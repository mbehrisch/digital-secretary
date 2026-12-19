"""Worker settings: SECRETARY_* environment variables, like the backend.
Secrets come from Docker secret files (*_FILE)."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings, _read_secret


class WorkerSettings(Settings):
    model: str = "claude"  # claude | fake
    claude_model: str = "claude-opus-5-5"
    claude_effort: str = "high"
    anthropic_api_key_file: str | None = "/run/secrets/anthropic_api_key"
    monthly_budget_usd: float | None = 50.0  # reading pauses when reached; None: no limit
    max_attempts: int = 3
    poll_seconds: float = 5.0

    # Watched folder: a Nextcloud folder. Files dropped there are moved into the
    # archive (originals_dir) and become items. Must be on the same volume.
    watch_dir: Path | None = None
    watch_seconds: float = 30.0

    # Gmail, read-only: messages with a label under gmail_label_prefix.
    gmail_token_file: str | None = None  # JSON: client_id, client_secret, refresh_token
    gmail_label_prefix: str = "secretary/"
    gmail_seconds: float = 300.0

    def anthropic_key(self) -> str | None:
        return _read_secret(self.anthropic_api_key_file)
