"""Shared test fixtures."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _wide_console(monkeypatch):
    """Force a wide console so Rich tables don't wrap/truncate cell text.

    CliRunner isn't a TTY, so Rich falls back to 80 columns and would split
    values like ``ollama:m1`` across lines, breaking substring assertions.
    """
    monkeypatch.setenv("COLUMNS", "200")
