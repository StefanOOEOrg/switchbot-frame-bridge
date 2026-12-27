"""Run the bridge HTTP service with uvicorn."""

from __future__ import annotations

import uvicorn

from .app import create_app
from .config import load_settings
from .errors import ConfigError


def main() -> None:
    """Load settings and serve the application on the configured address.

    Raises:
        SystemExit: If the configuration is invalid.
    """
    try:
        settings = load_settings()
    except ConfigError as error:
        raise SystemExit(f"configuration error: {error}") from None
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
