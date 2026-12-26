"""Settings of the bridge: read from the environment and an optional .env file.

Precedence: process environment beats the .env file beats the defaults.
Every invalid or missing value raises ConfigError; the message contains the
name of the offending variable.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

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
        raise NotImplementedError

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
        raise NotImplementedError


def parse_env_file(text: str) -> dict[str, str]:
    """Parse the text of a .env file into a mapping.

    One KEY=VALUE per line. Empty lines and lines whose first non-blank
    character is '#' are ignored. A leading 'export ' is stripped. The value
    is everything after the first '=' with surrounding whitespace stripped;
    a value wrapped in matching single or double quotes is unquoted. No
    variable expansion and no inline comments. Lines without '=' or with an
    empty key are skipped.
    """
    raise NotImplementedError


def load_settings(env_file: Path | None = None) -> Settings:
    """Load and validate the settings.

    The .env file is env_file, or the path in BRIDGE_ENV_FILE, or
    DEFAULT_ENV_FILE in the working directory. A missing file is not an
    error. The values are merged as {**file values, **os.environ}: the
    process environment wins. Returns Settings.from_env(merged).
    """
    raise NotImplementedError
