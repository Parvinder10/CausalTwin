from pathlib import Path
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "CausalTwin"
    app_version: str = "1.0.0"
    tick_interval_seconds: float = 1.0
    history_window_size: int = 240
    rediscovery_interval_ticks: int = 8
    bootstrap_samples: int = 16
    pc_alpha: float = 0.015
    default_target_failure_prob: float = 0.15
    frontend_dist_dir: Path = Path(__file__).resolve().parent.parent / "frontend" / "dist"


settings = Settings()
