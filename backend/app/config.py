"""Settings from environment variables (12-factor). See .env.example."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = f"sqlite:///{(BASE_DIR / 'chaintrace.db').as_posix()}"
    redis_url: str = "redis://localhost:6379/0"
    # inline = run screenings in the API process (no Redis needed, for local dev); queue = Redis + worker (default)
    queue_mode: str = "queue"

    # data: demo = offline demo dataset only; live = public APIs; auto = demo addresses from the dataset, others live
    data_source: str = "auto"
    etherscan_api_key: str = ""
    etherscan_url: str = "https://api.etherscan.io/v2/api"
    esplora_url: str = "https://blockstream.info/api"
    http_timeout: float = 15.0
    max_retries: int = 3

    max_hops_default: int = 3
    max_hops_limit: int = 4
    max_transactions: int = 1000
    rules_file: str = str(BASE_DIR / "rules.yaml")
    labels_file: str = str(BASE_DIR / "data" / "labels.csv")
    demo_dataset: str = str(BASE_DIR / "data" / "demo_dataset.json")

    # blockchain anchoring (leave rpc_url empty to disable)
    eth_rpc_url: str = ""
    registry_address: str = ""
    registry_deployment_file: str = ""          # JSON written by the Hardhat deploy script {address, abi}
    anchor_private_key: str = ""                # empty = use the node's first unlocked account (Hardhat dev)

    cors_origins: str = "http://localhost:5173,http://localhost:8080"


@lru_cache
def get_settings() -> Settings:
    return Settings()
