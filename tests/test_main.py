"""Tests for CLI startup errors and server invocation."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

import switchbot_frame_bridge.__main__ as main_module
from switchbot_frame_bridge.config import Settings
from switchbot_frame_bridge.errors import ConfigError

SRC = Path(__file__).resolve().parents[1] / "src"
GOOD_KEY = "k" * 32


def _run_module(module: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run a module with an otherwise empty environment."""
    return subprocess.run(
        [sys.executable, "-m", module],
        cwd=cwd,
        env={"PYTHONPATH": str(SRC)},
        capture_output=True,
        text=True,
        check=False,
    )


def test_main_converts_config_error_to_readable_system_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    load_settings = Mock(side_effect=ConfigError("SWITCHBOT_TOKEN is required"))
    monkeypatch.setattr(main_module, "load_settings", load_settings)

    with pytest.raises(SystemExit) as exc_info:
        main_module.main()

    assert str(exc_info.value) == "configuration error: SWITCHBOT_TOKEN is required"


def test_module_without_configuration_prints_one_readable_error(tmp_path: Path) -> None:
    result = _run_module("switchbot_frame_bridge", tmp_path)

    assert result.returncode == 1
    assert result.stderr == (
        "configuration error: SWITCHBOT_TOKEN is required and must not be empty\n"
    )
    assert "Traceback" not in result.stdout + result.stderr


def test_main_serves_app_with_valid_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings.from_env(
        {
            "SWITCHBOT_TOKEN": "token",
            "SWITCHBOT_SECRET": "secret",
            "SWITCHBOT_DEVICE_ID": "device-1",
            "BRIDGE_API_KEYS": f"iphone:{GOOD_KEY}",
            "HOST": "0.0.0.0",
            "PORT": "9090",
        }
    )
    app = object()
    create_app = Mock(return_value=app)
    run = Mock()
    monkeypatch.setattr(main_module, "load_settings", Mock(return_value=settings))
    monkeypatch.setattr(main_module, "create_app", create_app)
    monkeypatch.setattr(main_module.uvicorn, "run", run)

    main_module.main()

    create_app.assert_called_once_with(settings)
    run.assert_called_once_with(app, host=settings.host, port=settings.port)


def test_devices_module_keeps_missing_credentials_behavior(tmp_path: Path) -> None:
    result = _run_module("switchbot_frame_bridge.devices", tmp_path)

    assert result.returncode == 1
    assert result.stderr == "SWITCHBOT_TOKEN and SWITCHBOT_SECRET are required\n"
    assert "Traceback" not in result.stdout + result.stderr
