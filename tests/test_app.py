"""Offline tests for the HTTP API, authentication, limits and logging."""

from __future__ import annotations

import base64
import json
import logging
from io import BytesIO

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import switchbot_frame_bridge.__main__ as main_module
from switchbot_frame_bridge import app as app_module
from switchbot_frame_bridge.config import Settings
from switchbot_frame_bridge.errors import SwitchBotError
from switchbot_frame_bridge.switchbot import API_BASE_URL, SwitchBotClient, UploadResult

KEY_A = "a" * 32
KEY_B = "b" * 32


def make_settings(**overrides: object) -> Settings:
    values = {
        "switchbot_token": "switchbot-token",
        "switchbot_secret": "switchbot-secret",
        "device_id": "device-1",
        "api_keys": {"alice": KEY_A, "bob": KEY_B},
        "orientation": "landscape",
        "bg_color": "#FFFFFF",
        "host": "127.0.0.1",
        "port": 8080,
        "rate_limit_per_minute": 10,
        "max_upload_bytes": 1_000_000,
        "jpeg_quality": 85,
    }
    values.update(overrides)
    return Settings(**values)


def png_bytes() -> bytes:
    output = BytesIO()
    Image.new("RGB", (20, 20), (10, 20, 30)).save(output, format="PNG")
    return output.getvalue()


class FakeSwitchBot:
    def __init__(self, result=None, error=None):
        self.result = result or UploadResult(deleted=0, remaining_count=None)
        self.error = error
        self.calls = []

    def upload_with_cleanup(self, device_id: str, jpeg_bytes: bytes):
        self.calls.append((device_id, jpeg_bytes))
        if self.error is not None:
            raise self.error
        return self.result


def make_client(settings=None, fake=None) -> TestClient:
    fake = fake or FakeSwitchBot()
    return TestClient(app_module.create_app(settings or make_settings(), client=fake))


def raw_upload(client: TestClient, key: str = KEY_A, data: bytes | None = None, **kwargs):
    headers = {"X-API-Key": key, "Content-Type": "image/png"}
    headers.update(kwargs.pop("headers", {}))
    return client.post(
        "/upload",
        content=png_bytes() if data is None else data,
        headers=headers,
        **kwargs,
    )


def test_only_health_and_upload_routes_are_exposed():
    app = app_module.create_app(make_settings(), client=FakeSwitchBot())

    routes = {(route.path, tuple(sorted(route.methods))) for route in app.routes}
    assert routes == {("/health", ("GET",)), ("/upload", ("POST",))}
    with TestClient(app) as client:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == 404


def test_health_needs_no_key():
    response = make_client().get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "unknown"}])
def test_missing_or_unknown_key_is_401_without_switchbot_call(headers):
    fake = FakeSwitchBot()
    client = make_client(fake=fake)

    response = client.post(
        "/upload",
        content=png_bytes(),
        headers={**headers, "Content-Type": "image/png"},
    )

    assert response.status_code == 401
    assert "detail" in response.json()
    assert fake.calls == []


def test_content_length_over_limit_is_413_without_switchbot_call():
    fake = FakeSwitchBot()
    client = make_client(settings=make_settings(max_upload_bytes=4), fake=fake)

    response = raw_upload(client, data=b"12345")

    assert response.status_code == 413
    assert fake.calls == []


def test_streamed_body_over_limit_is_413_despite_content_length():
    fake = FakeSwitchBot()
    client = make_client(settings=make_settings(max_upload_bytes=4), fake=fake)

    response = raw_upload(client, data=b"12345", headers={"Content-Length": "1"})

    assert response.status_code == 413
    assert fake.calls == []


def test_raw_image_success_returns_prepared_byte_count_and_cleanup_result():
    fake = FakeSwitchBot(result=UploadResult(deleted=1, remaining_count=7))
    client = make_client(fake=fake)

    response = raw_upload(client)

    assert response.status_code == 200
    jpeg = fake.calls[0][1]
    assert fake.calls[0][0] == "device-1"
    assert jpeg.startswith(b"\xff\xd8")
    assert response.json() == {
        "status": "ok",
        "bytes": len(jpeg),
        "deleted": 1,
        "remaining_count": 7,
    }


