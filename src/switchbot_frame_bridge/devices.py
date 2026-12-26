"""Print the devices available to the configured SwitchBot account."""

from __future__ import annotations

import os

import httpx

from .errors import SwitchBotError
from .switchbot import SwitchBotClient


def _print_devices(device_list: list[dict[str, object]]) -> None:
    """Print the stable device fields and mark AI Art Frame entries."""
    for device in device_list:
        device_type = str(device.get("deviceType") or "")
        device_name = str(device.get("deviceName") or "")
        device_id = str(device.get("deviceId") or "")
        marker = " [AI Art Frame]" if device_type.strip().casefold() == "ai art frame" else ""
        print(f"deviceType={device_type} deviceName={device_name} deviceId={device_id}{marker}")


def main(client: SwitchBotClient | None = None) -> None:
    """List devices using only the SwitchBot token and secret by default.

    An injected client is useful for offline callers and tests; production use
    constructs the client from ``SWITCHBOT_TOKEN`` and ``SWITCHBOT_SECRET``.
    """
    try:
        if client is not None:
            device_list = client.list_devices()
        else:
            token = os.environ.get("SWITCHBOT_TOKEN")
            secret = os.environ.get("SWITCHBOT_SECRET")
            if not token or not secret:
                raise SystemExit("SWITCHBOT_TOKEN and SWITCHBOT_SECRET are required")
            with httpx.Client() as http_client:
                device_list = SwitchBotClient(token, secret, http_client).list_devices()
    except SwitchBotError:
        raise SystemExit("SwitchBot device listing failed") from None
    _print_devices(device_list)


if __name__ == "__main__":
    main()
