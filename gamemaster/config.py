"""Every setting comes from an environment variable with a safe default."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    llm_base_url: str = "http://localhost:11434/v1"
    llm_model: str = "qwen3:4b"
    llm_api_key: str = "none"
    mock: bool = False
    turn_deadline_s: float = 28.0
    world_path: str = "world.yaml"
    db_path: str = "data/game.db"
    log_path: str = "logs/turns.jsonl"


def from_env() -> Settings:
    defaults = Settings()
    env = os.environ.get
    return Settings(
        llm_base_url=env("LLM_BASE_URL", defaults.llm_base_url),
        llm_model=env("LLM_MODEL", defaults.llm_model),
        llm_api_key=env("LLM_API_KEY", defaults.llm_api_key),
        mock=env("MOCK_LLM", "0") == "1",
        turn_deadline_s=float(env("TURN_DEADLINE_S", defaults.turn_deadline_s)),
        world_path=env("WORLD_PATH", defaults.world_path),
        db_path=env("DB_PATH", defaults.db_path),
        log_path=env("LOG_PATH", defaults.log_path),
    )
