
import pytest
from unittest.mock import MagicMock, patch
import json
import os

# Create a dummy addon file to import from, or define the class in the test for TDD first?
# I'll create the file first with empty class or just the imports.
# Actually I'll write the test expecting the class `SandboxAddon` in `src.mitmproxy.sandbox_addon`

def test_normalization_in_addon():
    from src.mitmproxy.sandbox_addon import normalize_url
    assert normalize_url("https://example.com/#foo") == "https://example.com"
    assert normalize_url("https://example.com/") == "https://example.com"

@patch("builtins.open", new_callable=MagicMock)
@patch("json.load")
@patch("os.path.exists")
def test_request_handling_hit(mock_exists, mock_json_load, mock_open):
    # Setup
    mock_json_load.return_value = {
        "https://example.com": "archives/index.html"
    }
    mock_exists.return_value = True

    # Mocking file read
    file_handle = MagicMock()
    file_handle.__enter__.return_value.read.return_value = b"<html>Content</html>"
    mock_open.return_value = file_handle

    from src.mitmproxy.sandbox_addon import SandboxAddon
    addon = SandboxAddon()

    # Mock Flow
    flow = MagicMock()
    flow.request.pretty_url = "https://example.com/"

    # Execute
    addon.request(flow)

    # Assert
    assert flow.response.status_code == 200
    assert flow.response.content == b"<html>Content</html>"

@patch("builtins.open", new_callable=MagicMock)
@patch("json.load")
def test_request_handling_miss(mock_json_load, mock_open):
    mock_json_load.return_value = {}

    from src.mitmproxy.sandbox_addon import SandboxAddon
    addon = SandboxAddon()

    flow = MagicMock()
    flow.request.pretty_url = "https://unknown.com"

    addon.request(flow)

    assert flow.response.status_code == 404
