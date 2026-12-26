"""HTTP entrance for health checks and authenticated image uploads."""

from __future__ import annotations

import hmac
import logging

import httpx
from fastapi import FastAPI, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from .config import Settings
from .errors import InvalidImageError, SwitchBotError
from .image import prepare_image
from .ratelimit import RateLimiter
from .switchbot import SwitchBotClient

logger = logging.getLogger(__name__)


def _matching_key_name(settings: Settings, provided: str | None) -> str | None:
    """Return the configured name for a key without logging the key itself."""
    if not provided:
        return None
    provided_bytes = provided.encode("utf-8")
    for name, key in settings.api_keys.items():
        if hmac.compare_digest(provided_bytes, key.encode("utf-8")):
            return name
    return None


def _log_upload(key_name: str, byte_count: int, result: str) -> None:
    """Write one metadata-only log record for an upload attempt."""
    logger.info("upload key=%s bytes=%d result=%s", key_name, byte_count, result)


def _require_key(settings: Settings, request: Request) -> str:
    """Return the matched key name or reject the request without exposing it."""
    key_name = _matching_key_name(settings, request.headers.get("x-api-key"))
    if key_name is None:
        _log_upload("anonymous", 0, "401")
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return key_name


def _content_length(request: Request, max_bytes: int) -> int:
    """Reject a declared body over the limit and return its declared size."""
    value = request.headers.get("content-length")
    if value is None:
        return 0
    try:
        length = int(value)
    except ValueError:
        return 0
    if length > max_bytes:
        raise HTTPException(status_code=413, detail="Upload body too large")
    return max(0, length)


async def _read_body(request: Request, max_bytes: int) -> bytes:
    """Read a request body while enforcing the limit on streamed chunks."""
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > max_bytes:
            raise HTTPException(status_code=413, detail="Upload body too large")
    # Cache the bytes so Starlette's form parser can consume the same body.
    request._body = bytes(body)
    return bytes(body)


def _media_type(value: str | None) -> str:
    """Normalize a Content-Type value for the image checks."""
    return (value or "").split(";", 1)[0].strip().lower()


async def _extract_image(request: Request, body: bytes) -> bytes:
    """Extract image bytes from a multipart part or an image raw body."""
    media_type = _media_type(request.headers.get("content-type"))
    if media_type != "multipart/form-data":
        if not media_type.startswith("image/"):
            raise HTTPException(status_code=415, detail="Image content type must be image/*")
        return body

    form = await request.form()
    image = form.get("image")
    if image is None:
        raise HTTPException(status_code=400, detail="Missing image part")
    if not isinstance(image, UploadFile):
        raise HTTPException(status_code=415, detail="Image content type must be image/*")
    if not _media_type(image.content_type).startswith("image/"):
        raise HTTPException(status_code=415, detail="Image content type must be image/*")
    try:
        return await image.read()
    finally:
        await image.close()


def _enforce_rate_limit(limiter: RateLimiter, key_name: str) -> None:
    """Reject a request over the key's rolling-window allowance."""
    allowed, retry_after = limiter.check(key_name)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )


def _prepare_upload(image_bytes: bytes, settings: Settings) -> bytes:
    """Prepare an image and map decoder failures to the public 400 response."""
    try:
        return prepare_image(
            image_bytes,
            settings.orientation,
            settings.bg_color,
            settings.jpeg_quality,
        )
    except InvalidImageError:
        raise HTTPException(status_code=400, detail="Invalid image") from None


def _new_switchbot_client(settings: Settings) -> tuple[SwitchBotClient, httpx.Client]:
    """Build the production client and retain its HTTP client for shutdown."""
    http_client = httpx.Client()
    client = SwitchBotClient(settings.switchbot_token, settings.switchbot_secret, http_client)
    return client, http_client


async def _health() -> dict[str, str]:
    """Return the unauthenticated service health response."""
    return {"status": "ok"}


async def _upload(request: Request) -> dict[str, object]:
    """Authenticate, validate and forward one image upload."""
    settings = request.app.state.settings
    key_name = _require_key(settings, request)
    byte_count = 0
    try:
        byte_count = _content_length(request, settings.max_upload_bytes)
        _enforce_rate_limit(request.app.state.rate_limiter, key_name)
        body = await _read_body(request, settings.max_upload_bytes)
        byte_count = len(body)
        image_bytes = await _extract_image(request, body)
        jpeg_bytes = await run_in_threadpool(_prepare_upload, image_bytes, settings)
        byte_count = len(jpeg_bytes)
        result = await run_in_threadpool(
            request.app.state.switchbot_client.upload_with_cleanup,
            settings.device_id,
            jpeg_bytes,
        )
    except HTTPException as exc:
        _log_upload(key_name, byte_count, str(exc.status_code))
        raise
    except SwitchBotError:
        _log_upload(key_name, byte_count, "502")
        raise HTTPException(status_code=502, detail="SwitchBot upload failed") from None

    _log_upload(key_name, byte_count, "ok")
    return {
        "status": "ok",
        "bytes": len(jpeg_bytes),
        "deleted": result.deleted,
        "remaining_count": result.remaining_count,
    }


def create_app(
    settings: Settings,
    client: SwitchBotClient | None = None,
    *,
    switchbot_client: SwitchBotClient | None = None,
) -> FastAPI:
    """Create the two-route application with optional client injection.

    ``client`` is the usual test seam; ``switchbot_client`` is an equivalent
    keyword for callers that prefer the explicit name. Documentation and
    OpenAPI routes are disabled so the public surface is exactly two routes.
    """
    if client is not None and switchbot_client is not None:
        raise ValueError("pass only one SwitchBot client")
    selected = switchbot_client if switchbot_client is not None else client
    http_client = None
    if selected is None:
        selected, http_client = _new_switchbot_client(settings)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.switchbot_client = selected
    app.state.client = selected
    app.state.rate_limiter = RateLimiter(settings.rate_limit_per_minute)
    if http_client is not None:
        app.router.add_event_handler("shutdown", http_client.close)
    app.add_api_route("/health", _health, methods=["GET"])
    app.add_api_route("/upload", _upload, methods=["POST"])
    return app
