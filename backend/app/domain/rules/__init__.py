from pathlib import Path

import yaml

from app.domain.rules.base import RiskRule
from app.domain.rules.rules import RULES


class RuleFactory:
    """Factory method: builds the active rule strategies from configuration (rules.yaml)."""

    @staticmethod
    def from_config(config: dict) -> list[RiskRule]:
        rules = []
        for name, cfg in (config.get("rules") or {}).items():
            cfg = dict(cfg or {})
            if not cfg.pop("enabled", True):
                continue
            if name not in RULES:
                raise ValueError(f"Unknown rule '{name}' in configuration. Known rules: {sorted(RULES)}")
            rules.append(RULES[name](**cfg))
        return rules

    @staticmethod
    def from_file(path: str | Path) -> list[RiskRule]:
        return RuleFactory.from_config(yaml.safe_load(Path(path).read_text()) or {})


__all__ = ["RiskRule", "RuleFactory", "RULES"]