def test_multipart_image_is_prepared_and_passed_intact():
    fake = FakeSwitchBot()
    client = make_client(fake=fake)
    source = png_bytes()

    response = client.post(
        "/upload",
        files={"image": ("photo.png", source, "image/png")},
        headers={"X-API-Key": KEY_A},
    )

    assert response.status_code == 200
    expected = app_module.prepare_image(source, "landscape", "#FFFFFF", 85)
    assert fake.calls[0][1] == expected
    assert response.json()["bytes"] == len(expected)


def test_multipart_reaches_switchbot_as_the_same_prepared_jpeg():
    source = png_bytes()
    expected = app_module.prepare_image(source, "landscape", "#FFFFFF", 85)
    received = {}

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        encoded = payload["parameter"]["imageBase64"].split(",", 1)[1]
        received["jpeg"] = base64.b64decode(encoded)
        return httpx.Response(200, json={"statusCode": 100})

    with httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url=API_BASE_URL,
    ) as http_client:
        switchbot = SwitchBotClient("token", "secret", http_client)
        with TestClient(app_module.create_app(make_settings(), client=switchbot)) as client:
            response = client.post(
                "/upload",
                files={"image": ("photo.png", source, "image/png")},
                headers={"X-API-Key": KEY_A},
            )

    assert response.status_code == 200
    assert received["jpeg"] == expected


def test_multipart_without_image_part_is_400():
    fake = FakeSwitchBot()
    client = make_client(fake=fake)

    response = client.post(
        "/upload",
        files={"other": ("note.txt", b"note", "text/plain")},
        headers={"X-API-Key": KEY_A},
    )

    assert response.status_code == 400
    assert fake.calls == []


def test_multipart_part_with_non_image_type_is_415():
    fake = FakeSwitchBot()
    client = make_client(fake=fake)

    response = client.post(
        "/upload",
        files={"image": ("note.txt", b"note", "text/plain")},
        headers={"X-API-Key": KEY_A},
    )

    assert response.status_code == 415
    assert fake.calls == []


def test_raw_non_image_content_type_is_415():
    fake = FakeSwitchBot()
    client = make_client(fake=fake)

    response = raw_upload(client, data=b"note", headers={"Content-Type": "text/plain"})

    assert response.status_code == 415
    assert fake.calls == []


def test_unusable_image_is_400_without_switchbot_call():
    fake = FakeSwitchBot()
    client = make_client(fake=fake)

    response = raw_upload(client, data=b"not an image")

    assert response.status_code == 400
    assert fake.calls == []


def test_switchbot_error_is_502_without_secrets_or_internals():
    fake = FakeSwitchBot(error=SwitchBotError("token=switchbot-token secret=switchbot-secret"))
    client = make_client(fake=fake)

    response = raw_upload(client)

    assert response.status_code == 502
    assert "detail" in response.json()
    assert "switchbot-token" not in response.text
    assert "switchbot-secret" not in response.text
    assert "Traceback" not in response.text


def test_rate_limit_is_per_key_and_has_retry_after():
    settings = make_settings(rate_limit_per_minute=1)
    fake = FakeSwitchBot()
    client = make_client(settings=settings, fake=fake)

    assert raw_upload(client, key=KEY_A).status_code == 200
    limited = raw_upload(client, key=KEY_A)
    assert limited.status_code == 429
    assert limited.headers["Retry-After"]
    assert len(fake.calls) == 1

    assert raw_upload(client, key=KEY_B).status_code == 200
    assert len(fake.calls) == 2


def test_upload_log_contains_key_name_byte_count_and_result_only(caplog):
    caplog.set_level(logging.INFO, logger="switchbot_frame_bridge.app")
    client = make_client()

    response = raw_upload(client)

    assert response.status_code == 200
    records = [record for record in caplog.records if record.name == "switchbot_frame_bridge.app"]
    assert len(records) == 1
    message = records[0].getMessage()
    assert "alice" in message
    assert "bytes=" in message
    assert "result=ok" in message
    assert KEY_A not in message
    assert "switchbot-token" not in message


def test_module_entrypoint_uses_configured_host_and_port(monkeypatch):
    settings = make_settings(host="0.0.0.0", port=9123)
    calls = {}
    monkeypatch.setattr(main_module, "load_settings", lambda: settings)
    monkeypatch.setattr(main_module, "create_app", lambda value: ("app", value))
    monkeypatch.setattr(
        main_module.uvicorn,
        "run",
        lambda app, host, port: calls.update(app=app, host=host, port=port),
    )

    main_module.main()

    assert calls == {"app": ("app", settings), "host": "0.0.0.0", "port": 9123}
