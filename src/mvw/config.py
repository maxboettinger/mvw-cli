from __future__ import annotations

import math
import tomllib
from pathlib import Path

import platformdirs

from mvw import __version__
from mvw.naming import DEFAULT_TEMPLATE

DEFAULTS: dict = {
    "download_dir": ".",
    "template": DEFAULT_TEMPLATE,
    "resolution": "best",
    "user_agent": f"mvw/{__version__}",
    "page_size": 500,
    "request_timeout": 30.0,
}


class ConfigError(Exception):
    """Invalid config file or config value; the message is user-facing."""


def config_path() -> Path:
    return Path(platformdirs.user_config_dir("mvw")) / "config.toml"


def _read_file(path: Path) -> dict:
    try:
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    except (tomllib.TOMLDecodeError, OSError) as exc:
        raise ConfigError(f"could not read config file {path}: {exc}") from exc


def _check(key: str, value):
    """Return value if it has the type and range of the key's default."""
    default = DEFAULTS[key]
    if isinstance(default, str):
        if not isinstance(value, str):
            raise ConfigError(f"{key} must be text, got {value!r}")
    elif isinstance(default, int):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ConfigError(f"{key} must be an integer, got {value!r}")
        if value < 1:
            raise ConfigError(f"{key} must be at least 1, got {value!r}")
    else:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError(f"{key} must be a number, got {value!r}")
        try:
            finite = math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite or value <= 0:
            raise ConfigError(f"{key} must be above 0, got {value!r}")
    return value


def load(path: Path | None = None) -> dict:
    path = path or config_path()
    cfg = dict(DEFAULTS)
    if path.exists():
        cfg.update(_read_file(path))
    for key in DEFAULTS:
        _check(key, cfg[key])
    return cfg


def _coerce(key: str, value: str):
    default = DEFAULTS[key]
    if not isinstance(default, str):
        try:
            value = type(default)(value)
        except ValueError:
            kind = "an integer" if isinstance(default, int) else "a number"
            raise ConfigError(f"{key} must be {kind}, got {value!r}") from None
    return _check(key, value)


def _dump_toml(data: dict) -> str:
    lines = []
    for k, v in data.items():
        if isinstance(v, bool):
            lines.append(f"{k} = {str(v).lower()}")
        elif isinstance(v, (int, float)):
            lines.append(f"{k} = {v}")
        else:
            escaped = str(v).replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'{k} = "{escaped}"')
    return "\n".join(lines) + "\n"


def set_value(key: str, value: str, path: Path | None = None) -> None:
    if key not in DEFAULTS:
        valid = ", ".join(sorted(DEFAULTS))
        raise ConfigError(f"unknown config key {key!r}; valid keys: {valid}")
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    current: dict = _read_file(path) if path.exists() else {}
    current[key] = _coerce(key, value)
    path.write_text(_dump_toml(current))
