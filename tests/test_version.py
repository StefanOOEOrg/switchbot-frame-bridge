"""Release version tests."""

from switchbot_frame_bridge import __version__


def test_version() -> None:
    """The package exposes the single release version."""
    assert __version__ == "0.1.0"
