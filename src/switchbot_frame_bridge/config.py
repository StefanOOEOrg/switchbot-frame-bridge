"""Settings of the bridge: read from the environment and an optional .env file.

Precedence: process environment beats the .env file beats the defaults.
Every invalid or missing value raises ConfigError; the message contains the
name of the offending variable.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .errors import ConfigError

MIN_API_KEY_LENGTH = 32
DEFAULT_ENV_FILE = ".env"

TARGET_SIZES: dict[str, tuple[int, int]] = {
    "landscape": (1600, 1200),
    "portrait": (1200, 1600),
}

DEFAULTS: dict[str, str] = {
    "HOST": "127.0.0.1",
    "PORT": "8080",
    "ORIENTATION": "landscape",
    "BG_COLOR": "#FFFFFF",
    "JPEG_QUALITY": "85",
    "RATE_LIMIT_PER_MINUTE": "10",
    "MAX_UPLOAD_BYTES": "20971520",
}


def _required(env: Mapping[str, str], name: str) -> str:
    """Return a required non-empty value or raise a named configuration error."""
    value = env.get(name)
    if not value:
        raise ConfigError(f"{name} is required and must not be empty")
    return value


def _parse_api_keys(value: str | None) -> dict[str, str]:
    """Parse and validate comma-separated ``name:key`` pairs."""
    if not value:
        raise ConfigError("BRIDGE_API_KEYS is required and must not be empty")

    api_keys: dict[str, str] = {}
    for part in value.split(","):
        name, separator, key = part.partition(":")
        name = name.strip()
        key = key.strip()
        if (
            not separator
            or not name
            or not key
            or len(key) < MIN_API_KEY_LENGTH
            or name in api_keys
        ):
            raise ConfigError("BRIDGE_API_KEYS contains an invalid or duplicate pair")
        api_keys[name] = key
    return api_keys


def _integer(name: str, value: str, minimum: int, maximum: int | None = None) -> int:
    """Convert an integer setting and enforce its inclusive bounds."""
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{name} must be an integer") from exc
    if parsed < minimum or (maximum is not None and parsed > maximum):
        raise ConfigError(f"{name} is outside the allowed range")
    return parsed


@dataclass(frozen=True)
class Settings:
    """Validated settings of the bridge."""

    switchbot_token: str
    switchbot_secret: str
    device_id: str
    api_keys: dict[str, str]
    orientation: str
    bg_color: str
    host: str
    port: int
    rate_limit_per_minute: int
    max_upload_bytes: int
    jpeg_quality: int

    @property
    def target_size(self) -> tuple[int, int]:
        """Pixel size (width, height) of the frame for the chosen orientation."""
        return TARGET_SIZES[self.orientation]

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        """Build the settings from a mapping of variable names to values.

        Required: SWITCHBOT_TOKEN, SWITCHBOT_SECRET, SWITCHBOT_DEVICE_ID and
        BRIDGE_API_KEYS; the optional variables fall back to DEFAULTS.
        BRIDGE_API_KEYS holds comma separated `name:key` pairs (one key per
        device). A missing or empty value, a part without ':', an empty name
        or key, a duplicate name or a key shorter than MIN_API_KEY_LENGTH
        raises ConfigError naming BRIDGE_API_KEYS.
        ORIENTATION must be a key of TARGET_SIZES, BG_COLOR must match
        #RRGGBB, PORT must be 1..65535, JPEG_QUALITY 1..100,
        RATE_LIMIT_PER_MINUTE and MAX_UPLOAD_BYTES at least 1. A non-numeric
        or out-of-range value raises ConfigError naming the variable.
        """
        values = {**DEFAULTS, **env}
        orientation = values["ORIENTATION"]
        if orientation not in TARGET_SIZES:
            raise ConfigError("ORIENTATION must be landscape or portrait")

        bg_color = values["BG_COLOR"]
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", bg_color) is None:
            raise ConfigError("BG_COLOR must match #RRGGBB")

        return cls(
            switchbot_token=_required(env, "SWITCHBOT_TOKEN"),
            switchbot_secret=_required(env, "SWITCHBOT_SECRET"),
            device_id=_required(env, "SWITCHBOT_DEVICE_ID"),
            api_keys=_parse_api_keys(env.get("BRIDGE_API_KEYS")),
            orientation=orientation,
            bg_color=bg_color,
            host=values["HOST"],
            port=_integer("PORT", values["PORT"], 1, 65535),
            rate_limit_per_minute=_integer(
                "RATE_LIMIT_PER_MINUTE", values["RATE_LIMIT_PER_MINUTE"], 1
            ),
            max_upload_bytes=_integer("MAX_UPLOAD_BYTES", values["MAX_UPLOAD_BYTES"], 1),
            jpeg_quality=_integer("JPEG_QUALITY", values["JPEG_QUALITY"], 1, 100),
        )


def parse_env_file(text: str) -> dict[str, str]:
    """Parse the text of a .env file into a mapping.

    One KEY=VALUE per line. Empty lines and lines whose first non-blank
    character is '#' are ignored. A leading 'export ' is stripped. The value
    is everything after the first '=' with surrounding whitespace stripped;
    a value wrapped in matching single or double quotes is unquoted. No
    variable expansion and no inline comments. Lines without '=' or with an
    empty key are skipped.
    """
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line.removeprefix("export ")
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def load_settings(env_file: Path | None = None) -> Settings:
    """Load and validate the settings.

    The .env file is env_file, or the path in BRIDGE_ENV_FILE, or
    DEFAULT_ENV_FILE in the working directory. A missing file is not an
    error. The values are merged as {**file values, **os.environ}: the
    process environment wins. Returns Settings.from_env(merged).
    """
    if env_file is None:
        env_file = Path(os.environ.get("BRIDGE_ENV_FILE") or DEFAULT_ENV_FILE)
    try:
        file_values = parse_env_file(env_file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        file_values = {}
    return Settings.from_env({**file_values, **os.environ})
