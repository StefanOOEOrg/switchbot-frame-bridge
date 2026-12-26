"""Tests for the SwitchBot device listing helper."""

from __future__ import annotations

import pytest

from switchbot_frame_bridge import devices


class FakeDeviceClient:
    def list_devices(self):
        return [
            {
                "deviceType": "AI Art Frame",
                "deviceName": "Living room",
                "deviceId": "frame-1",
            },
            {
                "deviceType": "Bot",
                "deviceName": "Lamp",
                "deviceId": "bot-1",
            },
        ]


def test_main_prints_fields_and_marks_ai_art_frames(capsys):
    devices.main(FakeDeviceClient())

    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2
    assert "deviceType=AI Art Frame" in lines[0]
    assert "deviceName=Living room" in lines[0]
    assert "deviceId=frame-1" in lines[0]
    assert lines[0].endswith("[AI Art Frame]")
    assert "deviceType=Bot" in lines[1]
    assert "deviceName=Lamp" in lines[1]
    assert "deviceId=bot-1" in lines[1]
    assert "[AI Art Frame]" not in lines[1]


def test_main_needs_only_switchbot_credentials(monkeypatch, capsys):
    monkeypatch.setenv("SWITCHBOT_TOKEN", "token")
    monkeypatch.setenv("SWITCHBOT_SECRET", "secret")
    monkeypatch.delenv("SWITCHBOT_DEVICE_ID", raising=False)
    monkeypatch.delenv("BRIDGE_API_KEYS", raising=False)
    captured = {}
    fake = FakeDeviceClient()

    class FakeHTTPClient:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    def make_client(token, secret, http):
        captured.update(token=token, secret=secret, http=http)
        return fake

    monkeypatch.setattr(devices.httpx, "Client", FakeHTTPClient)
    monkeypatch.setattr(devices, "SwitchBotClient", make_client)

    devices.main()

    assert captured["token"] == "token"
    assert captured["secret"] == "secret"
    assert isinstance(captured["http"], FakeHTTPClient)
    assert "frame-1" in capsys.readouterr().out


def test_main_reports_missing_switchbot_credentials(monkeypatch):
    monkeypatch.delenv("SWITCHBOT_TOKEN", raising=False)
    monkeypatch.delenv("SWITCHBOT_SECRET", raising=False)

    with pytest.raises(SystemExit, match="SWITCHBOT_TOKEN"):
        devices.main()
