"""Tests for the settings: the .env parser, validation and precedence."""

from __future__ import annotations

from pathlib import Path

import pytest

from switchbot_frame_bridge.config import (
    TARGET_SIZES,
    Settings,
    load_settings,
    parse_env_file,
)
from switchbot_frame_bridge.errors import ConfigError

GOOD_KEY = "k" * 32

ENV_VARIABLES = (
    "PORT",
    "SWITCHBOT_TOKEN",
    "SWITCHBOT_SECRET",
    "SWITCHBOT_DEVICE_ID",
    "BRIDGE_API_KEYS",
)


def valid_env(**overrides: str) -> dict[str, str]:
    """A complete valid environment."""
    env = {
        "SWITCHBOT_TOKEN": "token",
        "SWITCHBOT_SECRET": "secret",
        "SWITCHBOT_DEVICE_ID": "device-1",
        "BRIDGE_API_KEYS": f"iphone:{GOOD_KEY}",
    }
    env.update(overrides)
    return env


def write_env_file(path: Path, **overrides: str) -> None:
    """Write a .env file holding a complete valid environment."""
    path.write_text("".join(f"{key}={value}\n" for key, value in valid_env(**overrides).items()))


def test_defaults_fill_the_optional_settings():
    settings = Settings.from_env(valid_env())
    assert settings.host == "127.0.0.1"
    assert settings.port == 8080
    assert settings.orientation == "landscape"
    assert settings.target_size == (1600, 1200)
    assert settings.bg_color == "#FFFFFF"
    assert settings.jpeg_quality == 85
    assert settings.rate_limit_per_minute == 10
    assert settings.max_upload_bytes == 20971520
    assert settings.api_keys == {"iphone": GOOD_KEY}


def test_target_sizes_table():
    assert TARGET_SIZES == {"landscape": (1600, 1200), "portrait": (1200, 1600)}


def test_portrait_orientation_switches_the_target_size():
    settings = Settings.from_env(valid_env(ORIENTATION="portrait"))
    assert settings.target_size == (1200, 1600)


def test_two_device_keys_are_parsed():
    second = "z" * 40
    settings = Settings.from_env(valid_env(BRIDGE_API_KEYS=f"iphone:{GOOD_KEY}, android:{second}"))
    assert settings.api_keys == {"iphone": GOOD_KEY, "android": second}


@pytest.mark.parametrize("name", ["SWITCHBOT_TOKEN", "SWITCHBOT_SECRET", "SWITCHBOT_DEVICE_ID"])
def test_missing_required_value_names_the_variable(name):
    env = valid_env()
    del env[name]
    with pytest.raises(ConfigError, match=name):
        Settings.from_env(env)


@pytest.mark.parametrize(
    "value",
    [
        "",
        "no-colon",
        "iphone:",
        ":only-key",
        f"iphone:{'k' * 31}",
        f"a:{GOOD_KEY},a:{GOOD_KEY}",
    ],
)
def test_invalid_api_keys_name_the_variable(value):
    with pytest.raises(ConfigError, match="BRIDGE_API_KEYS"):
        Settings.from_env(valid_env(BRIDGE_API_KEYS=value))


def test_missing_api_keys_name_the_variable():
    env = valid_env()
    del env["BRIDGE_API_KEYS"]
    with pytest.raises(ConfigError, match="BRIDGE_API_KEYS"):
        Settings.from_env(env)


@pytest.mark.parametrize("value", ["square", "LANDSCAPE", ""])
def test_invalid_orientation(value):
    with pytest.raises(ConfigError, match="ORIENTATION"):
        Settings.from_env(valid_env(ORIENTATION=value))


@pytest.mark.parametrize("value", ["#fff", "FFFFFF", "#GGGGGG", "white"])
def test_invalid_bg_color(value):
    with pytest.raises(ConfigError, match="BG_COLOR"):
        Settings.from_env(valid_env(BG_COLOR=value))


@pytest.mark.parametrize("value", ["0", "65536", "abc"])
def test_invalid_port(value):
    with pytest.raises(ConfigError, match="PORT"):
        Settings.from_env(valid_env(PORT=value))


@pytest.mark.parametrize("value", ["0", "101", "high"])
def test_invalid_jpeg_quality(value):
    with pytest.raises(ConfigError, match="JPEG_QUALITY"):
        Settings.from_env(valid_env(JPEG_QUALITY=value))


@pytest.mark.parametrize("value", ["0", "-1", "ten"])
def test_invalid_rate_limit(value):
    with pytest.raises(ConfigError, match="RATE_LIMIT_PER_MINUTE"):
        Settings.from_env(valid_env(RATE_LIMIT_PER_MINUTE=value))


def test_zero_upload_limit_is_rejected():
    with pytest.raises(ConfigError, match="MAX_UPLOAD_BYTES"):
        Settings.from_env(valid_env(MAX_UPLOAD_BYTES="0"))


def test_boundary_values_are_accepted():
    settings = Settings.from_env(valid_env(PORT="65535", JPEG_QUALITY="100", MAX_UPLOAD_BYTES="1"))
    assert settings.port == 65535
    assert settings.jpeg_quality == 100
    assert settings.max_upload_bytes == 1


def test_parse_env_file_basic():
    text = "# a comment\n\nA=1\nexport B=two\nC='three four'\nD=\"five\"\n"
    assert parse_env_file(text) == {"A": "1", "B": "two", "C": "three four", "D": "five"}


def test_parse_env_file_keeps_equals_and_hash_in_the_value():
    assert parse_env_file("E=a=b\nBG_COLOR=#FFFFFF\n") == {
        "E": "a=b",
        "BG_COLOR": "#FFFFFF",
    }


def test_parse_env_file_skips_lines_without_a_key():
    assert parse_env_file("broken\n=no-key\n  \nA=1\n") == {"A": "1"}


def test_load_settings_reads_the_file(tmp_path, monkeypatch):
    for name in ENV_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    env_file = tmp_path / ".env"
    write_env_file(env_file, PORT="9000")
    settings = load_settings(env_file=env_file)
    assert settings.port == 9000


def test_process_environment_beats_the_file(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    write_env_file(env_file, PORT="9000")
    monkeypatch.setenv("PORT", "9999")
    settings = load_settings(env_file=env_file)
    assert settings.port == 9999


def test_bridge_env_file_override(tmp_path, monkeypatch):
    env_file = tmp_path / "custom.env"
    write_env_file(env_file, PORT="9100")
    for name in ENV_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BRIDGE_ENV_FILE", str(env_file))
    settings = load_settings()
    assert settings.port == 9100


def test_missing_file_is_not_an_error(tmp_path, monkeypatch):
    for name in ENV_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    for key, value in valid_env().items():
        if key != "BRIDGE_API_KEYS":
            monkeypatch.setenv(key, value)
    monkeypatch.setenv("BRIDGE_API_KEYS", f"iphone:{GOOD_KEY}")
    settings = load_settings(env_file=tmp_path / "missing.env")
    assert settings.port == 8080
