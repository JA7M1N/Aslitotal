"""Load and validate fee rule configs from packages/fee-rules."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from asli_core.fees.config import FeeConfig, RuleSet


class InvalidConfig(ValueError):
    pass


def fee_rules_dir() -> Path:
    """FEE_RULES_DIR, else packages/fee-rules found by walking up from this file."""
    env = os.environ.get("FEE_RULES_DIR")
    if env:
        return Path(env)
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "packages" / "fee-rules"
        if candidate.is_dir():
            return candidate
        candidate = parent / "fee-rules"
        if (candidate / "fee_rules.schema.json").is_file():
            return candidate
    raise FileNotFoundError("packages/fee-rules not found; set FEE_RULES_DIR")


@lru_cache
def _validator() -> Draft202012Validator:
    schema = json.loads((fee_rules_dir() / "fee_rules.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def validate_config(doc: dict[str, Any]) -> FeeConfig:
    """Validate against the JSON Schema plus cross-field rules; return the typed config."""
    errors = sorted(_validator().iter_errors(doc), key=lambda e: list(e.absolute_path))
    if errors:
        e = errors[0]
        where = "/".join(str(p) for p in e.absolute_path) or "(root)"
        raise InvalidConfig(f"{where}: {e.message}")
    cfg = FeeConfig.model_validate(doc)
    ids = [f.id for f in cfg.fees]
    if len(ids) != len(set(ids)):
        raise InvalidConfig("fee ids must be unique")
    refs = [o.fee_id for o in cfg.threshold_overrides]
    refs += [o.fee_id for o in cfg.membership_overrides]
    refs += [o.fee_id for o in cfg.user_flag_overrides]
    refs += list(cfg.gst.applies_to) if cfg.gst else []
    unknown = sorted(set(refs) - set(ids))
    if unknown:
        raise InvalidConfig(f"overrides reference unknown fee ids: {', '.join(unknown)}")
    return cfg


def iter_config_files(root: Path | None = None) -> Iterator[Path]:
    base = (root or fee_rules_dir()) / "configs"
    yield from sorted(base.glob("*/*.json"))


def load_rule_sets(root: Path | None = None) -> list[RuleSet]:
    """All configs on disk as active rule sets (used by the CLI and tests)."""
    out = []
    for path in iter_config_files(root):
        doc = json.loads(path.read_text(encoding="utf-8"))
        out.append(RuleSet(config=validate_config(doc), status="active"))
    return out
