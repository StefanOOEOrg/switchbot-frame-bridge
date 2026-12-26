"""Signed SwitchBot API v1.1 client and album cleanup flow."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from .errors import AlbumFullError, SwitchBotError

API_BASE_URL = "https://api.switch-bot.com/v1.1"


@dataclass(frozen=True)
class UploadResult:
    """Result of an upload, including whether album cleanup deleted an image."""

    deleted: int
    remaining_count: int | None


def sign_headers(token: str, secret: str, t: str, nonce: str) -> dict[str, str]:
    """Return the authentication headers for one SwitchBot API request.

    Args:
        token: SwitchBot API token.
        secret: SwitchBot API secret.
        t: Timestamp in milliseconds.
        nonce: Unique value for this request.

    Returns:
        Headers containing ``Authorization``, ``t``, ``nonce`` and ``sign``.
        The signature is uppercase base64 HMAC-SHA256 of ``token + t + nonce``.
    """
    message = f"{token}{t}{nonce}".encode()
    digest = hmac.new(secret.encode(), message, hashlib.sha256).digest()
    signature = base64.b64encode(digest).decode("ascii").upper()
    return {
        "Authorization": token,
        "t": t,
        "nonce": nonce,
        "sign": signature,
    }


class SwitchBotClient:
    """Synchronous client for the SwitchBot API v1.1."""

    def __init__(
        self,
        token: str,
        secret: str,
        client: httpx.Client,
        *,
        clock: Callable[[], int] | None = None,
        nonce: Callable[[], str] | None = None,
    ) -> None:
        """Create a client with an injected HTTP client, clock and nonce source.

        ``clock`` returns milliseconds since the epoch and defaults to the
        current time. If the supplied client has no base URL, the production
        API base URL is installed on it.
        """
        self._token = token
        self._secret = secret
        self._client = client
        self._clock = clock if clock is not None else lambda: time.time_ns() // 1_000_000
        self._nonce = nonce if nonce is not None else lambda: uuid.uuid4().hex
        if not str(client.base_url):
            client.base_url = API_BASE_URL

    def _headers(self) -> dict[str, str]:
        """Build fresh authentication headers for the next request."""
        return sign_headers(
            self._token,
            self._secret,
            str(int(self._clock())),
            str(self._nonce()),
        )

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """Send a request and turn transport and JSON failures into package errors."""
        try:
            if payload is None:
                response = self._client.request(method, path, headers=self._headers())
            else:
                response = self._client.request(method, path, headers=self._headers(), json=payload)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise SwitchBotError(f"SwitchBot {method} {path} failed: {exc}") from exc
        try:
            data = response.json()
        except ValueError as exc:
            raise SwitchBotError(f"SwitchBot {method} {path} returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise SwitchBotError(f"SwitchBot {method} {path} returned a non-object JSON response")
        return data

    def _command(
        self,
        device_id: str,
        command: str,
        parameter: object,
        *,
        album_full: bool = False,
    ) -> dict[str, object]:
        """Send a device command and validate its API statusCode."""
        path = f"/devices/{device_id}/commands"
        payload = {"command": command, "parameter": parameter, "commandType": "command"}
        data = self._request("POST", path, payload)
        status = data.get("statusCode")
        if album_full and status == 402:
            raise AlbumFullError(f"SwitchBot {command} failed with statusCode 402: album is full")
        if status != 100:
            raise SwitchBotError(f"SwitchBot {command} failed with statusCode {status}")
        return data

    def upload_image(self, device_id: str, jpeg_bytes: bytes) -> None:
        """Upload JPEG bytes with the ``uploadImage`` command.

        Args:
            device_id: SwitchBot device identifier.
            jpeg_bytes: JPEG image bytes to encode as a data URL.

        Raises:
            AlbumFullError: The API reports statusCode 402.
            SwitchBotError: The request, response, or statusCode is invalid.
        """
        encoded = base64.b64encode(jpeg_bytes).decode("ascii")
        parameter = {"imageBase64": f"data:image/jpeg;base64,{encoded}"}
        self._command(device_id, "uploadImage", parameter, album_full=True)

    def delete_image(self, device_id: str, which: str = "oldest") -> dict[str, object]:
        """Delete an album image and return the response body.

        Args:
            device_id: SwitchBot device identifier.
            which: Image selection accepted by the API, defaulting to ``oldest``.

        Returns:
            The response ``body``, including ``deletedImageIndex`` and
            ``remainingCount`` when supplied by the API.

        Raises:
            SwitchBotError: The request, response, or statusCode is invalid.
        """
        data = self._command(device_id, "deleteImage", which)
        body = data.get("body")
        if not isinstance(body, dict):
            raise SwitchBotError("SwitchBot deleteImage response has no object body")
        return body

    def list_devices(self) -> list[dict[str, object]]:
        """Return ``body.deviceList`` from ``GET /devices``.

        Raises:
            SwitchBotError: The request, response, statusCode, or device list is invalid.
        """
        path = "/devices"
        data = self._request("GET", path)
        status = data.get("statusCode")
        if status != 100:
            raise SwitchBotError(f"SwitchBot GET {path} failed with statusCode {status}")
        body = data.get("body")
        if not isinstance(body, dict):
            raise SwitchBotError("SwitchBot GET /devices response has no object body")
        devices = body.get("deviceList")
        if not isinstance(devices, list) or not all(isinstance(device, dict) for device in devices):
            raise SwitchBotError("SwitchBot GET /devices response has no valid deviceList")
        return devices

    def _upload_after_cleanup(self, device_id: str, jpeg_bytes: bytes) -> UploadResult:
        """Delete the oldest image after a full album and retry the upload once."""
        body = self.delete_image(device_id, "oldest")
        deleted_index = body.get("deletedImageIndex")
        if not isinstance(deleted_index, int) or isinstance(deleted_index, bool):
            raise SwitchBotError("SwitchBot deleteImage response has no valid deletedImageIndex")
        if deleted_index == 0:
            raise SwitchBotError(
                "SwitchBot deleteImage freed nothing (deletedImageIndex=0); upload was not retried"
            )
        remaining_count = body.get("remainingCount")
        if not isinstance(remaining_count, int) or isinstance(remaining_count, bool):
            raise SwitchBotError("SwitchBot deleteImage response has no valid remainingCount")
        try:
            self.upload_image(device_id, jpeg_bytes)
        except AlbumFullError as exc:
            raise SwitchBotError(
                "SwitchBot uploadImage failed with statusCode 402 after cleanup"
            ) from exc
        return UploadResult(deleted=1, remaining_count=remaining_count)

    def upload_with_cleanup(self, device_id: str, jpeg_bytes: bytes) -> UploadResult:
        """Upload once, deleting the oldest image and retrying once if full.

        A successful first upload returns ``UploadResult(0, None)``. After a
        402, a delete that frees nothing or a second 402 raises SwitchBotError.
        """
        try:
            self.upload_image(device_id, jpeg_bytes)
        except AlbumFullError:
            return self._upload_after_cleanup(device_id, jpeg_bytes)
        return UploadResult(deleted=0, remaining_count=None)
