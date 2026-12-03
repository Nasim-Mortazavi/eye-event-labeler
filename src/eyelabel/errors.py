"""Errors the application reports to the user in plain words."""

from __future__ import annotations


class EyeLabelError(Exception):
    """Base class: the message is written for the person using the program."""


class SettingsError(EyeLabelError):
    """A value in the settings file is missing, misspelt or out of range."""


class DataError(EyeLabelError):
    """A recording file cannot be read or does not hold what is expected."""


class SessionError(EyeLabelError):
    """A session file (the autosave of the labels) cannot be written or read."""


class ExportError(EyeLabelError):
    """The reporting tables cannot be written."""
