# Changelog

## 0.1.1 - 2026-12-27

### Added

- Public README with the CI badge, project structure, running-tests instructions, contributing guidance, license, and links.

### Fixed

- Readable configuration error on start: `configuration error: ...`, exit 1, and no traceback.

## 0.1.0 - 2026-12-26

### Added

- Self-hosted photo uploads for the SwitchBot AI Art Frame through multipart or raw HTTP requests, with per-device API keys, health checks, request and pixel limits, and per-key rate limiting.
- EXIF-aware, proportional image preparation with letterboxing, HEIC support, and RGB JPEG output.
- Signed SwitchBot API v1.1 requests, album-cleanup retry handling, and device listing.
- Raspberry Pi systemd deployment plus Tailscale Funnel and mobile shortcut documentation.

### Configuration

- Required: `SWITCHBOT_TOKEN`, `SWITCHBOT_SECRET`, `SWITCHBOT_DEVICE_ID`, and `BRIDGE_API_KEYS`.
- Optional: `BRIDGE_ENV_FILE` (default `.env`), `HOST` (default `127.0.0.1`), `PORT` (default `8080`), `ORIENTATION` (default `landscape`), `BG_COLOR` (default `#FFFFFF`), `JPEG_QUALITY` (default `85`), `RATE_LIMIT_PER_MINUTE` (default `10`), and `MAX_UPLOAD_BYTES` (default `20971520`, or 20 MiB).
