"""Environment, secret-file and YAML configuration (FR-SEC-001: secrets come from files, never from code)."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml

_VAR = re.compile(r"\$\{([A-Z0-9_]+)(?::-([^}]*))?\}")


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(f"missing environment variable {name}")
    return value


def env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def secret(name: str) -> str:
    """Read NAME_FILE (a Docker secret path) or, failing that, NAME."""
    path = os.environ.get(f"{name}_FILE")
    if path:
        return Path(path).read_text(encoding="utf-8").strip()
    return env(name)


def expand(text: str) -> str:
    """Replace ${VAR} and ${VAR:-default} with environment values."""
    def repl(match: re.Match) -> str:
        value = os.environ.get(match.group(1), match.group(2))
        if value is None:
            raise RuntimeError(f"missing environment variable {match.group(1)}")
        return value
    return _VAR.sub(repl, text)


def load_yaml(path: str | Path) -> dict[str, Any]:
    return yaml.safe_load(expand(Path(path).read_text(encoding="utf-8")))


def database_url(user_var: str = "DB_USER", password_var: str = "DB_PASSWORD") -> str:
    return (f"postgresql+psycopg://{env(user_var)}:{secret(password_var)}"
            f"@{env('DB_HOST')}:{env('DB_PORT', '5432')}/{env('DB_NAME')}")


def copilot_home() -> Path:
    return Path(env("COPILOT_HOME", "/var/copilot"))
