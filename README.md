# switchbot-frame-bridge

[![CI](https://github.com/StefanOOEOrg/switchbot-frame-bridge/actions/workflows/ci.yml/badge.svg)](https://github.com/StefanOOEOrg/switchbot-frame-bridge/actions/workflows/ci.yml)

Self-hosted photo bridge for the SwitchBot AI Art Frame. A small Python service on a Raspberry Pi receives a photo over HTTPS, fits it into the frame format without cropping, and uploads it to the SwitchBot cloud through API v1.1. The frame retrieves the image through the SwitchBot app; the bridge does not implement Bluetooth or hub synchronization itself.

Deployment-specific secrets and hostnames below are placeholders. `YOUR-BRIDGE-HOST` stands for the Tailscale node name, and `frame.example.com` is a placeholder domain; neither is a real deployment target. Safe defaults are identified as defaults.

> **Unofficial.** Not affiliated with, endorsed by, or connected to SwitchBot.
> This is an independent, self-hosted project and is not maintained by SwitchBot.

See [Security](docs/security.md) for trust boundaries and [CHANGELOG.md](CHANGELOG.md)
for the release history.

## Project structure

The tree below lists every file tracked by Git:

```text
switchbot-frame-bridge/
├── .env.example               # Placeholder environment values and safe defaults
├── .github/
│   └── workflows/
│       └── ci.yml             # CI: tests, coverage, and ruff on Python 3.11/3.14
├── .gitignore                 # Local secrets, environments, and caches
├── CHANGELOG.md               # Release history
├── LICENSE                    # MIT license
├── README.md                  # This document
├── deploy/
│   └── switchbot-frame-bridge.service  # Hardened systemd service unit
├── docs/
│   └── security.md            # Trust boundaries and security measures
├── pyproject.toml             # pytest, coverage, and ruff configuration
├── requirements-dev.txt       # Pinned test and lint dependencies
├── requirements.txt           # Pinned runtime dependencies
├── src/
│   └── switchbot_frame_bridge/
│       ├── __init__.py        # Package metadata
│       ├── __main__.py        # Service entry point
│       ├── app.py             # HTTP routes and authenticated uploads
│       ├── config.py          # Environment and .env configuration
│       ├── devices.py         # SwitchBot device listing helper
│       ├── errors.py          # Bridge exception hierarchy
│       ├── image.py           # Image orientation and frame fitting
│       ├── ratelimit.py       # Per-key rolling rate limiter
│       └── switchbot.py       # Signed SwitchBot API client
└── tests/
    ├── __init__.py            # Test package marker
    ├── test_app.py            # HTTP API and upload tests
    ├── test_config.py         # Configuration tests
    ├── test_devices.py        # Device helper tests
    ├── test_image.py          # Image preparation tests
    ├── test_ratelimit.py      # Rate limiter tests
    ├── test_switchbot.py      # SwitchBot client tests
    └── test_version.py        # Version tests
```

## Running tests

Run these commands from the repository root. The test suite is offline; it uses local fixtures and
fakes and does not require a SwitchBot cloud connection.

```sh
pip install -r requirements-dev.txt
python -m pytest
python -m pytest --cov=switchbot_frame_bridge --cov-fail-under=80
python -m ruff check .
python -m ruff format --check .
```

## What it does and data flow

1. An iPhone, macOS, or Android share action sends one image to `POST /upload` with the `X-API-Key` header. The request can be `multipart/form-data` with an `image` file part, or a raw body with an `image/*` content type.
2. Tailscale Funnel provides the HTTPS entry point. The service listens on `127.0.0.1:8080` by default; no router port is opened.
3. FastAPI checks the per-device API key, the request body limit, and the per-key rate limit. The only other route is `GET /health`; FastAPI documentation and OpenAPI routes are disabled.
4. The image is decoded in memory, EXIF orientation is applied, and the whole photo is proportionally fitted into 1600 x 1200 (landscape) or 1200 x 1600 (portrait). Letterbox/pillarbox bars and transparent pixels use `BG_COLOR`; the result is an RGB JPEG in memory.
5. The bridge sends a signed `uploadImage` command to the configured `SWITCHBOT_DEVICE_ID`. If the album is full, it deletes the oldest image and retries the upload once. The API response is returned as `status`, `bytes`, `deleted`, and `remaining_count`.
6. The SwitchBot app synchronizes the uploaded image to the frame. No image or `.env` file is persisted by the bridge.

## Frame checklist

In the SwitchBot app:

- Open **Profile -> Preferences -> About**, tap **App Version** 10 times, and open **Developer Options** to obtain the **Token and Secret Key**.
- Turn on **cloud services** for the account and frame.
- Use a **2.4 GHz WLAN** connection for the frame.
- Test synchronization **with and without a hub**. The bridge only uploads through the SwitchBot cloud; it does not provide the frame's Bluetooth or hub sync.
- Check the **slideshow setting** and select the uploaded/current image so the new photo is visible.
- Use **python -m switchbot_frame_bridge.devices** to find the frame's `deviceId` (see below).

## Raspberry Pi installation

Use Python 3.11 or newer. Copy this repository's contents into `/opt/switchbot-frame-bridge` first; the commands below assume that `src/`, `requirements.txt`, `.env.example`, and `deploy/` are present there.

Create the dedicated system user and grant it ownership of the installation directory:

```sh
sudo mkdir -p /opt/switchbot-frame-bridge
sudo useradd --system --user-group --home /opt/switchbot-frame-bridge --shell /usr/sbin/nologin framebridge
sudo chown -R framebridge:framebridge /opt/switchbot-frame-bridge
```

Create the virtual environment, install the pinned runtime dependencies, and create the local environment file. These commands run as `framebridge` from `/opt/switchbot-frame-bridge`:

```sh
sudo -u framebridge -H bash -c 'cd /opt/switchbot-frame-bridge && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && cp .env.example .env'
```

Edit `/opt/switchbot-frame-bridge/.env` and replace every placeholder, especially `SWITCHBOT_TOKEN`, `SWITCHBOT_SECRET`, `SWITCHBOT_DEVICE_ID`, and `BRIDGE_API_KEYS`. Use one `name:key` pair per device; each API key must contain at least 32 characters. The process environment takes precedence over `.env`, and `BRIDGE_ENV_FILE` can select another environment file. Keep `.env` out of Git.

The repository uses a `src/` layout and `requirements.txt` installs dependencies only. The supplied unit therefore sets `PYTHONPATH=/opt/switchbot-frame-bridge/src`; this makes `python -m switchbot_frame_bridge` find the package without installing the repository as a package.

Install and start the hardened service:

```sh
sudo cp /opt/switchbot-frame-bridge/deploy/switchbot-frame-bridge.service /etc/systemd/system/switchbot-frame-bridge.service
sudo systemctl daemon-reload
sudo systemctl enable --now switchbot-frame-bridge
systemctl status switchbot-frame-bridge
```

The unit runs as `framebridge`, uses `/opt/switchbot-frame-bridge` as its working directory, and starts `/opt/switchbot-frame-bridge/.venv/bin/python -m switchbot_frame_bridge`.

## Tailscale Funnel

Install and authenticate Tailscale on the Pi, then expose the bridge's default local port:

```sh
tailscale up
# The default PORT=8080 in .env is the local target:
tailscale funnel 8080
```

The command argument is the **local target port**. Funnel's public HTTPS side defaults to port 443; its allowed public ports are 443, 8443, and 10000. If public port 443 is already in use, keep `PORT=8080` and publish on another allowed port with `tailscale funnel --https=8443 8080`.

In the Tailscale admin console, enable **MagicDNS** and **HTTPS** for the tailnet and enable Funnel on the Pi node. The public URL has the shape `https://<host>.<tailnet>.ts.net/`; the upload endpoint is `https://<host>.<tailnet>.ts.net/upload`. For example, use `YOUR-BRIDGE-HOST` in place of the node name. Clients need only the HTTPS URL; they do not need a Tailscale VPN app, and no open router port is required.

## iOS and macOS Shortcuts

1. In **Shortcuts**, create a shortcut that accepts an image from the **share sheet** (iOS) or a Quick Action/share action (macOS).
2. Add **Get Contents of URL**. Set the method to **POST** and the URL to `https://<host>.<tailnet>.ts.net/upload` (for example, `https://YOUR-BRIDGE-HOST.<tailnet>.ts.net/upload`).
3. Add the header **X-API-Key** with your per-device key, using `YOUR-API-KEY` as the placeholder in templates.
4. Set **Request Body** to **Form** (the **Request Body Form** setting) and add a file field named `image`. Choose **File**, not a text value. If your Shortcuts version offers a raw **File** request body instead, that is also supported when the content type is `image/*`.
5. Test the shortcut with one photo and check `GET /health` and the frame afterward.

## Android HTTP Shortcuts

1. In **HTTP Shortcuts**, create a request with the **share-dialog trigger** so an image can be sent from the Android share menu.
2. Set the method to **POST** and the URL to `https://<host>.<tailnet>.ts.net/upload`.
3. Add the header **X-API-Key** with your per-device key (`YOUR-API-KEY` in templates).
4. Under **Request Body Parameters**, choose **form-data** and add a parameter named `image` with type **File**.
5. Save the shortcut, select a photo in the share dialog, and check the upload result and the frame.

## Find the frame device ID

The helper reads `SWITCHBOT_TOKEN` and `SWITCHBOT_SECRET` from the process environment; it does not load `.env` itself. From the installation directory, activate the virtual environment and export those two values before running it:

```sh
cd /opt/switchbot-frame-bridge
source .venv/bin/activate
export PYTHONPATH="$PWD/src"
export SWITCHBOT_TOKEN='YOUR-SWITCHBOT-TOKEN'
export SWITCHBOT_SECRET='YOUR-SWITCHBOT-SECRET'
python -m switchbot_frame_bridge.devices
```

It prints `deviceType`, `deviceName`, and `deviceId` for each device and marks AI Art Frame entries with `[AI Art Frame]`. Put the resulting frame ID in `SWITCHBOT_DEVICE_ID` in `.env`; only the token and secret are needed for this helper.

## Limitations

- The target table currently supports the 13.3-inch AI Art Frame in landscape (1600 x 1200) or portrait (1200 x 1600), not other frame sizes.
- The SwitchBot album holds up to 10 images. A full album causes one delete-oldest operation and one retry; a second full response or a delete that frees nothing returns 502.
- There is no web UI, account system, image listing/download, or history on the bridge. Images are not persisted.
- The default rate limit is 10 requests per key in a rolling 60-second window and is kept in memory; a service restart resets it.
- The default upload limit is 20 MiB, and images over 60,000,000 pixels are rejected. HEIC input is supported through `pillow-heif`.
- LAN/VPN access, Cloudflare Tunnel, a custom domain, Bluetooth sync, firmware changes, and the SwitchBot app itself are out of scope. The test suite is offline; a live SwitchBot cloud check happens on the Pi.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `401` | The `X-API-Key` must exactly match a key in `BRIDGE_API_KEYS`; use a `name:key` pair and a key of at least 32 characters. |
| `413` | The request exceeds `MAX_UPLOAD_BYTES` (default 20 MiB). Use a smaller image or raise the limit deliberately. |
| `400` | The input is missing, not a usable image, or exceeds the 60,000,000-pixel guard. |
| `415` | Use an `image/*` raw body or a multipart `image` file part with an image content type. |
| `429` | The per-key rolling rate limit was exceeded; wait for the `Retry-After` delay. |
| `502` | The SwitchBot upload/cleanup failed. Check the token, secret, device ID, album state, and SwitchBot cloud status. |
| Service does not start | Run `journalctl -u switchbot-frame-bridge -n 50 --no-pager`; startup errors name the missing or invalid environment variable. Check the `/opt/switchbot-frame-bridge` paths and the unit's `PYTHONPATH`. |
| Device helper cannot find the module | Run it from `/opt/switchbot-frame-bridge`, activate `.venv`, and set `PYTHONPATH="$PWD/src"` as shown above. |
| Uploaded photo is not visible | Recheck cloud services, 2.4 GHz WLAN, sync with and without a hub, and the frame's slideshow setting in the SwitchBot app. |

## Contributing

Issues and pull requests are welcome. Follow the org-wide
[CONTRIBUTING.md](https://github.com/StefanOOEOrg/.github/blob/main/CONTRIBUTING.md) and use the org
[pull request template](https://github.com/StefanOOEOrg/.github/blob/main/.github/PULL_REQUEST_TEMPLATE.md).
Before opening a pull request, run the gates in one line:

```sh
python -m pytest && python -m pytest --cov=switchbot_frame_bridge --cov-fail-under=80 && python -m ruff check . && python -m ruff format --check .
```

## License

This project is licensed under the MIT License; see [LICENSE](LICENSE).
