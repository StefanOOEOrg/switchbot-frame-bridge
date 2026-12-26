"""Exception hierarchy of the bridge."""

from __future__ import annotations


class FrameBridgeError(Exception):
    """Base class of every error this package raises."""


class ConfigError(FrameBridgeError):
    """A configuration value is missing or invalid; the message names the variable."""


class InvalidImageError(FrameBridgeError):
    """The uploaded bytes are not a usable image."""


class SwitchBotError(FrameBridgeError):
    """A SwitchBot API call failed."""


class AlbumFullError(SwitchBotError):
    """The SwitchBot album is full (statusCode 402)."""
