"""Load and validate the platform configuration file."""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

from .classify import CONDITION_KEYS, VALID_STATUSES

PACKAGE_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


class ConfigError(ValueError):
    """Raised when a platform file cannot be used."""


def default_config_path() -> str:
    return os.path.join(PACKAGE_DATA, "platforms.json")


def _validate_platform(platform: Any, index: int) -> Dict[str, Any]:
    where = "platform #%d" % (index + 1)
    if not isinstance(platform, dict):
        raise ConfigError("%s is not an object" % where)

    name = platform.get("name")
    if not name or not isinstance(name, str):
        raise ConfigError("%s has no name" % where)
    where = "platform %r" % name

    url = platform.get("url")
    if not url or "{handle}" not in str(url):
        raise ConfigError("%s: url must contain {handle}" % where)

    pattern = platform.get("handle_pattern")
    if pattern is not None:
        try:
            re.compile(pattern)
        except re.error as exc:
            raise ConfigError("%s: bad handle_pattern: %s" % (where, exc))

    rules = platform.get("rules")
    if not isinstance(rules, list) or not rules:
        raise ConfigError("%s: rules must be a non-empty list" % where)

    for position, rule in enumerate(rules):
        if not isinstance(rule, dict):
            raise ConfigError("%s: rule #%d is not an object" % (where, position + 1))
        if rule.get("status") not in VALID_STATUSES:
            raise ConfigError(
                "%s: rule #%d status must be one of %s"
                % (where, position + 1, ", ".join(VALID_STATUSES))
            )
        condition = rule.get("when")
        if not isinstance(condition, dict):
            raise ConfigError("%s: rule #%d has no 'when' object" % (where, position + 1))
        bad = [key for key in condition if key not in CONDITION_KEYS]
        if bad:
            raise ConfigError(
                "%s: rule #%d uses unknown condition key(s): %s"
                % (where, position + 1, ", ".join(bad))
            )

    return platform


def load_config(path: Optional[str] = None) -> Dict[str, Any]:
    """Read a platform file and check it before any request is made."""
    target = path or default_config_path()
    try:
        with open(target, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        raise ConfigError("cannot read %s: %s" % (target, exc))
    except json.JSONDecodeError as exc:
        raise ConfigError("%s is not valid JSON: %s" % (target, exc))

    platforms = data.get("platforms")
    if not isinstance(platforms, list) or not platforms:
        raise ConfigError("%s has no platforms list" % target)

    seen = set()
    for index, platform in enumerate(platforms):
        _validate_platform(platform, index)
        name = platform["name"]
        if name in seen:
            raise ConfigError("duplicate platform name: %s" % name)
        seen.add(name)

    data.setdefault("defaults", {})
    return data


def select_platforms(
    data: Dict[str, Any], only: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Return the platforms to scan, optionally filtered by a name list."""
    platforms = data["platforms"]
    if not only:
        return list(platforms)
    wanted = [part.strip().lower() for part in only.split(",") if part.strip()]
    known = {platform["name"]: platform for platform in platforms}
    missing = [name for name in wanted if name not in known]
    if missing:
        raise ConfigError(
            "unknown platform(s): %s (available: %s)"
            % (", ".join(missing), ", ".join(known))
        )
    return [known[name] for name in wanted]
