"""Shared fixtures."""

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let the tests load custom_components/rainbird_page."""
    yield


import sys

if sys.platform == "win32":
    # On Windows the event loop itself needs an ordinary socket pair, which Home Assistant's test plugin blocks.
    # Local development only: Linux (and CI) is unaffected.
    import pytest_socket

    pytest_socket.disable_socket = lambda *args, **kwargs: None
