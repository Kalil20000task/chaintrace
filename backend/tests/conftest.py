import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("QUEUE_MODE", "inline")
os.environ.setdefault("DATA_SOURCE", "demo")
os.environ.setdefault("ETH_RPC_URL", "")
