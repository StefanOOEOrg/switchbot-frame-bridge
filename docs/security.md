# Security

## Assets

The bridge protects four kinds of assets:

- SwitchBot credentials (`SWITCHBOT_TOKEN` and `SWITCHBOT_SECRET`) and the frame's `SWITCHBOT_DEVICE_ID`.
- Per-device API keys in `BRIDGE_API_KEYS`, which authorize upload clients.
- Uploaded photos and the JPEG prepared in memory.
- The availability and integrity of the bridge service and its SwitchBot album.

The `.env` file contains machine-specific values and is gitignored. `.env.example` contains placeholders and safe defaults only.

## Trust boundaries

| Boundary | What crosses it | Consequence |
| --- | --- | --- |
| untrusted family phone | An image and an `X-API-Key` header arrive over HTTPS. | A lost or compromised phone can disclose its key; use a separate key per device and rotate it. |
| internet | Arbitrary clients can reach the Funnel URL. | Only the two intended routes exist; authentication, body limits, and rate limits are enforced before the SwitchBot call. |
| Tunnel provider | Tailscale/Funnel terminates the public HTTPS connection and forwards traffic to the Pi. | The tunnel provider is a third party in the delivery path; TLS does not remove the need to trust its operation. |
| SwitchBot cloud | Signed API requests and image data go to the SwitchBot API. | Cloud credentials or cloud compromise can affect the frame's album. |
| Home LAN | The service can be reached locally when the operator changes the bind address. | The default is loopback only; changing `HOST` to a LAN address increases exposure and is not the recommended deployment. |

## Measures in the code and deployment

- **per-device API keys:** `BRIDGE_API_KEYS` contains comma-separated `name:key` pairs. Every upload requires `X-API-Key`; missing or unknown keys receive 401 without credential details. Keys are compared without logging the key itself; log records contain the key name, byte count, and result.
- **Loopback bind:** `HOST` defaults to `127.0.0.1` and `PORT` to 8080. Tailscale Funnel provides outbound-only HTTPS access; no open router port is needed.
- **Body limit:** `MAX_UPLOAD_BYTES` defaults to 20 MiB. It is checked from `Content-Length` and again while streaming, so an oversized request receives 413 before the SwitchBot API is called.
- **Pixel-bomb guard:** image decoding rejects inputs over 60,000,000 pixels and treats `DecompressionBombWarning` as an error. Unreadable or non-image input receives 400.
- **Rate limit:** `RATE_LIMIT_PER_MINUTE` defaults to 10 requests per key in a rolling 60-second window. Excess requests receive 429 with `Retry-After`; another key has an independent allowance.
- **no persistence:** photos are processed in memory and are not written to disk. Logs contain one metadata line per upload attempt (key name, byte count, and result), not secrets or image content.
- **Small HTTP surface:** only `POST /upload` and `GET /health` are registered. FastAPI documentation and OpenAPI endpoints are disabled.
- **Sandboxed systemd unit:** the service runs as the unprivileged `framebridge` user and group with `NoNewPrivileges`, `ProtectSystem=strict` without `ReadWritePaths`, `ProtectHome`, `PrivateTmp`, `PrivateDevices`, kernel protections, `RestrictAddressFamilies`, `LockPersonality`, an empty `CapabilityBoundingSet`, `MemoryMax=512M`, and `CPUQuota=50%`.

## Residual risks

- A key stored in a phone shortcut can still be extracted from that phone. Per-device keys limit the blast radius but do not prevent misuse of a compromised device.
- The tunnel provider and SwitchBot cloud remain trusted third parties. HTTPS protects transport, not those parties' own systems.
- Rate-limit state and album cleanup are in memory or in the SwitchBot cloud. A restart resets the local rate-limit window, and there is no local audit history.
- The pixel and body limits reduce resource-exhaustion risk but do not eliminate CPU, memory, or SwitchBot API quota risks.
- Changing `HOST` away from `127.0.0.1` can expose the service on the home LAN. Keep the default unless a reviewed LAN deployment is intended.
- The sandbox depends on systemd features supported by the Pi's OS. Verify the unit with `systemctl status` and `journalctl` after installation.
- The automated tests are offline; they do not prove the real SwitchBot cloud integration.

## Out of scope

There is no web UI, user accounts, image listing/download, or history on the bridge. LAN or VPN access, Cloudflare Tunnel, a custom domain, router/SSH hardening, disk encryption, OS update management, Bluetooth synchronization, firmware changes, and the SwitchBot app itself are outside this repository's scope. No automatic test against the real SwitchBot cloud is provided.
