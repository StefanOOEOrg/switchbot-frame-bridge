"""Offline tests for the signed SwitchBot API v1.1 client."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from contextlib import contextmanager

import httpx
import pytest

from switchbot_frame_bridge.errors import AlbumFullError, SwitchBotError
from switchbot_frame_bridge.switchbot import (
    API_BASE_URL,
    SwitchBotClient,
    UploadResult,
    sign_headers,
)

TOKEN = "token"
SECRET = "secret"
T = "1700000000123"
NONCE = "nonce"
EXPECTED_SIGN = "36UWP7YEXXL7QRXWU/O+NIFTSBDXNHJAVZ9NGOV462K="
JPEG = b"\xff\xd8jpeg-bytes"


def api_response(status_code: int, body: dict | None = None) -> httpx.Response:
    """Build an API response with a statusCode and an optional body."""
    payload = {"statusCode": status_code, "message": "test response"}
    if body is not None:
        payload["body"] = body
    return httpx.Response(200, json=payload)


def assert_signed(request: httpx.Request) -> None:
    """Assert the fixed signature and the other authentication headers."""
    assert request.headers["Authorization"] == TOKEN
    assert request.headers["t"] == T
    assert request.headers["nonce"] == NONCE
    assert request.headers["sign"] == EXPECTED_SIGN


@contextmanager
def make_client(handler):
    """Create a client whose HTTP transport is handled by the test."""
    with httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url=API_BASE_URL,
    ) as http:
        yield SwitchBotClient(
            TOKEN,
            SECRET,
            http,
            clock=lambda: int(T),
            nonce=lambda: NONCE,
        )


def test_sign_headers_uses_the_precomputed_hmac():
    message = f"{TOKEN}{T}{NONCE}".encode()
    digest = hmac.new(SECRET.encode(), message, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode().upper()
    assert expected == EXPECTED_SIGN
    assert sign_headers(TOKEN, SECRET, T, NONCE) == {
        "Authorization": TOKEN,
        "t": T,
        "nonce": NONCE,
        "sign": EXPECTED_SIGN,
    }


def test_album_full_error_is_a_switchbot_error():
    assert issubclass(AlbumFullError, SwitchBotError)


def test_upload_image_posts_the_signed_upload_command():
    requests = []

    def handler(request):
        requests.append(request)
        assert_signed(request)
        assert request.method == "POST"
        assert request.url.path == "/v1.1/devices/device-1/commands"
        assert json.loads(request.content) == {
            "command": "uploadImage",
            "parameter": {"imageBase64": "data:image/jpeg;base64,/9hqcGVnLWJ5dGVz"},
            "commandType": "command",
        }
        return api_response(100, {"imageId": "image-1"})

    with make_client(handler) as client:
        client.upload_image("device-1", JPEG)

    assert len(requests) == 1


def test_upload_image_402_raises_album_full_error():
    def handler(request):
        assert_signed(request)
        return api_response(402)

    with make_client(handler) as client:
        with pytest.raises(AlbumFullError, match="402"):
            client.upload_image("device-1", JPEG)


def test_upload_image_other_status_raises_switchbot_error():
    def handler(request):
        return api_response(500)

    with make_client(handler) as client:
        with pytest.raises(SwitchBotError, match="500"):
            client.upload_image("device-1", JPEG)


@pytest.mark.parametrize("which", ["oldest", "newest"])
def test_delete_image_returns_the_response_body(which):
    requests = []

    def handler(request):
        requests.append(request)
        assert_signed(request)
        assert request.method == "POST"
        assert request.url.path == "/v1.1/devices/device-1/commands"
        assert json.loads(request.content) == {
            "command": "deleteImage",
            "parameter": which,
            "commandType": "command",
        }
        return api_response(100, {"deletedImageIndex": 1, "remainingCount": 9})

    with make_client(handler) as client:
        result = client.delete_image("device-1", which=which)

    assert result == {"deletedImageIndex": 1, "remainingCount": 9}
    assert len(requests) == 1


def test_delete_image_defaults_to_oldest():
    def handler(request):
        assert json.loads(request.content)["parameter"] == "oldest"
        return api_response(100, {"deletedImageIndex": 1, "remainingCount": 9})

    with make_client(handler) as client:
        client.delete_image("device-1")


def test_list_devices_returns_the_device_list():
    devices = [{"deviceId": "device-1", "deviceName": "Frame"}]

    def handler(request):
        assert_signed(request)
        assert request.method == "GET"
        assert request.url.path == "/v1.1/devices"
        assert request.content == b""
        return api_response(100, {"deviceList": devices})

    with make_client(handler) as client:
        assert client.list_devices() == devices


def test_upload_with_cleanup_returns_zero_when_first_upload_succeeds():
    requests = []

    def handler(request):
        requests.append(request)
        return api_response(100)

    with make_client(handler) as client:
        result = client.upload_with_cleanup("device-1", JPEG)

    assert result == UploadResult(deleted=0, remaining_count=None)
    assert len(requests) == 1


def test_upload_with_cleanup_deletes_oldest_and_retries_exactly_once():
    requests = []
    counts = {"upload": 0, "delete": 0}

    def handler(request):
        requests.append(request)
        assert_signed(request)
        payload = json.loads(request.content)
        if payload["command"] == "uploadImage":
            counts["upload"] += 1
            return api_response(402 if counts["upload"] == 1 else 100)
        counts["delete"] += 1
        assert payload == {
            "command": "deleteImage",
            "parameter": "oldest",
            "commandType": "command",
        }
        return api_response(100, {"deletedImageIndex": 1, "remainingCount": 9})

    with make_client(handler) as client:
        result = client.upload_with_cleanup("device-1", JPEG)

    assert result == UploadResult(deleted=1, remaining_count=9)
    assert counts == {"upload": 2, "delete": 1}
    assert len(requests) == 3


def test_upload_with_cleanup_does_not_retry_when_nothing_was_freed():
    requests = []

    def handler(request):
        requests.append(request)
        payload = json.loads(request.content)
        if payload["command"] == "uploadImage":
            return api_response(402)
        return api_response(100, {"deletedImageIndex": 0, "remainingCount": 10})

    with make_client(handler) as client:
        with pytest.raises(SwitchBotError, match="freed nothing"):
            client.upload_with_cleanup("device-1", JPEG)

    assert len(requests) == 2
    assert sum(json.loads(request.content)["command"] == "uploadImage" for request in requests) == 1


def test_upload_with_cleanup_rejects_a_second_album_full_response():
    requests = []

    def handler(request):
        requests.append(request)
        payload = json.loads(request.content)
        if payload["command"] == "uploadImage":
            return api_response(402)
        return api_response(100, {"deletedImageIndex": 1, "remainingCount": 9})

    with make_client(handler) as client:
        with pytest.raises(SwitchBotError, match="402"):
            client.upload_with_cleanup("device-1", JPEG)

    assert len(requests) == 3
    assert sum(json.loads(request.content)["command"] == "uploadImage" for request in requests) == 2


@pytest.mark.parametrize("exception_type", [httpx.ConnectError, httpx.TimeoutException])
def test_http_errors_and_timeouts_are_wrapped(exception_type):
    def handler(request):
        raise exception_type("connection failed", request=request)

    with make_client(handler) as client:
        with pytest.raises(SwitchBotError, match="SwitchBot GET /devices"):
            client.list_devices()


def test_http_status_error_is_wrapped():
    def handler(request):
        return httpx.Response(503, json={"error": "unavailable"})

    with make_client(handler) as client:
        with pytest.raises(SwitchBotError, match="503"):
            client.list_devices()


def test_non_json_response_is_wrapped():
    def handler(request):
        return httpx.Response(200, text="not JSON")

    with make_client(handler) as client:
        with pytest.raises(SwitchBotError, match="invalid JSON"):
            client.list_devices()


def test_client_uses_the_production_base_url_when_none_is_configured():
    def handler(request):
        assert str(request.url) == f"{API_BASE_URL}/devices"
        return api_response(100, {"deviceList": []})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        client = SwitchBotClient(
            TOKEN,
            SECRET,
            http,
            clock=lambda: int(T),
            nonce=lambda: NONCE,
        )
        assert client.list_devices() == []
